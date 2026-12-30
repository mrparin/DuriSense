# Built from the root of the repository, because the lock file is there. See infrastructure/server/compose.yml.
FROM node:22.20-alpine AS build
WORKDIR /repo
ENV NEXT_TELEMETRY_DISABLED=1
COPY package.json package-lock.json ./
COPY frontend/package.json ./frontend/
RUN npm ci --no-audit --no-fund
COPY frontend ./frontend
ARG DURISENSE_BASE_PATH=
RUN npm run build

FROM node:22.20-alpine
WORKDIR /app
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 HOSTNAME=0.0.0.0 PORT=3000
COPY --from=build /repo/frontend/.next/standalone ./
COPY --from=build /repo/frontend/.next/static ./frontend/.next/static
COPY --from=build /repo/frontend/public ./frontend/public
# Pictures are made smaller once and then kept here.
RUN mkdir -p frontend/.next/cache && chown node:node frontend/.next/cache
USER node
EXPOSE 3000
CMD ["node", "frontend/server.js"]
