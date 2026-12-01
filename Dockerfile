
# 1. Use Python base image
FROM python:3.12-slim

# 2. Set working directory
WORKDIR /app

# 3. Prevent Python from generating bytecode
ENV PYTHONDONTWRITEBYTECODE=1

# 4. Ensure Python logs are sent directly to the terminal
ENV PYTHONUNBUFFERED=1

# 5. Copy dependency file
COPY requirements.txt .

# 6. Install dependencies
RUN pip install --no-cache-dir -r requirements.txt

# Create a non-root application user
RUN groupadd --gid 10001 app && \
    useradd --uid 10001 --gid app --create-home --shell /usr/sbin/nologin app

# Create directory for Prometheus multiprocess metrics
RUN mkdir -p /tmp/prometheus-multiproc && \
    chown -R app:app /app /tmp/prometheus-multiproc

# 7. Copy application code
COPY --chown=app:app . .

# Switch to non-root user
USER app

# 8. Expose application port
EXPOSE 8000

# 9. Start Gunicorn with Uvicorn workers

CMD ["sh", "-c", "rm -f /tmp/prometheus-multiproc/* && exec gunicorn main:app --workers 4 --worker-class uvicorn_worker.UvicornWorker --bind 0.0.0.0:8000 --keep-alive 10 --config gunicorn.conf.py"]
