FROM node:22-alpine
WORKDIR /app

COPY worker.js ./

USER node
EXPOSE 9100

ENV GATEWAY_URL=http://gateway:3000

CMD ["node", "worker.js"]