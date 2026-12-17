FROM python:3.11-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1
WORKDIR /app
COPY requirements.txt .
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg libgomp1 \
 && rm -rf /var/lib/apt/lists/* \
 && pip install --only-binary=:all: --no-cache-dir -r requirements.txt \
 && python -c "import numpy, sherpa_onnx"
COPY transcribe.py .
ENTRYPOINT ["python", "/app/transcribe.py"]
