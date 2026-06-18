# ══════════════════════════════════════════════════════════════════════════════
# Frontend — Next.js 16.2 (App Router)  ·  React 19  ·  TypeScript
#
# Stack:  Next.js standalone output · supertokens-web-js · Framer Motion
#         Lucide React · react-markdown / remark-gfm
#
# Three-stage build:
#   deps     — npm ci in isolation for layer-cache efficiency
#   builder  — bakes NEXT_PUBLIC_API_URL into the JS bundle at build time,
#               produces .next/standalone (set in next.config.ts)
#   runner   — copies only standalone server + static files; no node_modules
#               needed (~5× smaller image than copying full .next + node_modules)
#
# IMPORTANT: NEXT_PUBLIC_* vars are inlined into JavaScript at build time.
# Changing the API URL requires a rebuild — you cannot override at runtime.
# Pass: docker-compose build --build-arg NEXT_PUBLIC_API_URL=http://<ip>:5000
# ══════════════════════════════════════════════════════════════════════════════

# ── Stage 1: install deps ─────────────────────────────────────────────────────
FROM node:20-alpine AS deps

WORKDIR /app

# Copy lock files only — maximises npm ci layer cache
COPY package.json package-lock.json ./

# npm ci: deterministic, lock-file-strict install (no hoisting surprises)
RUN npm ci

# ── Stage 2: build ────────────────────────────────────────────────────────────
FROM node:20-alpine AS builder

WORKDIR /app

# Suppress Next.js telemetry pings during build
ENV NEXT_TELEMETRY_DISABLED=1

COPY --from=deps /app/node_modules ./node_modules
COPY . .

# Bake the backend URL into the JS bundle.
# next.config.ts sets output:"standalone" → emits .next/standalone/server.js
ARG NEXT_PUBLIC_API_URL
ENV NEXT_PUBLIC_API_URL=$NEXT_PUBLIC_API_URL

RUN npm run build

# ── Stage 3: lean runner ──────────────────────────────────────────────────────
FROM node:20-alpine AS runner

WORKDIR /app

ENV NODE_ENV=production \
    NEXT_TELEMETRY_DISABLED=1 \
    PORT=3000 \
    HOSTNAME="0.0.0.0"

# Non-root user — standard practice for Next.js containers
RUN addgroup --system --gid 1001 nodejs && \
    adduser  --system --uid 1001 nextjs

# Standalone bundle is a single Node.js server — no node_modules required.
# Static assets and public/ must sit alongside the standalone server.js.
COPY --from=builder --chown=nextjs:nodejs /app/.next/standalone ./
COPY --from=builder --chown=nextjs:nodejs /app/.next/static     ./.next/static
COPY --from=builder --chown=nextjs:nodejs /app/public           ./public

USER nextjs

EXPOSE 3000

# HTTP health check using Node (guaranteed present; no wget/curl needed on alpine)
HEALTHCHECK --interval=30s --timeout=10s --start-period=30s --retries=3 \
    CMD node -e \
        "require('http').get('http://localhost:3000/',\
        (r)=>process.exit(r.statusCode<500?0:1))\
        .on('error',()=>process.exit(1))"

# Standalone Next.js server — no npm wrapper, starts ~200ms faster
CMD ["node", "server.js"]
