# KFSGuard backend (FastAPI) with Tesseract OCR (English + Hindi) and FreeSans (Latin + Devanagari) for PDF reports.
FROM python:3.13-slim
RUN apt-get update && apt-get install -y --no-install-recommends \
        tesseract-ocr tesseract-ocr-eng tesseract-ocr-hin tesseract-ocr-osd fonts-freefont-ttf \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt
COPY backend backend
# Run as an unprivileged user: a flaw in a document parser must not get root in the container.
RUN useradd --create-home --uid 10001 kfs && chown -R kfs /app
USER kfs
ENV PYTHONUNBUFFERED=1 PORT=8000
EXPOSE 8000
CMD ["sh", "-c", "uvicorn backend.app:app --host 0.0.0.0 --port ${PORT}"]
