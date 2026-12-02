FROM node:22-alpine
WORKDIR /server
COPY package.json package-lock.json ./
RUN npm ci --omit=dev
COPY server.js ./

EXPOSE 4000
ENV PORT=4000
ENV DATA_DIR=/data


CMD ["node", "server.js"]