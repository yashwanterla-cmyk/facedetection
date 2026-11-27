import logging
import re
import sqlite3
from datetime import datetime

from flask import Blueprint, current_app, flash, redirect, render_template, request, url_for

from attendance.auth import login_required
from attendance.db import get_db
from attendance.recognition import decode_image, encrypt_embedding, extract_faces, face_embedding

students_bp = Blueprint("students", __name__)
logger = logging.getLogger(__name__)
STUDENT_ID = re.compile(r"^[A-Za-z0-9._/-]{1,40}$")


@students_bp.get("/students")
@login_required
def index():
    query = request.args.get("q", "").strip()
    rows = get_db().execute(
        """SELECT s.student_id, s.name, s.department, s.year, s.section, s.created_at,
                  (SELECT COUNT(*) FROM attendance a
                   WHERE a.student_id=s.student_id AND a.status='present') AS present_days
           FROM students s
           WHERE s.student_id LIKE ? OR s.name LIKE ? OR s.department LIKE ?
           ORDER BY s.name COLLATE NOCASE""",
        (f"%{query}%", f"%{query}%", f"%{query}%"),
    ).fetchall()
    return render_template("students.html", students=rows, query=query)


@students_bp.route("/students/register", methods=("GET", "POST"))
@login_required
def register():
    if request.method == "POST":
        student_id = request.form.get("student_id", "").strip()
        name = request.form.get("name", "").strip()
        department = request.form.get("department", "").strip()
        year = request.form.get("year", "").strip()
        section = request.form.get("section", "").strip()
        consent = request.form.get("consent") == "yes"
        image_data = request.form.get("photo_data")
        if not STUDENT_ID.fullmatch(student_id):
            flash("Student ID may contain letters, numbers, dot, underscore, slash, or hyphen (up to 40 characters).", "error")
        elif not all((name, department, year, section)) or any(len(value) > 100 for value in (name, department, year, section)):
            flash("Complete every student field using no more than 100 characters.", "error")
        elif not consent:
            flash("Informed consent is required before collecting biometric information.", "error")
        elif not image_data:
            flash("Capture a clear student photo before submitting.", "error")
        else:
            try:
                image = decode_image(image_data)
                faces = extract_faces(image, anti_spoofing=False)
                if len(faces) != 1:
                    raise ValueError("Capture an image containing exactly one face.")
                embedding = face_embedding(faces[0]["face"])
                encrypted = encrypt_embedding(embedding)
                get_db().execute(
                    """INSERT INTO students
                       (student_id, name, department, year, section, face_embedding, consent_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    (student_id, name, department, year, section, encrypted, datetime.now().isoformat(timespec="seconds")),
                )
                get_db().commit()
                flash(f"Registered {name} successfully. The source photograph was not retained.", "success")
                return redirect(url_for("students.index"))
            except sqlite3.IntegrityError:
                get_db().rollback()
                flash("That student ID is already registered.", "error")
            except ValueError as exc:
                flash(str(exc), "error")
            except Exception:
                get_db().rollback()
                logger.exception("Student registration failed")
                flash("Registration failed during face processing. Check the recognition model and try again.", "error")
    return render_template("register.html")


@students_bp.post("/students/<student_id>/delete")
@login_required
def delete(student_id):
    get_db().execute("DELETE FROM students WHERE student_id = ?", (student_id,))
    get_db().commit()
    flash("Student and their attendance records were deleted.", "success")
    return redirect(url_for("students.index"))


@students_bp.get("/students/<student_id>/history")
@login_required
def history(student_id):
    student = get_db().execute("SELECT * FROM students WHERE student_id = ?", (student_id,)).fetchone()
    if student is None:
        return "Student not found", 404
    records = get_db().execute(
        "SELECT * FROM attendance WHERE student_id = ? ORDER BY date DESC",
        (student_id,),
    ).fetchall()
    return render_template("student_history.html", student=student, records=records)
