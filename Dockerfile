FROM python:3.12-slim

# Node.js + uv let MCP servers started via `npx` / `uvx` work out of the box.
RUN apt-get update \
    && apt-get install -y --no-install-recommends nodejs npm ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir uv

WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip install --no-cache-dir .

ENV DATA_DIR=/app/data PYTHONUNBUFFERED=1
VOLUME ["/app/data"]
CMD ["tg-agent"]
