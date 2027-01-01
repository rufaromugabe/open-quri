// OpenQuri private media Worker.
// URL: /s/<exp>/<sig>/<course>/<lecture>/<path>
// sig = base64url(HMAC-SHA256(MEDIA_SIGNING_SECRET, "<exp>\n<course>/<lecture>"))
// One signature covers every playlist, segment and MP4 of one lecture, so the
// relative URIs inside HLS playlists resolve under the same signed prefix.

const ALLOWED_ORIGINS = new Set([
  "https://quri.paywat.co.zw",
  "http://localhost:5173",
  "http://localhost:4173",
]);
const SLUG = /^[a-z0-9]+(?:-[a-z0-9]+)*$/;
const PATH_OK = /^[A-Za-z0-9._\/-]+$/;
const MAX_FUTURE_SECONDS = 7 * 24 * 3600;

function b64url(buf) {
  let s = "";
  const bytes = new Uint8Array(buf);
  for (const b of bytes) s += String.fromCharCode(b);
  return btoa(s).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

async function hmac(secret, msg) {
  const key = await crypto.subtle.importKey(
    "raw", new TextEncoder().encode(secret), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  return b64url(await crypto.subtle.sign("HMAC", key, new TextEncoder().encode(msg)));
}

function safeEqual(a, b) {
  if (a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}

function corsHeaders(request) {
  const origin = request.headers.get("Origin");
  const h = new Headers();
  if (origin && ALLOWED_ORIGINS.has(origin)) {
    h.set("Access-Control-Allow-Origin", origin);
    h.set("Access-Control-Allow-Credentials", "true");
    h.set("Vary", "Origin");
  }
  return h;
}

function deny(request, status, reason) {
  const h = corsHeaders(request);
  h.set("Cache-Control", "no-store");
  h.set("Content-Type", "text/plain; charset=utf-8");
  h.set("X-Robots-Tag", "noindex, nofollow");
  return new Response(reason + "\n", { status, headers: h });
}

// Parse a single byte range. Returns null (no/ignored range), "bad", or [start, end].
function parseRange(header, size) {
  if (!header) return null;
  const m = /^bytes=(\d*)-(\d*)$/.exec(header.trim());
  if (!m) return null; // multi-range or unknown unit: serve whole object
  let [, a, b] = m;
  if (a === "" && b === "") return null;
  let start, end;
  if (a === "") {
    const suffix = parseInt(b, 10);
    if (suffix === 0) return "bad";
    start = Math.max(0, size - suffix);
    end = size - 1;
  } else {
    start = parseInt(a, 10);
    end = b === "" ? size - 1 : Math.min(parseInt(b, 10), size - 1);
  }
  if (start >= size || start > end) return "bad";
  return [start, end];
}

function sliceStream(body, start, end) {
  const reader = body.getReader();
  let pos = 0;
  return new ReadableStream({
    async pull(controller) {
      for (;;) {
        const { done, value } = await reader.read();
        if (done) { controller.close(); return; }
        const chunkStart = pos;
        const chunkEnd = pos + value.byteLength;
        pos = chunkEnd;
        if (chunkEnd <= start) continue;
        const from = Math.max(0, start - chunkStart);
        const to = Math.min(value.byteLength, end + 1 - chunkStart);
        if (to > from) controller.enqueue(value.subarray(from, to));
        if (chunkEnd > end) {
          controller.close();
          reader.cancel().catch(() => {});
          return;
        }
        return;
      }
    },
    cancel(reason) { return reader.cancel(reason); },
  });
}

function baseHeaders(request, stored) {
  const h = corsHeaders(request);
  for (const name of ["Content-Type", "Cache-Control", "ETag", "Last-Modified"]) {
    const v = stored.headers.get(name);
    if (v) h.set(name, v);
  }
  if (!h.has("Content-Type")) h.set("Content-Type", "application/octet-stream");
  h.set("Accept-Ranges", "bytes");
  h.set("X-Robots-Tag", "noindex, nofollow");
  h.set("Access-Control-Expose-Headers", "Content-Length, Content-Range, Accept-Ranges, ETag, X-Edge-Cache");
  return h;
}

export default {
  async fetch(request, env, ctx) {
    if (request.method === "OPTIONS") {
      const h = corsHeaders(request);
      h.set("Access-Control-Allow-Methods", "GET, HEAD, OPTIONS");
      h.set("Access-Control-Allow-Headers", request.headers.get("Access-Control-Request-Headers") || "Range, If-Range, Content-Type");
      h.set("Access-Control-Max-Age", "86400");
      return new Response(null, { status: 204, headers: h });
    }
    if (request.method !== "GET" && request.method !== "HEAD") return deny(request, 405, "method not allowed");
    if (!env.MEDIA_SIGNING_SECRET) return deny(request, 503, "not configured");

    const url = new URL(request.url);
    const parts = url.pathname.split("/").slice(1);
    if (parts.length < 6 || parts[0] !== "s") return deny(request, 403, "forbidden");
    const [_, expStr, sig, course, lecture] = parts;
    const rel = parts.slice(5).join("/");
    if (!/^\d{1,12}$/.test(expStr) || !SLUG.test(course) || !SLUG.test(lecture)) return deny(request, 403, "forbidden");
    if (!rel || !PATH_OK.test(rel) || rel.split("/").some((p) => p === "" || p === "." || p === "..")) return deny(request, 403, "forbidden");

    const expected = await hmac(env.MEDIA_SIGNING_SECRET, expStr + "\n" + course + "/" + lecture);
    if (!safeEqual(sig, expected)) return deny(request, 403, "forbidden");
    const now = Math.floor(Date.now() / 1000);
    const exp = parseInt(expStr, 10);
    if (exp <= now) return deny(request, 403, "expired");
    if (exp > now + MAX_FUTURE_SECONDS) return deny(request, 403, "forbidden");

    const key = course + "/" + lecture + "/" + rel;
    const cache = caches.default;
    // Cache key ignores the signature and expiry so every viewer shares edge copies.
    const cacheKey = new Request("https://media-cache.openquri.internal/" + key, { method: "GET" });

    let full = await cache.match(cacheKey);
    let cacheState = "HIT";
    if (!full) {
      cacheState = "MISS";
      const obj = await env.MEDIA.get(key);
      if (!obj) return deny(request, 404, "not found");
      const headers = new Headers();
      obj.writeHttpMetadata(headers);
      headers.set("ETag", obj.httpEtag);
      if (!headers.has("Cache-Control")) {
        headers.set("Cache-Control", key.endsWith(".m3u8") ? "public, max-age=3600" : "public, max-age=31536000, immutable");
      }
      headers.set("Content-Length", String(obj.size));
      full = new Response(obj.body, { status: 200, headers });
      const [toCache, toClient] = full.body.tee();
      ctx.waitUntil(cache.put(cacheKey, new Response(toCache, { status: 200, headers })));
      full = new Response(toClient, { status: 200, headers });
    }

    const size = parseInt(full.headers.get("Content-Length") || "-1", 10);
    let rangeHeader = request.headers.get("Range");
    const ifRange = request.headers.get("If-Range");
    if (rangeHeader && ifRange && ifRange !== full.headers.get("ETag")) rangeHeader = null;
    const range = size >= 0 ? parseRange(rangeHeader, size) : null;

    const h = baseHeaders(request, full);
    h.set("X-Edge-Cache", cacheState);
    if (range === "bad") {
      h.set("Content-Range", "bytes */" + size);
      if (full.body) full.body.cancel().catch(() => {});
      return new Response(null, { status: 416, headers: h });
    }
    if (range) {
      const [start, end] = range;
      h.set("Content-Range", "bytes " + start + "-" + end + "/" + size);
      h.set("Content-Length", String(end - start + 1));
      const body = request.method === "HEAD" ? null : sliceStream(full.body, start, end);
      if (request.method === "HEAD" && full.body) full.body.cancel().catch(() => {});
      return new Response(body, { status: 206, headers: h });
    }
    h.set("Content-Length", String(size));
    if (request.method === "HEAD") {
      if (full.body) full.body.cancel().catch(() => {});
      return new Response(null, { status: 200, headers: h });
    }
    return new Response(full.body, { status: 200, headers: h });
  },
};
