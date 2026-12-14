# DevOps Control Center

A self-hosted dashboard that brings application health, Docker containers, CI/CD pipelines, deployments,
server resources and database status into one interface. Built with Flask, PostgreSQL, Docker and
GitHub Actions, and deployable to Render.

> **About data honesty:** every number on the dashboard comes from a real source (HTTP probes, psutil, the Docker SDK,
> the GitHub API, PostgreSQL). Sample data exists only if you run `flask seed-demo`, and every such row is
> flagged `is_demo` and shown with a **DEMO** badge.

## Features

| Module | What it does | Data source |
|---|---|---|
| Overview | KPIs, health / deployment / CPU charts, delivery flow, system status, recent activity | All modules |
| Applications | Registers apps, probes their health endpoint, tracks status, HTTP code, response time, 24 h uptime | Live HTTP checks |
| Docker | Containers with image, status, CPU, memory, uptime, ports | Docker SDK |
| CI/CD | Workflow runs: repo, workflow, branch, commit, duration, status | GitHub Actions API |
| Deployments | History, logs, rollback records, filters, webhook for CI | PostgreSQL |
| Server | CPU, RAM, disk, uptime, network (clearly labelled *host* metrics) | psutil |
| Database | Availability, query latency, version, connections, size, row counts | PostgreSQL |
| Activity logs | Logins, deployments, pipeline failures, health changes, errors | PostgreSQL |
| Settings | Config status, environment, profile, password change, theme | Environment |

## Technology stack

Python 3.12 · Flask · SQLAlchemy · Flask-Migrate · Flask-Login · Flask-WTF (CSRF) · Flask-Limiter · PostgreSQL 16 ·
psutil · Docker SDK for Python · Chart.js · Lucide icons (both bundled locally, no CDN) · Pytest ·
Docker / Docker Compose · GitHub Actions · Docker Hub · Render

## Architecture

```mermaid
flowchart LR
  Dev[Developer] -- git push --> GH[GitHub repository]
  GH --> GA[GitHub Actions: test, build, push]
  GA --> DH[Docker Hub image]
  DH --> R[Render: container + PostgreSQL]
  R --> URL[Live URL]
  subgraph App [Flask container]
    UI[Browser UI] <--> API[REST API / Blueprints]
    API --> SVC[Services]
    SVC --> PG[(PostgreSQL)]
    SVC --> DK[Docker SDK]
    SVC --> PS[psutil]
    SVC --> GHA[GitHub API]
  end
```

```
app/
  __init__.py      application factory, error handlers, security headers
  config.py        environment-based configuration
  models/          User, Application, Deployment, PipelineRun, ActivityLog, MonitoringSnapshot
  routes/          auth (login), pages (HTML), api (REST)
  services/        health, docker, system, database, pipeline, overview, activity
  integrations/    GitHub Actions client
  utils/           responses, security, validation, logging
  templates/ static/   dark dashboard UI
migrations/        Alembic migrations
tests/             pytest suite
```

## Quick start (Docker Compose)

```bash
cp .env.example .env          # Windows PowerShell: Copy-Item .env.example .env
# edit .env: set SECRET_KEY, POSTGRES_PASSWORD, ADMIN_PASSWORD
docker compose up --build
```

Open http://localhost:5000 and sign in with `ADMIN_USERNAME` / `ADMIN_PASSWORD`.
Migrations and the first admin are created automatically on container start.

Generate a secret key: `python -c "import secrets; print(secrets.token_hex(32))"`

### Docker monitoring (optional, local only)

```bash
docker compose -f docker-compose.yml -f docker-compose.docker-monitoring.yml up --build
```

This mounts the Docker socket so the dashboard can list containers. Access to that socket is root-equivalent on
the host, so use it only on your own machine. Start/stop/restart buttons additionally need `DOCKER_CONTROL_ENABLED=true`
and an admin account. Container environment variables are never returned by the API.

## Run without Docker (development)

```bash
python -m venv .venv
.venv\Scripts\activate            # Windows   (macOS/Linux: source .venv/bin/activate)
pip install -r requirements-dev.txt
copy .env.example .env            # then edit it
flask db upgrade
flask bootstrap                   # creates the admin from .env + registers the dashboard itself
python run.py
```

Without `DATABASE_URL` the app falls back to a local SQLite file so you can start quickly. Production and the
Compose stack use PostgreSQL.

Optional sample data: `flask seed-demo` (remove with `flask purge-demo`).

## Environment variables

| Variable | Purpose |
|---|---|
| `SECRET_KEY` | Signs sessions and CSRF tokens (required) |
| `DATABASE_URL` | PostgreSQL URL (`postgresql://user:pass@host:5432/db`) |
| `ADMIN_USERNAME`, `ADMIN_EMAIL`, `ADMIN_PASSWORD` | First admin, created if no users exist (password 10+ chars) |
| `GITHUB_REPOSITORIES` | `owner/repo,owner/repo2` to monitor |
| `GITHUB_TOKEN` | Fine-grained token, read-only *Actions* permission |
| `DEPLOY_WEBHOOK_TOKEN` | Enables `POST /api/deployments/webhook` for CI |
| `DOCKER_CONTROL_ENABLED` | `true` allows start/stop/restart (default `false`) |
| `SELF_BASE_URL` | Public URL of this app for self-monitoring (defaults to localhost / Render URL) |

## Testing

```bash
pip install -r requirements-dev.txt
pytest
```

41 tests cover the health endpoint, authentication and authorization, CSRF, the REST API, input validation,
deployment records and rollbacks, database status, error handling, and the Docker, GitHub and health-check
integrations (external services are mocked).

**Manual test checklist**
1. `GET /api/health` returns `200` without logging in; stop PostgreSQL and it returns `503`.
2. Visit `/` while signed out: you are redirected to `/login`.
3. Add an application (Applications page) pointing at `https://<your-app>/api/health`: status turns *healthy*.
4. Add a URL that does not exist: status turns *unhealthy* and an error event appears in Activity logs.
5. Record a deployment, open its logs, record a second one, press *Roll back* on the newer one.
6. Server page: CPU and memory update every 5 seconds.
7. Sign in as a `viewer` user: admin buttons are hidden and the API returns `403`.

## CI/CD (GitHub Actions)

`.github/workflows/ci-cd.yml` runs on every push and pull request:

1. **test**: checkout, set up Python, install dependencies, run pytest, and apply migrations to a real PostgreSQL service.
2. **build-and-push** (push to `main` only): log in to Docker Hub with secrets, build the image, push `latest` and `<commit sha>` tags.
3. **deploy**: if `RENDER_DEPLOY_HOOK_URL` exists, trigger Render with the new image, wait for `/api/health`, and record the deployment in the dashboard.

Repository secrets (*Settings → Secrets and variables → Actions*):

| Secret | Required | Description |
|---|---|---|
| `DOCKERHUB_USERNAME` | for push | Docker Hub username |
| `DOCKERHUB_TOKEN` | for push | Docker Hub access token (not your password) |
| `RENDER_DEPLOY_HOOK_URL` | for deploy | Render service → Settings → Deploy Hook |
| `RENDER_APP_URL` | optional | e.g. `https://devops-control-center.onrender.com` |
| `DEPLOY_WEBHOOK_TOKEN` | optional | Same value as the app's `DEPLOY_WEBHOOK_TOKEN` |

## Deploy to Render

**Option A, Blueprint (simplest):** push the repo to GitHub → Render → *New → Blueprint* → pick the repo.
`render.yaml` creates the web service (built from the Dockerfile) and a PostgreSQL database.
Then set `ADMIN_EMAIL` and `ADMIN_PASSWORD` in the service's *Environment* tab.

**Option B, image from Docker Hub (matches the CI pipeline):** *New → Web Service → Existing image* →
`docker.io/<your-user>/devops-control-center:latest`. Create a Render PostgreSQL database and set
`DATABASE_URL` (internal connection string), `SECRET_KEY`, `APP_ENV=production`, `ADMIN_*`.
Set the health check path to `/api/health`. Copy the Deploy Hook URL into the `RENDER_DEPLOY_HOOK_URL` secret.

Verify: open `https://<service>.onrender.com/api/health`, expect `{"status":"success","data":{"status":"healthy",...}}`.
Render's plans and free-tier limits change, so check their current documentation.

## API reference

All responses use one envelope: `{"status": "success|error", "data": ..., "meta": {...}}`
(errors: `{"status":"error","error":{"code","message","details?"}}`).
Everything except `/api/health` and the webhook needs a signed-in session. Write requests need the
`X-CSRFToken` header (the UI sends it automatically).

| Method | Path | Role | Description |
|---|---|---|---|
| GET | `/api/health` | public | Liveness + database check (200 / 503) |
| GET | `/api/overview` | any | Aggregated dashboard data |
| GET | `/api/applications` | any | Registered apps with stored status |
| POST | `/api/applications` | admin | Register an app |
| DELETE | `/api/applications/<id>` | admin | Remove an app |
| GET | `/api/applications/health` | any | Run live probes for all apps |
| POST | `/api/applications/<id>/check` | any | Probe one app |
| GET | `/api/docker/containers` | any | Containers with stats |
| POST | `/api/docker/containers/<id>/<action>` | admin | start / stop / restart, only if `DOCKER_CONTROL_ENABLED=true` |
| GET | `/api/pipelines` | any | Workflow runs (auto-syncs from GitHub) |
| POST | `/api/pipelines/sync` | admin | Force a GitHub sync |
| GET | `/api/deployments` | any | Latest deployment per app + counters |
| GET | `/api/deployments/history` | any | Paginated history (`page, per_page, environment, status, application_id`) |
| GET | `/api/deployments/<id>` | any | One deployment with logs |
| POST | `/api/deployments` | admin | Record a deployment |
| POST | `/api/deployments/<id>/rollback` | admin | Record a rollback (does not touch servers) |
| POST | `/api/deployments/webhook` | token | CI records a deployment (`X-Deploy-Token`) |
| GET | `/api/monitoring/system` | any | Host metrics (psutil) |
| GET | `/api/monitoring/history` | any | CPU / memory samples (`minutes`) |
| GET | `/api/database/status` | any | Database health |
| GET | `/api/activity-logs` | any | Events (`severity, category, limit`) |
| GET | `/api/settings` | any | Config status, environment, profile |
| POST | `/api/settings/password` | any | Change own password |

## Security notes

- Passwords hashed with salted scrypt; sign-in is rate limited; login timing does not reveal whether a user exists.
- Session cookies are `HttpOnly`, `SameSite=Lax`, and `Secure` in production. CSRF protection on every state-changing request.
- Strict Content-Security-Policy, no inline scripts, `X-Frame-Options: DENY`.
- Role-based access: `admin` vs `viewer`. API is private by default (allow-list of public endpoints).
- Secrets only from environment variables; the API never returns tokens, connection strings or container env vars.
- The container runs as a non-root user. Docker socket access is opt-in, local-only and documented as high risk.
- Application URLs are fetched by the server. Only admins can add them, but on a shared network, restrict outbound access to internal addresses.
- Rate limiting uses in-memory storage per worker; set `RATELIMIT_STORAGE_URI` to Redis when you scale out.

## Screenshots

Add your own after the first run, for example `docs/overview.png`, `docs/docker.png`, `docs/deployments.png`.

## Future improvements

Alerting (email/Slack) on state changes · Redis-backed rate limiting and caching · scheduled background health checks ·
AWS deployment (ECS Fargate + RDS) via Terraform · per-user API tokens · Prometheus metrics endpoint · log streaming from containers.
