FROM python:3.12-alpine AS frontend
WORKDIR /app
RUN pip install --no-cache-dir Flask==3.1.2 redis==5.2.1
COPY frontend.py .
ARG APP_VERSION=v1
ENV APP_VERSION=${APP_VERSION} PYTHONUNBUFFERED=1
EXPOSE 5000
CMD ["python", "frontend.py"]

FROM python:3.12-alpine AS payment
WORKDIR /app
COPY payment.py .
ENV PYTHONUNBUFFERED=1
EXPOSE 5001
CMD ["python", "payment.py"]

FROM alpine:latest AS broken
CMD ["sh", "-c", "echo 'lab3: intentional startup failure' >&2; exit 42"]
