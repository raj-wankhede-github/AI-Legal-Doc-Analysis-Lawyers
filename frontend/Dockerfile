# syntax=docker/dockerfile:1
#
# Verdictum web image: builds the SPA and serves it with Caddy, which also terminates TLS and proxies /api.
#
# The Caddyfile lives in deploy/ and is passed as a named build context:
#   docker build --build-context deploy=deploy -t verdictum/web frontend
# (docker-compose.yml does this via `additional_contexts`.)

ARG NODE_IMAGE=node:24-alpine
ARG CADDY_IMAGE=caddy:2-alpine

# --------------------------------------------------------------------------- build
FROM ${NODE_IMAGE} AS build

ENV CI=true \
    NPM_CONFIG_AUDIT=false \
    NPM_CONFIG_FUND=false \
    NPM_CONFIG_UPDATE_NOTIFIER=false

WORKDIR /app
COPY package.json package-lock.json ./
# Exact lockfile install; dependency install scripts are not run (supply-chain hardening).
RUN npm ci --ignore-scripts

COPY . .
RUN npm run build \
 && test -f dist/index.html

# --------------------------------------------------------------------------- runtime
FROM ${CADDY_IMAGE} AS runtime

LABEL org.opencontainers.image.title="verdictum-web" \
      org.opencontainers.image.description="Verdictum SPA + reverse proxy (Caddy)" \
      org.opencontainers.image.licenses="Proprietary"

# Run as an unprivileged user. The official binary carries a cap_net_bind_service file capability, which
# makes exec fail under `cap_drop: [ALL]` + `no-new-privileges`; it is removed here. Docker sets
# net.ipv4.ip_unprivileged_port_start=0 in container network namespaces, so ports 80/443 still bind.
# `apk upgrade` first installs Alpine security fixes that the caddy:2-alpine tag does not carry yet (e.g.
# brotli-libs 1.2.1-r0 for CVE-2026-111497), so the Trivy gate does not wait for a new upstream tag.
RUN apk upgrade --no-cache \
 && apk add --no-cache --virtual .setcap libcap \
 && setcap -r /usr/bin/caddy \
 && apk del .setcap \
 && addgroup -S -g 10002 caddy \
 && adduser -S -D -H -u 10002 -G caddy -s /sbin/nologin caddy \
 && mkdir -p /data/caddy /config/caddy \
 && chown -R caddy:caddy /data /config \
 && chmod 0700 /data /config

COPY --from=deploy Caddyfile /etc/caddy/Caddyfile
COPY --from=build /app/dist /srv

RUN caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile

USER caddy
EXPOSE 8080 8443 8443/udp

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD ["wget", "-q", "-O", "/dev/null", "http://127.0.0.1:9180/healthz"]

CMD ["caddy", "run", "--config", "/etc/caddy/Caddyfile", "--adapter", "caddyfile"]
