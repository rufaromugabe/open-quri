# Private lecture media on Cloudflare R2

Bucket `openquri-media` (private: r2.dev disabled, no public access) holds the
lecture video, audio and HLS playlists. The Worker `openquri-media`
(`media-worker.js`) is attached to `media.paywat.co.zw`, bound to the bucket as
`MEDIA`, and checks a path signature before serving anything.

URL shape: `/s/<expiry>/<signature>/<course>/<lecture>/<file>`
signature = base64url(HMAC-SHA256(MEDIA_SIGNING_SECRET, "<expiry>\n<course>/<lecture>"))

The signature covers one lecture, so the relative URIs inside the HLS playlists
(and the `hls/<lang>.m3u8` the player derives from the MP4 URL) stay signed.
Objects are cached at the edge under a key without the signature, so all viewers
share cached copies. Range requests are answered with 206 from the cached object.

The demo API signs `videoUrl` only when `MEDIA_BACKEND=r2` and both
`MEDIA_BASE_URL` and `MEDIA_SIGNING_SECRET` are set. `MEDIA_BACKEND=local`
(default) serves `/static/recordings` from the VPS as before. The VPS copies are
kept. `MEDIA_SIGNING_SECRET` lives only in the Worker secret and the Coolify
runtime environment.
