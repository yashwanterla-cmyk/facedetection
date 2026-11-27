from datetime import date, timedelta

from flask import Blueprint, render_template

from attendance.auth import login_required
from attendance.db import get_db

main_bp = Blueprint("main", __name__)


@main_bp.route("/")
def home():
    from flask import redirect, session, url_for

    if "admin_id" not in session:
        return redirect(url_for("auth.login"))
    return redirect(url_for("main.dashboard"))


@main_bp.get("/dashboard")
@login_required
def dashboard():
    connection = get_db()
    today = date.today().isoformat()
    today_stats = connection.execute(
        """SELECT
            COUNT(*) AS marked,
            SUM(CASE WHEN status = 'present' THEN 1 ELSE 0 END) AS present
           FROM attendance WHERE date = ?""",
        (today,),
    ).fetchone()
    total = connection.execute("SELECT COUNT(*) AS total FROM students").fetchone()["total"]
    present = today_stats["present"] or 0
    weekly = connection.execute(
        """SELECT date, SUM(status = 'present') AS present
           FROM attendance WHERE date >= ? GROUP BY date ORDER BY date""",
        ((date.today() - timedelta(days=6)).isoformat(),),
    ).fetchall()
    monthly = connection.execute(
        """SELECT date, SUM(status = 'present') AS present
           FROM attendance WHERE date >= ? GROUP BY date ORDER BY date""",
        (date.today().replace(day=1).isoformat(),),
    ).fetchall()
    month_total = connection.execute(
        "SELECT COUNT(*) FROM attendance WHERE date >= ? AND status = 'present'",
        (date.today().replace(day=1).isoformat(),),
    ).fetchone()[0]
    recent = connection.execute(
        """SELECT a.*, s.name, s.department
           FROM attendance a JOIN students s USING (student_id)
           ORDER BY a.date DESC, a.check_in_time DESC LIMIT 8"""
    ).fetchall()
    return render_template(
        "dashboard.html",
        total=total,
        present=present,
        absent=max(total - present, 0),
        weekly=weekly,
        monthly=monthly,
        month_total=month_total,
        recent=recent,
        today=today,
    )
