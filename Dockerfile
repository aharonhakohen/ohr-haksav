FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    OMP_NUM_THREADS=4 \
    MKL_NUM_THREADS=4 \
    OPENBLAS_NUM_THREADS=4 \
    OHR_HAKSAV_MODEL_DIR=/app/model_assets \
    OHR_HAKSAV_LOG_STDOUT_ONLY=1 \
    OHR_HAKSAV_OFFLINE_ONLY=1

WORKDIR /app

# Install LibreOffice headless + Hebrew/Unicode fonts for direct BiDi PDF export parity
RUN apt-get update -qq \
    && apt-get install -y -qq --no-install-recommends \
        libreoffice-writer-nogui \
        fonts-culmus \
        fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

# Install CPU-only PyTorch explicitly via --index-url so pip never pulls ~3 GB CUDA wheels from PyPI
RUN pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu torch>=2.2.0

COPY requirements-web.txt .
RUN pip install --no-cache-dir -r requirements-web.txt

COPY core/ ./core/
COPY web/ ./web/
COPY model_assets/ ./model_assets/
COPY assets/ohr_haksav.ico ./assets/ohr_haksav.ico
COPY assets/ohr_haksav.png ./assets/ohr_haksav.png
COPY version.json .

RUN test -s /app/model_assets/mishkefet-v1.pt \
    && test -s /app/model_assets/hebrew_words.json \
    && test -s /app/model_assets/trocr-small-handwritten/model.safetensors \
    && test -s /app/model_assets/heocr-reader-modern/heocr_lines_modern.onnx \
    && test -s /app/model_assets/heocr-reader-print/heocr-reader-print-v1.1.onnx \
    && test -s /app/assets/ohr_haksav.ico \
    && test -s /app/assets/ohr_haksav.png \
    && useradd --create-home --shell /bin/bash appuser \
    && chown -R appuser:appuser /app

USER appuser

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/api/health', timeout=3)"

CMD ["uvicorn", "web.app:app", "--host", "0.0.0.0", "--port", "8080", "--proxy-headers", "--forwarded-allow-ips=*"]
