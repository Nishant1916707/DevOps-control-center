from flask import Blueprint, render_template
from flask_login import login_required

bp = Blueprint("pages", __name__)

NAV = [
    ("overview", "/", "layout-dashboard", "Overview"),
    ("applications", "/applications", "activity", "Applications"),
    ("docker", "/docker", "container", "Docker"),
    ("pipelines", "/pipelines", "git-branch", "CI/CD Pipelines"),
    ("deployments", "/deployments", "rocket", "Deployments"),
    ("server", "/server", "server", "Server"),
    ("database", "/database", "database", "Database"),
    ("activity", "/activity", "scroll-text", "Activity logs"),
    ("settings", "/settings", "settings", "Settings"),
]
TITLES = {key: label for key, _, _, label in NAV}


@bp.app_context_processor
def inject_nav():
    return {"nav_items": NAV}


def _page(name):
    return render_template(f"pages/{name}.html", page=name, title=TITLES[name])


def _register(name, path):
    def view():
        return _page(name)

    view.__name__ = name
    bp.add_url_rule(path, endpoint=name, view_func=login_required(view))


for _key, _path, _icon, _label in NAV:
    _register(_key, _path)
