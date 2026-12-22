FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN apt-get update && apt-get install -y --no-install-recommends \
    libreoffice-writer \
    fonts-liberation \
    fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY pyproject.toml ./
RUN pip install --no-cache-dir .

COPY app ./app
COPY config ./config
COPY templates ./templates
COPY skills ./skills
COPY scripts ./scripts

RUN mkdir -p /app/data /app/generated

EXPOSE 8765

# Default: run Streamable HTTP MCP server (override command to run Telegram bot)
CMD ["python", "-m", "app.mcp_server", "--transport", "streamable-http", "--host", "0.0.0.0", "--port", "8765"]
