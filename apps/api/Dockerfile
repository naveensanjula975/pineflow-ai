FROM python:3.13-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/opt/venv PATH=/opt/venv/bin:$PATH
WORKDIR /app
RUN pip install --no-cache-dir "uv>=0.9,<1"
# uv.lock is copied when it exists. Commit it so that builds are reproducible.
COPY pyproject.toml uv.lock* ./
ARG INSTALL_DEV=false
RUN if [ "$INSTALL_DEV" = "true" ]; then uv sync; else uv sync --no-dev; fi
COPY . .
RUN useradd --system --no-create-home app
USER app
EXPOSE 8000
# Access logs stay off because webhook URLs contain tokens. Set FORWARDED_ALLOW_IPS to your proxy.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log", "--proxy-headers", "--timeout-graceful-shutdown", "20"]
