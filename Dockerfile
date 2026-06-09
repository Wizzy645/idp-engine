FROM python:3.11-slim

# Install system dependencies: Tesseract, Poppler (for PyMuPDF), build tools
RUN apt-get update && apt-get install -y \
    tesseract-ocr \
    tesseract-ocr-eng \
    libtesseract-dev \
    poppler-utils \
    libmagic1 \
    build-essential \
    git \
    && rm -rf /var/lib/apt/lists/*

# Install spaCy and English language model (required by Presidio)
RUN pip install --no-cache-dir spacy==3.7.4 \
    && python -m spacy download en_core_web_lg

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
