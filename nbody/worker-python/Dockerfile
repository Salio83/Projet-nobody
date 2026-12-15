FROM python:3.13-alpine
WORKDIR /app

# Pour afficher les prints dans les logs
ENV PYTHONUNBUFFERED=1 \
    GATEWAY_URL=http://gateway:3000

COPY worker.py ./

RUN adduser -D -u 1000 worker
USER worker

EXPOSE 9100

CMD ["python", "worker.py"]
