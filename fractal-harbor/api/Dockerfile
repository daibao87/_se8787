FROM node:24-alpine
WORKDIR /app
ENV NODE_ENV=production

# 先裝套件再複製程式：只改程式時，這兩層會用快取，不必重新下載
COPY package.json package-lock.json ./
RUN npm ci --omit=dev

COPY server.js ./
USER node
EXPOSE 3000
CMD ["node", "server.js"]
