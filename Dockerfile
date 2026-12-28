# OpenQuri demo image: builds learning-app and serves it as a static site.
# Mock mode (no VITE_API_BASE_URL) needs no backend and no API keys; the seeded
# demo recording in seed/demo-recording/ is copied into the build.
# Base images are multi-arch (linux/amd64 and linux/arm64, e.g. Oracle Cloud ARM VPS).

FROM node:24-bookworm-slim AS build
WORKDIR /app
RUN corepack enable
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
COPY apps ./apps
COPY packages ./packages
COPY scripts ./scripts
COPY seed ./seed
RUN pnpm install --frozen-lockfile
RUN node scripts/seed-demo.mjs
# Leave VITE_API_BASE_URL empty for the zero-key mock demo. Set it at build time
# only when serving against a real API (demo-api or Quri).
ARG VITE_API_BASE_URL=""
ENV VITE_API_BASE_URL=$VITE_API_BASE_URL
RUN pnpm --filter learning-app build

FROM nginx:1.27-alpine AS runtime
COPY deploy/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/apps/learning-app/dist /usr/share/nginx/html
EXPOSE 80
HEALTHCHECK --interval=30s --timeout=5s CMD wget -q -O /dev/null http://127.0.0.1/ || exit 1
