from __future__ import annotations

from flask import Blueprint, render_template
from flask.typing import ResponseReturnValue

from stow import __version__

bp = Blueprint("pages", __name__)


@bp.get("/")
def index() -> ResponseReturnValue:
    return render_template("index.html", version=__version__)
