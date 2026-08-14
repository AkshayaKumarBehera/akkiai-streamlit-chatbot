FROM python:3.12-slim

WORKDIR /app

# curl: used only by the HEALTHCHECK below, to hit Streamlit's own health endpoint.
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*

# Copied explicitly (not `COPY . .`) so nothing outside the actual runtime
# surface — tests, .env, docs, docker-compose.yml — ever lands in the image.
COPY pyproject.toml ./
COPY app.py ./
COPY config ./config
COPY models ./models
COPY services ./services
COPY ui ./ui
COPY utils ./utils
COPY assets ./assets
COPY prompts ./prompts
COPY .streamlit ./.streamlit

# psycopg[binary] ships prebuilt wheels for linux/amd64 and linux/arm64, so no
# compiler/libpq-dev is needed here. Only [project] deps are installed —
# never the `dev` extra (pytest/ruff/pytest-cov have no business in this image).
RUN pip install --no-cache-dir .

RUN useradd --create-home --uid 1000 appuser && chown -R appuser:appuser /app
USER appuser

EXPOSE 8501

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD curl --fail http://localhost:8501/_stcore/health || exit 1

ENTRYPOINT ["streamlit", "run", "app.py", "--server.port=8501", "--server.address=0.0.0.0"]
