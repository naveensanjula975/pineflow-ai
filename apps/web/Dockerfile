FROM node:24-slim AS base
WORKDIR /repo
RUN corepack enable
# pnpm-lock.yaml is copied when it exists. Commit it so that builds are reproducible.
COPY package.json pnpm-workspace.yaml pnpm-lock.yaml* ./
COPY apps/web/package.json apps/web/
COPY packages/api-client/package.json packages/api-client/
COPY packages/webhook-contract/package.json packages/webhook-contract/
RUN pnpm install

FROM base AS dev
COPY . .
CMD ["pnpm", "--filter", "web", "dev", "--hostname", "0.0.0.0"]

FROM base AS build
COPY . .
# NEXT_PUBLIC_* values are compiled into the bundle, so they must be set at build time.
ARG NEXT_PUBLIC_API_URL NEXT_PUBLIC_SUPABASE_URL NEXT_PUBLIC_SUPABASE_ANON_KEY
ENV NEXT_PUBLIC_API_URL=$NEXT_PUBLIC_API_URL NEXT_PUBLIC_SUPABASE_URL=$NEXT_PUBLIC_SUPABASE_URL NEXT_PUBLIC_SUPABASE_ANON_KEY=$NEXT_PUBLIC_SUPABASE_ANON_KEY
RUN pnpm --filter web build

FROM node:24-slim AS production
WORKDIR /app
ENV NODE_ENV=production HOSTNAME=0.0.0.0 PORT=3000
COPY --from=build /repo/apps/web/.next/standalone ./
COPY --from=build /repo/apps/web/.next/static ./apps/web/.next/static
COPY --from=build /repo/apps/web/public ./apps/web/public
USER node
EXPOSE 3000
CMD ["node", "apps/web/server.js"]
