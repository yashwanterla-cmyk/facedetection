import os
from pathlib import Path

from dotenv import load_dotenv
from flask import Flask, flash, jsonify, redirect, render_template, request, session, url_for
from flask_wtf.csrf import CSRFProtect

from attendance import db
from attendance.auth import auth_bp, init_app as init_auth
from attendance.main import main_bp
from attendance.recognition import recognition_bp
from attendance.reports import reports_bp
from attendance.students import students_bp

csrf = CSRFProtect()


def create_app(test_config=None):
    load_dotenv()
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_mapping(
        SECRET_KEY=os.getenv("SECRET_KEY"),
        BIOMETRIC_KEY=os.getenv("BIOMETRIC_KEY"),
        DATABASE=os.getenv("DATABASE_PATH", str(Path(app.instance_path) / "attendance.sqlite3")),
        FACE_MATCH_THRESHOLD=float(os.getenv("FACE_MATCH_THRESHOLD", "0.30")),
        COOKIE_SECURE=os.getenv("COOKIE_SECURE", "false").lower() == "true",
        MAX_CONTENT_LENGTH=8 * 1024 * 1024,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.getenv("COOKIE_SECURE", "false").lower() == "true",
        WTF_CSRF_TIME_LIMIT=3600,
    )
    if test_config:
        app.config.update(test_config)
    if not app.config.get("SECRET_KEY") or not app.config.get("BIOMETRIC_KEY"):
        raise RuntimeError("Missing application secrets. Run `python setup.py` first.")
    if not 0 < app.config["FACE_MATCH_THRESHOLD"] < 2:
        raise RuntimeError("FACE_MATCH_THRESHOLD must be greater than 0 and less than 2.")
    if not app.testing:
        app.config["SESSION_COOKIE_SECURE"] = app.config["COOKIE_SECURE"]

    Path(app.instance_path).mkdir(parents=True, exist_ok=True)
    db.init_app(app)
    with app.app_context():
        db.init_db()

    init_auth(app)
    csrf.init_app(app)
    app.register_blueprint(auth_bp)
    app.register_blueprint(main_bp)
    app.register_blueprint(students_bp)
    app.register_blueprint(recognition_bp)
    app.register_blueprint(reports_bp)

    @app.errorhandler(413)
    def request_too_large(_error):
        if request.is_json:
            return jsonify(error="The image is too large. Choose an image smaller than 8 MB."), 413
        flash("The image is too large. Choose an image smaller than 8 MB.", "error")
        return redirect(url_for("students.register"))

    @app.context_processor
    def inject_admin():
        return {"admin_username": session.get("admin_username")}

    return app


if __name__ == "__main__":
    create_app().run(debug=False)
