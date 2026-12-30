# OpenQuri Coolify demo image: learning-app (built against demo-api) + demo-api,
# served by one nginx that enforces HTTP basic auth on every path.
# Course data is NOT copied into the image: demo-api reads it from a persistent
# volume mounted at /data. Multi-arch bases (amd64 and arm64).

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
# Same-origin API: the browser calls /v1 and /static on the site's own host.
ARG VITE_API_BASE_URL="/"
ENV VITE_API_BASE_URL=$VITE_API_BASE_URL
# Three-column material cards, as on the main Quri site.
ENV VITE_MATERIAL_CARD_LAYOUT_ENABLED=true
RUN pnpm --filter learning-app build

FROM python:3.13-slim-bookworm AS runtime
COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /usr/local/bin/uv
RUN apt-get update \
 && apt-get install -y --no-install-recommends nginx curl \
 && rm -rf /var/lib/apt/lists/* /etc/nginx/sites-enabled/default
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY pyproject.toml uv.lock ./
COPY packages ./packages
COPY apps/demo-api ./apps/demo-api
COPY apps/desktop/backend/pyproject.toml ./apps/desktop/backend/pyproject.toml
COPY tools/lecture-pipeline/pyproject.toml ./tools/lecture-pipeline/pyproject.toml
RUN uv sync --frozen --no-dev --package quri-demo-api && rm -rf /root/.cache
COPY --from=build /app/apps/learning-app/dist /usr/share/nginx/html
COPY deploy/coolify/nginx.conf /etc/nginx/conf.d/default.conf
COPY deploy/coolify/start.sh /opt/quri/
RUN chmod +x /opt/quri/start.sh && mkdir -p /data
EXPOSE 80
CMD ["/opt/quri/start.sh"]
