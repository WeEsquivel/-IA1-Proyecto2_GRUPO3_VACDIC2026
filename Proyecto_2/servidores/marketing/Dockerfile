FROM node:22-slim AS compilar
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY tsconfig.json ./
COPY src ./src
RUN npm run build

FROM node:22-slim
ENV NODE_ENV=production \
    HOST=0.0.0.0 \
    PUERTO=8003 \
    MODELOS_DIR=/app/models
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --omit=dev && npm cache clean --force
COPY --from=compilar /app/dist ./dist
RUN mkdir -p /app/models && chown -R node:node /app
USER node
EXPOSE 8003
CMD ["node", "dist/index.js"]
