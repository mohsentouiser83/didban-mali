ARG DIDBAN_NODE_IMAGE=public.ecr.aws/docker/library/node:22-bookworm-slim
FROM ${DIDBAN_NODE_IMAGE} AS build
WORKDIR /app
RUN corepack enable && corepack prepare pnpm@12.16.1 --activate
COPY package.json pnpm-workspace.yaml pnpm-lock.yaml ./
COPY apps/web/package.json apps/web/package.json
# The Node 22 base image already provides the runtime for container builds.
RUN --mount=type=cache,id=didban-day0-pnpm,target=/root/.local/share/pnpm/store pnpm install --frozen-lockfile --no-runtime
COPY apps/web apps/web
ENV NEXT_TELEMETRY_DISABLED=1 DIDBAN_API_URL=http://api:8000
RUN pnpm --dir apps/web build

FROM ${DIDBAN_NODE_IMAGE} AS runtime
WORKDIR /app
COPY --from=build --chown=node:node /app /app
WORKDIR /app/apps/web
USER node
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 DIDBAN_API_URL=http://api:8000
EXPOSE 3000
CMD ["node", "node_modules/next/dist/bin/next", "start", "--hostname", "0.0.0.0", "--port", "3000"]
