FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TZ=America/Santiago

RUN apt-get update && apt-get install -y --no-install-recommends \
    tzdata \
    libglib2.0-0 \
    libgl1 \
    libgomp1 \
    tesseract-ocr \
    tesseract-ocr-spa \
    && ln -snf /usr/share/zoneinfo/$TZ /etc/localtime && echo $TZ > /etc/timezone \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY worker/requirements.txt /app/worker/requirements.txt
RUN pip install --no-cache-dir -r /app/worker/requirements.txt \
    && patchright install chromium \
    && patchright install-deps chromium

COPY parsers.py /app/parsers.py
COPY jumbo_parsers.py /app/jumbo_parsers.py
COPY supermarkets.py /app/supermarkets.py
COPY scraping_strategy.py /app/scraping_strategy.py
COPY scraper.py /app/scraper.py
COPY jumbo_scraper.py /app/jumbo_scraper.py
COPY db /app/db
COPY worker /app/worker
COPY tests /app/tests

RUN mkdir -p /app/data/images /app/.browser_profile /app/.browser_profile_jumbo

CMD ["python", "-m", "worker.main"]
