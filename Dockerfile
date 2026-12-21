FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Install Python dependencies first for better layer caching.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Create persistent SQLite and evaluation results directories owned by non-root user.
RUN mkdir -p /data /app/mesures /app/resultats /app/evaluation/results && chown -R 1000:1000 /data /app/mesures /app/resultats /app/evaluation/results

# Copy application packages, data, static frontend, and tests.
COPY config.py console_logger.py ./
COPY llm ./llm
COPY prompts ./prompts
COPY tools ./tools
COPY nodes ./nodes
COPY graph ./graph
COPY server ./server
COPY evaluation ./evaluation
COPY data ./data
COPY static ./static
COPY tests ./tests

USER 1000
EXPOSE 8080

CMD ["python", "-m", "server.web_portal"]
