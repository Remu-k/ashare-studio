FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    ASHARE_STUDIO_HOST=0.0.0.0 \
    ASHARE_STUDIO_PORT=8080 \
    ASHARE_STUDIO_DATA_DIR=/app/data

WORKDIR /app

# Install ashare-bt from GitHub (or local wheel in offline builds) and ashare-studio
RUN apt-get update && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml README.md ./
COPY src ./src

RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir "ashare-bt @ git+https://github.com/Remu-k/ashare-bt.git@v0.2.0" \
    && pip install --no-cache-dir ".[akshare]"

VOLUME ["/app/data"]
EXPOSE 8080

CMD ["ashare-studio", "serve", "--host", "0.0.0.0", "--port", "8080"]
