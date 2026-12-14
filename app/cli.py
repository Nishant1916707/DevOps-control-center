"""Custom `flask <command>` helpers."""
import os
import random
from datetime import timedelta

import click

from .extensions import db
from .models import Application, Deployment, PipelineRun, User
from .utils.timeutils import utcnow


def _create_admin(username, email, password):
    user = User(username=username, email=email.lower(), role="admin")
    user.set_password(password)
    db.session.add(user)
    db.session.commit()
    return user


def register_cli(app):
    @app.cli.command("create-admin")
    @click.option("--username", prompt=True)
    @click.option("--email", prompt=True)
    @click.password_option()
    def create_admin(username, email, password):
        """Create an administrator account interactively."""
        if len(password) < 10:
            raise click.ClickException("Password must be at least 10 characters.")
        _create_admin(username, email, password)
        click.echo(f"Admin '{username}' created.")

    @app.cli.command("bootstrap")
    def bootstrap():
        """Idempotent first-run setup: admin user (from env) + this dashboard as a monitored app."""
        if User.query.count() == 0:
            pw = os.getenv("ADMIN_PASSWORD", "")
            if len(pw) >= 10:
                _create_admin(os.getenv("ADMIN_USERNAME", "admin"),
                              os.getenv("ADMIN_EMAIL", "admin@example.com"), pw)
                click.echo("Created first admin user from environment variables.")
            else:
                click.echo("WARNING: no users exist and ADMIN_PASSWORD is missing/too short (<10). "
                           "Run `flask create-admin` or set ADMIN_PASSWORD.")
        if not Application.query.filter_by(is_self=True).first():
            port = os.getenv("PORT", "5000")
            base = (app.config["SELF_BASE_URL"] or os.getenv("RENDER_EXTERNAL_URL")
                    or f"http://127.0.0.1:{port}")
            db.session.add(Application(
                name=app.config["APP_NAME"], slug="devops-control-center", base_url=base,
                health_path="/api/health", environment=app.config["APP_ENV"]
                if app.config["APP_ENV"] in ("development", "staging", "production") else "development",
                description="This dashboard (self-monitoring).", is_self=True))
            db.session.commit()
            click.echo("Registered the dashboard as a monitored application.")

    @app.cli.command("seed-demo")
    def seed_demo():
        """Insert clearly-labelled SIMULATED sample data (is_demo=true)."""
        if Application.query.filter_by(is_demo=True).first():
            click.echo("Demo data already present. Run `flask purge-demo` first.")
            return
        now = utcnow()
        samples = [("Demo Payments API", "healthy", 200, 84.2), ("Demo Web Storefront", "healthy", 200, 142.9),
                   ("Demo Auth Service", "unhealthy", 503, 1210.4)]
        apps = []
        for name, status, code, ms in samples:
            a = Application(name=name, slug=name.lower().replace(" ", "-"), base_url="https://demo.invalid",
                            environment="production", is_demo=True, last_status=status, last_http_status=code,
                            last_response_ms=ms, last_checked_at=now, description="SIMULATED demo application")
            db.session.add(a)
            apps.append(a)
        db.session.flush()
        rng = random.Random(7)
        for i, a in enumerate(apps):
            for n in range(6):
                ok = not (a.last_status == "unhealthy" and n == 0) and rng.random() > 0.15
                db.session.add(Deployment(
                    application_id=a.id, environment="production", version=f"1.{i}.{n}",
                    commit_sha=f"{rng.getrandbits(160):040x}", status="success" if ok else "failed",
                    source="demo", is_demo=True, deployed_at=now - timedelta(days=5 - n, hours=i),
                    created_at=now - timedelta(days=5 - n, hours=i),
                    logs="[DEMO] simulated log output\nstep 1/3 build ... ok\nstep 2/3 push ... ok\nstep 3/3 deploy ... "
                         + ("ok" if ok else "FAILED")))
        for n in range(5):
            ok = n != 1
            db.session.add(PipelineRun(
                repository="demo/sample-repo", run_id=9_000_000 + n, run_number=100 + n, workflow_name="CI/CD (demo)",
                status="completed", conclusion="success" if ok else "failure", branch="main",
                commit_sha=f"{rng.getrandbits(160):040x}", commit_message="[DEMO] simulated commit", actor="demo-user",
                duration_seconds=rng.randint(70, 240), run_started_at=now - timedelta(days=4 - n),
                html_url=None, is_demo=True))
        db.session.commit()
        click.echo("Demo data created (all rows are flagged is_demo and shown with a DEMO badge).")

    @app.cli.command("purge-demo")
    def purge_demo():
        """Delete all simulated demo rows."""
        Deployment.query.filter_by(is_demo=True).delete()
        PipelineRun.query.filter_by(is_demo=True).delete()
        Application.query.filter_by(is_demo=True).delete()
        db.session.commit()
        click.echo("Demo data removed.")
