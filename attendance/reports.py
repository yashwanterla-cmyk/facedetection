import io
import re
from datetime import date, datetime

import pandas as pd
from flask import Blueprint, abort, flash, redirect, render_template, request, send_file, url_for
from reportlab.lib import colors
from reportlab.lib.pagesizes import landscape, letter
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle

from attendance.auth import login_required
from attendance.db import get_db

reports_bp = Blueprint("reports", __name__)
VALID_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _valid_date(value):
    if not isinstance(value, str) or not VALID_DATE.fullmatch(value):
        return False
    try:
        datetime.strptime(value, "%Y-%m-%d")
        return True
    except ValueError:
        return False


def _valid_time(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{2}:\d{2}(?::\d{2})?", value):
        return False
    try:
        datetime.strptime(value, "%H:%M:%S" if value.count(":") == 2 else "%H:%M")
        return True
    except ValueError:
        return False


def _filters():
    start = request.args.get("start", date.today().replace(day=1).isoformat())
    end = request.args.get("end", date.today().isoformat())
    query = request.args.get("q", "").strip()
    if not _valid_date(start) or not _valid_date(end) or start > end:
        abort(400, "Provide valid start and end dates, with start no later than end.")
    return start, end, query


def _rows(start, end, query):
    return get_db().execute(
        """SELECT a.date, a.check_in_time, a.status, a.source,
                  s.student_id, s.name, s.department, s.year, s.section
           FROM attendance a JOIN students s USING(student_id)
           WHERE a.date BETWEEN ? AND ?
             AND (s.student_id LIKE ? OR s.name LIKE ?)
           ORDER BY a.date DESC, s.name COLLATE NOCASE""",
        (start, end, f"%{query}%", f"%{query}%"),
    ).fetchall()


@reports_bp.route("/reports", methods=("GET", "POST"))
@login_required
def index():
    if request.method == "POST":
        student_id = request.form.get("student_id", "").strip()
        record_date = request.form.get("date", "")
        status = request.form.get("status", "")
        check_in = request.form.get("check_in_time", "").strip() or None
        if not _valid_date(record_date) or status not in ("present", "absent"):
            flash("Choose a valid attendance date and status.", "error")
        elif status == "present" and check_in and not _valid_time(check_in):
            flash("Check-in time must use HH:MM or HH:MM:SS format.", "error")
        elif get_db().execute("SELECT 1 FROM students WHERE student_id = ?", (student_id,)).fetchone() is None:
            flash("Choose a registered student.", "error")
        else:
            if status == "present" and check_in and len(check_in) == 5:
                check_in += ":00"
            get_db().execute(
                """INSERT INTO attendance (student_id, date, check_in_time, status, source)
                   VALUES (?, ?, ?, ?, 'manual')
                   ON CONFLICT(student_id, date) DO UPDATE SET
                     check_in_time=excluded.check_in_time,
                     status=excluded.status,
                     source='manual'""",
                (student_id, record_date, check_in if status == "present" else None, status),
            )
            get_db().commit()
            flash("Attendance record saved.", "success")
        return redirect(url_for("reports.index", start=request.args.get("start"), end=request.args.get("end")))

    start, end, query = _filters()
    records = _rows(start, end, query)
    students = get_db().execute("SELECT student_id, name FROM students ORDER BY name").fetchall()
    return render_template("reports.html", records=records, students=students, start=start, end=end, query=query)


@reports_bp.get("/reports/export/<format>")
@login_required
def export(format):
    if format not in ("xlsx", "pdf"):
        abort(404)
    start, end, query = _filters()
    rows = [dict(row) for row in _rows(start, end, query)]
    columns = ["date", "check_in_time", "status", "source", "student_id", "name", "department", "year", "section"]
    if format == "xlsx":
        safe_rows = [
            {
                column: "'" + value if isinstance(value, str) and value.startswith(("=", "+", "-", "@")) else value
                for column, value in row.items()
            }
            for row in rows
        ]
        frame = pd.DataFrame(safe_rows, columns=columns)
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine="openpyxl") as writer:
            frame.to_excel(writer, index=False, sheet_name="Attendance")
        output.seek(0)
        return send_file(output, as_attachment=True, download_name=f"attendance-{start}-to-{end}.xlsx")

    output = io.BytesIO()
    document = SimpleDocTemplate(output, pagesize=landscape(letter), title="Attendance report")
    data = [["Date", "Time", "Status", "Source", "Student ID", "Name", "Department", "Year", "Section"]]
    data.extend([[str(row[column] or "") for column in columns] for row in rows])
    table = Table(data, repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#176b4d")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#d9e3dd")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f2f7f4")]),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    document.build([table])
    output.seek(0)
    return send_file(output, as_attachment=True, download_name=f"attendance-{start}-to-{end}.pdf")
