import re
import sqlite3
from functools import wraps
from urllib.parse import urlsplit

import click
from flask import Blueprint, flash, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from attendance.db import get_db

auth_bp = Blueprint("auth", __name__)
USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9._-]{3,32}$")


def login_required(view):
    @wraps(view)
    def wrapped_view(**kwargs):
        if "admin_id" not in session:
            return redirect(url_for("auth.login", next=request.path))
        return view(**kwargs)

    return wrapped_view


@auth_bp.route("/login", methods=("GET", "POST"))
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        admin = get_db().execute(
            "SELECT admin_id, username, password_hash FROM admins WHERE username = ?",
            (username,),
        ).fetchone()
        if admin is None or not check_password_hash(admin["password_hash"], password):
            flash("Invalid username or password.", "error")
        else:
            session.clear()
            session["admin_id"] = admin["admin_id"]
            session["admin_username"] = admin["username"]
            destination = request.args.get("next", "")
            parsed_destination = urlsplit(destination)
            if (
                not parsed_destination.path.startswith("/")
                or parsed_destination.path.startswith("//")
                or parsed_destination.netloc
                or parsed_destination.scheme
                or "\\" in parsed_destination.path
            ):
                destination = url_for("main.dashboard")
            return redirect(destination)
    return render_template("login.html")


@auth_bp.route("/signup", methods=("GET", "POST"))
def signup():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")
        if not USERNAME_PATTERN.fullmatch(username):
            flash("Username must be 3–32 characters: letters, numbers, dots, underscores, or hyphens.", "error")
        elif len(password) < 12:
            flash("Password must contain at least 12 characters.", "error")
        elif password != confirm_password:
            flash("The passwords do not match.", "error")
        else:
            try:
                get_db().execute(
                    "INSERT INTO admins (username, password_hash) VALUES (?, ?)",
                    (username, generate_password_hash(password)),
                )
                get_db().commit()
            except sqlite3.IntegrityError:
                get_db().rollback()
                flash("That username is already in use.", "error")
            else:
                flash("Your administrator account is ready. Sign in to continue.", "success")
                return redirect(url_for("auth.login"))
    return render_template("signup.html")


@auth_bp.post("/logout")
@login_required
def logout():
    session.clear()
    return redirect(url_for("auth.login"))


@click.command("create-admin")
@click.option("--username", prompt=True)
@click.password_option()
def create_admin_command(username, password):
    username = username.strip()
    if not username or len(username) > 80:
        raise click.ClickException("Username must contain 1–80 characters.")
    if len(password) < 12:
        raise click.ClickException("Password must contain at least 12 characters.")
    try:
        get_db().execute(
            "INSERT INTO admins (username, password_hash) VALUES (?, ?)",
            (username, generate_password_hash(password)),
        )
        get_db().commit()
    except sqlite3.IntegrityError as exc:
        raise click.ClickException("That admin username already exists.") from exc
    click.echo(f"Created administrator {username}.")


def init_app(app):
    app.cli.add_command(create_admin_command)
