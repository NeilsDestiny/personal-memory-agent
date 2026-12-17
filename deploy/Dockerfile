FROM python:3.11-slim-bookworm
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PMA_DATA=/data PMA_AUTH=/auth
COPY deploy/requirements.txt .
RUN pip install --no-cache-dir --only-binary=:all: -r requirements.txt
COPY backend backend
COPY frontend frontend
USER 1001:1001
ENTRYPOINT ["python","-m","uvicorn","backend.main:app","--no-proxy-headers","--no-access-log","--port","18080"]
