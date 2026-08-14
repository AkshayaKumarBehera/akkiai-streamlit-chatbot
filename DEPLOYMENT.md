# Deployment

This app needs two things to run anywhere: the `OPENAI_API_KEY` secret, and a
reachable Postgres database (`DATABASE_URL`) for chat history and accounts —
see [Environment variables](#environment-variables) below for the full list.
Platform UIs and CLI flags below were current as of this writing; deployment
platforms change their consoles/CLIs fairly often, so treat file paths and
flag names as "point in the right direction," and confirm against each
platform's current docs before relying on them.

## Build and run the image locally

```bash
docker build -t chatbot .
docker run --rm -p 8501:8501 --env-file .env \
  -e DATABASE_URL=postgresql://chatbot:chatbot@host.docker.internal:5432/chatbot \
  chatbot
```

`host.docker.internal` resolves to your host machine from inside the
container (works on Docker Desktop for Mac/Windows; on Linux, add
`--add-host=host.docker.internal:host-gateway` or point at a real host/IP
instead). Or run the whole stack, app included, via Compose:

```bash
cp .env.example .env   # then set OPENAI_API_KEY, if you haven't already
docker compose up --build
```

`docker-compose.yml`'s `app` service already overrides `DATABASE_URL` to
point at the `postgres` service by its Compose network name, not `localhost`
— see the comment in that file for why.

## Environment variables

| Variable | Required | Notes |
|---|---|---|
| `OPENAI_API_KEY` | **Yes** | Secret. Never in plaintext env vars in production — use each platform's secret manager (below). |
| `DATABASE_URL` | **Yes** (has a `localhost` default meant for local dev only) | Secret-adjacent — contains a DB password. Postgres connection string. |
| `OPENAI_MODEL` | No (default `gpt-4.1`) | `MODEL_NAME` also accepted, legacy alias. |
| `SYSTEM_PROMPT` | No | |
| `MAX_HISTORY_TURNS` | No (default `20`) | |
| `MAX_INPUT_CHARS` | No (default `4000`) | |
| `TEMPERATURE` | No (default `0.7`) | |
| `MAX_TOKENS` | No (default `1024`) | |
| `REQUEST_TIMEOUT_SECONDS` | No (default `30`) | |
| `MAX_RETRIES` | No (default `3`) | |
| `LOG_LEVEL` | No (default `INFO`) | |
| `LOG_FILE` | No (default `logs/app.log`) | Ephemeral inside a container — see "Logging in production" below. |

General rules for all four platforms:

- Never commit a real `.env`. `.gitignore` already excludes it; `.dockerignore`
  keeps it out of the image build context too.
- Treat `OPENAI_API_KEY` and `DATABASE_URL` as secrets specifically — use the
  platform's secret store (Streamlit Cloud Secrets, Azure App Service "Secrets"
  application settings, AWS Secrets Manager, or Google Secret Manager), not a
  plain environment variable, for anything with production traffic.
- If a key is ever exposed (committed, logged, pasted somewhere public),
  rotate it at platform.openai.com immediately — `utils/logger.py`'s
  `RedactingFormatter` redacts `sk-...` patterns from this app's *own* log
  output, but that's a safety net for this app's logs specifically, not a
  substitute for treating the key as a secret everywhere else.

### Logging in production

`utils/logger.py` already writes to both stdout and a rotating file. In a
container, the file (`LOG_FILE`, default `logs/app.log`) lives in the
container's writable layer — it disappears when the container is replaced,
which happens routinely on every one of these platforms (redeploys, scaling
events, Cloud Run's scale-to-zero). **Stdout is what actually matters in
production**: every platform below collects it natively (`docker logs`,
Azure Log Stream, CloudWatch Logs, Cloud Logging) — no extra configuration
needed, since `configure_logging` already attaches a console handler
unconditionally.

---

## Streamlit Community Cloud

Doesn't use Docker at all — it deploys straight from a GitHub repo and runs
`streamlit run app.py` in a managed environment, installing from
`requirements.txt` (that's why one exists in this repo alongside
`pyproject.toml`, kept in sync manually).

**The database is the real constraint here.** Streamlit Community Cloud is a
pure app host — it doesn't run or attach a Postgres instance for you. You
need an externally-hosted Postgres reachable over the public internet (e.g.
Neon, Supabase, Railway, or a cloud provider's managed Postgres with public
access enabled) before deploying.

1. Push this repo to GitHub (public or private, both supported).
2. On [share.streamlit.io](https://share.streamlit.io), "New app" → pick the
   repo/branch → set the main file path to `app.py`.
3. In the app's **Settings → Secrets**, add a TOML block:
   ```toml
   OPENAI_API_KEY = "sk-..."
   DATABASE_URL = "postgresql://user:pass@your-postgres-host:5432/chatbot?sslmode=require"
   ```
   Streamlit Community Cloud injects Secrets as environment variables at
   startup (in addition to being readable via `st.secrets`), which is what
   lets `config.Config` (a `pydantic-settings` `BaseSettings`) pick them up
   with no code changes — verify this is still current behavior in Streamlit's
   docs at deploy time, since it's the one point in this guide this project
   can't test directly.
   `sslmode=require` matters here specifically — most managed Postgres
   providers require or strongly prefer TLS for public-internet connections.
4. Deploy. Redeploys happen automatically on push to the tracked branch.

No health check, port, or Dockerfile config needed — the platform handles
all of that.

---

## Azure App Service (Web App for Containers)

```bash
# 1. Build and push to Azure Container Registry
az acr create --name <acrName> --resource-group <rg> --sku Basic
az acr login --name <acrName>
docker build -t <acrName>.azurecr.io/chatbot:latest .
docker push <acrName>.azurecr.io/chatbot:latest

# 2. Managed Postgres
az postgres flexible-server create --resource-group <rg> --name <pgServerName> \
  --admin-user chatbot --admin-password <strong-password> --database-name chatbot \
  --public-access 0.0.0.0-255.255.255.255   # or a narrower range — see note below

# 3. App Service, pointed at the container image
az appservice plan create --name <planName> --resource-group <rg> --is-linux --sku B1
az webapp create --resource-group <rg> --plan <planName> --name <appName> \
  --deployment-container-image-name <acrName>.azurecr.io/chatbot:latest

# 4. Environment variables + the port App Service needs to know about
az webapp config appsettings set --resource-group <rg> --name <appName> --settings \
  WEBSITES_PORT=8501 \
  OPENAI_API_KEY=<secret> \
  DATABASE_URL="postgresql://chatbot:<strong-password>@<pgServerName>.postgres.database.azure.com:5432/chatbot?sslmode=require"
```

- `WEBSITES_PORT=8501` is required — without it App Service doesn't know
  which port the container's actually listening on and health checks fail.
- For secrets specifically (not the whole `az webapp config appsettings set`
  command, which is fine for non-secret config), prefer Azure Key Vault
  references in the app setting value (`@Microsoft.KeyVault(...)`) over
  plaintext, once you're past initial setup.
- The `--public-access` range above is broad for simplicity — narrow it to
  App Service's outbound IPs (`az webapp show --query outboundIpAddresses`)
  or use a VNet integration + private endpoint for anything beyond a demo.
- App Service's own health probe hits `/` by default, which Streamlit serves
  fine; the container's own `HEALTHCHECK` (from the `Dockerfile`) is
  independent of this and mainly useful for local `docker run`/Compose.

---

## AWS ECS (Fargate)

```bash
# 1. Build and push to ECR
aws ecr create-repository --repository-name chatbot
aws ecr get-login-password | docker login --username AWS --password-stdin <account>.dkr.ecr.<region>.amazonaws.com
docker build -t <account>.dkr.ecr.<region>.amazonaws.com/chatbot:latest .
docker push <account>.dkr.ecr.<region>.amazonaws.com/chatbot:latest

# 2. Store secrets in Secrets Manager rather than plaintext task-def env vars
aws secretsmanager create-secret --name chatbot/openai-api-key --secret-string <key>
aws secretsmanager create-secret --name chatbot/database-url --secret-string "postgresql://..."
```

3. Managed Postgres: an RDS PostgreSQL instance (or Aurora PostgreSQL),
   in the same VPC as the ECS service, not publicly accessible — ECS tasks
   reach it over the VPC network, so no `sslmode=require`-over-the-internet
   concern like the previous two platforms.
4. Task definition — the part that matters is referencing secrets by ARN
   instead of inlining them:
   ```json
   {
     "containerDefinitions": [{
       "name": "chatbot",
       "image": "<account>.dkr.ecr.<region>.amazonaws.com/chatbot:latest",
       "portMappings": [{ "containerPort": 8501 }],
       "secrets": [
         { "name": "OPENAI_API_KEY", "valueFrom": "arn:aws:secretsmanager:<region>:<account>:secret:chatbot/openai-api-key" },
         { "name": "DATABASE_URL", "valueFrom": "arn:aws:secretsmanager:<region>:<account>:secret:chatbot/database-url" }
       ],
       "environment": [
         { "name": "LOG_LEVEL", "value": "INFO" }
       ],
       "logConfiguration": {
         "logDriver": "awslogs",
         "options": {
           "awslogs-group": "/ecs/chatbot",
           "awslogs-region": "<region>",
           "awslogs-stream-prefix": "chatbot"
         }
       }
     }]
   }
   ```
   `secrets` (pulled from Secrets Manager/SSM at task start) vs. plain
   `environment` (visible in the task definition itself, including to anyone
   with read access to ECS) — that split is the actual point of using
   Secrets Manager at all here.
5. ECS Service, behind an Application Load Balancer: target group health
   check path `/_stcore/health`, port `8501`. Security groups: the ECS
   task's SG needs egress to the RDS instance's SG on port 5432, and the
   ALB's SG needs ingress from the internet (443/80) and the task SG needs
   ingress from the ALB's SG on 8501.

---

## Google Cloud Run

```bash
# 1. Build and push to Artifact Registry
gcloud artifacts repositories create chatbot --repository-format=docker --location=<region>
gcloud auth configure-docker <region>-docker.pkg.dev
docker build -t <region>-docker.pkg.dev/<project>/chatbot/app:latest .
docker push <region>-docker.pkg.dev/<project>/chatbot/app:latest

# 2. Secrets in Secret Manager
echo -n "<key>" | gcloud secrets create openai-api-key --data-file=-
echo -n "postgresql://chatbot:<password>@/chatbot?host=/cloudsql/<project>:<region>:<instance>" \
  | gcloud secrets create database-url --data-file=-

# 3. Cloud SQL for PostgreSQL (managed)
gcloud sql instances create <instance> --database-version=POSTGRES_16 --tier=db-f1-micro --region=<region>
gcloud sql databases create chatbot --instance=<instance>
gcloud sql users create chatbot --instance=<instance> --password=<password>

# 4. Deploy, connected to that Cloud SQL instance
gcloud run deploy chatbot \
  --image <region>-docker.pkg.dev/<project>/chatbot/app:latest \
  --region <region> \
  --port 8501 \
  --add-cloudsql-instances <project>:<region>:<instance> \
  --set-secrets OPENAI_API_KEY=openai-api-key:latest,DATABASE_URL=database-url:latest \
  --set-env-vars LOG_LEVEL=INFO
```

- **The `DATABASE_URL` shape is the platform-specific gotcha here.** Cloud
  Run talks to Cloud SQL over a Unix socket via the Cloud SQL Auth Proxy
  (wired in automatically by `--add-cloudsql-instances`), not a `host:port`
  TCP address — hence `?host=/cloudsql/PROJECT:REGION:INSTANCE` in the
  connection string above instead of `@host:5432`. `psycopg` (this app's
  Postgres driver) accepts that `host=` query-param form for Unix-socket
  connections without any code change.
- Cloud Run is request-driven and scales to zero by default — a cold start
  reconstructs this app's connection pool (`services/postgres_pool.py`,
  cached per-process via `functools.lru_cache`) from scratch, same as any
  fresh process start; nothing to configure differently for that.
- `--min-instances=1` avoids cold starts entirely, at the cost of paying for
  at least one always-on instance — a call worth making deliberately, not a
  default this guide assumes.
- Cloud Run injects its own liveness/readiness checks; `/_stcore/health` is
  what the container's own `Dockerfile` `HEALTHCHECK` uses, and Cloud Run's
  default TCP startup probe against the configured `--port` is enough on top
  of that for most cases.
