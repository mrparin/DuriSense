# Built from the root of the repository, because it uses the code of services/node-red.
FROM node:22.20-alpine
WORKDIR /app/services/orchard-bridge
ENV NODE_ENV=production
COPY services/orchard-bridge/package.json services/orchard-bridge/package-lock.json ./
RUN npm ci --omit=dev --ignore-scripts --no-audit --no-fund
COPY services/node-red/node-sensor-bridge.js services/node-red/queue.js ../node-red/
COPY services/orchard-bridge/main.mjs ./
RUN mkdir /data && chown node:node /data
USER node
CMD ["node", "main.mjs"]
