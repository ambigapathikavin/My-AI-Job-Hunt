# Official career-ops Web App (Next.js 16 + Node 22)
# Deploy on Render, Railway, or Fly.io (protect with Basic Auth / Cloudflare Access!)
FROM node:22-slim

WORKDIR /app
ENV PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1
ENV NODE_ENV=production
ENV PORT=3000

COPY package*.json ./
RUN npm install --no-audit --no-fund

COPY . .

WORKDIR /app/web
RUN npm install --no-audit --no-fund && npm run build

EXPOSE 3000
CMD ["sh", "-c", "node server.mjs start -H 0.0.0.0 -p ${PORT:-3000}"]
