"""Landing page plus both demos, merged into a single Flask app via Blueprints.

financial_services/app.py and manufacturing/server.py were each written to run
standalone (`python app.py`, `python server.py` from inside their own
directory), so each uses bare top-level imports for its own helper package
(financial_services/app.py imports "resolver"; manufacturing/server.py imports
"app"). Importing them here as financial_services.app / manufacturing.server
keeps those bare imports working -- and keeps the two directories' bare module
names from colliding (manufacturing/app/ is a package named "app";
financial_services/app.py would itself become a module literally named "app"
if it were ever imported bare) -- by pushing each demo's own directory onto
sys.path only for the moment its module is imported, then popping it again.
"""
import sys
from contextlib import contextmanager
from pathlib import Path

from flask import Flask, render_template

ROOT = Path(__file__).resolve().parent


@contextmanager
def _on_path(directory):
    path = str(directory)
    sys.path.insert(0, path)
    try:
        yield
    finally:
        sys.path.remove(path)


with _on_path(ROOT / "financial_services"):
    from financial_services.app import bp as financial_bp

with _on_path(ROOT / "manufacturing"):
    from manufacturing.server import bp as manufacturing_bp

app = Flask(__name__)
app.register_blueprint(financial_bp, url_prefix="/financial")
app.register_blueprint(manufacturing_bp, url_prefix="/manufacturing")


@app.route("/")
def landing():
    return render_template("index.html")


if __name__ == "__main__":
    app.run(debug=True)
