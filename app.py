from __future__ import annotations

import os
import sqlite3
import uuid
from datetime import date, datetime, timedelta
import calendar as pycal

from flask import Flask, render_template, request, redirect, url_for, flash, session, abort

app = Flask(__name__)
app.secret_key = "timebuddy-secret-key"

DB_NAME = "timebuddy.db"


# ---------------------------
# DB helpers
# ---------------------------
def get_db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    conn = get_db()
    cur = conn.cursor()

    cur.execute("""
    CREATE TABLE IF NOT EXISTS plans (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id TEXT NOT NULL,
        name TEXT NOT NULL,
        plan_type TEXT NOT NULL CHECK(plan_type IN ('daily','weekly','monthly')),
        start_date TEXT NOT NULL, -- YYYY-MM-DD
        free_hours REAL NOT NULL DEFAULT 0
    );
    """)

    cur.execute("""
    CREATE TABLE IF NOT EXISTS tasks (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id TEXT NOT NULL,
        plan_id INTEGER NOT NULL,
        name TEXT NOT NULL,
        hours REAL NOT NULL,
        priority INTEGER NOT NULL DEFAULT 3,
        done INTEGER NOT NULL DEFAULT 0,
        task_date TEXT NOT NULL, -- YYYY-MM-DD (כל משימה היא תאריך ספציפי)
        start_time TEXT,         -- HH:MM (אופציונלי)
        end_time TEXT,           -- HH:MM (אופציונלי)
        created_at TEXT NOT NULL,
        FOREIGN KEY(plan_id) REFERENCES plans(id)
    );
    """)

    conn.commit()
    conn.close()

init_db()


def ensure_user() -> str:
    """
    אנחנו לא עושים הרשמה/התחברות אמיתית עכשיו.
    כל משתמש מקבל user_id ייחודי (UUID) שנשמר ב-session.
    """
    if "user_id" not in session:
        session["user_id"] = str(uuid.uuid4())
    return session["user_id"]


# ---------------------------
# Date/time utilities
# ---------------------------
HEB_WEEKDAY_LETTERS = ["א", "ב", "ג", "ד", "ה", "ו", "ש"]  # 0..6 Sunday..Saturday


def parse_iso_date(s: str) -> date:
    return datetime.strptime(s, "%Y-%m-%d").date()


def format_ddmmyyyy(iso: str) -> str:
    try:
        d = parse_iso_date(iso)
        return d.strftime("%d/%m/%Y")
    except Exception:
        return iso


def month_window(year: int, month: int) -> tuple[date, date]:
    """Inclusive start, inclusive end"""
    start = date(year, month, 1)
    last_day = pycal.monthrange(year, month)[1]
    end = date(year, month, last_day)
    return start, end


def plan_end_date(plan_type: str, start: date) -> date:
    if plan_type == "daily":
        return start
    if plan_type == "weekly":
        return start + timedelta(days=6)
    # monthly: עד סוף החודש של תאריך ההתחלה
    last_day = pycal.monthrange(start.year, start.month)[1]
    return date(start.year, start.month, last_day)


def iter_dates(d1: date, d2: date):
    cur = d1
    while cur <= d2:
        yield cur
        cur += timedelta(days=1)


def weekday_sun0(d: date) -> int:
    """
    Python weekday(): Monday=0..Sunday=6
    אנחנו רוצים Sunday=0..Saturday=6
    """
    return (d.weekday() + 1) % 7


def validate_time_range(start_t: str | None, end_t: str | None) -> tuple[str | None, str | None, str | None]:
    """
    מחזיר (start_t, end_t, error_msg)
    start_t/end_t יכולים להיות "" מהטופס -> נחשב None
    """
    st = (start_t or "").strip()
    et = (end_t or "").strip()
    if st == "":
        st = None
    if et == "":
        et = None
    if st and not et:
        return None, None, "אם בחרת שעת התחלה — חייב גם שעת סיום."
    if et and not st:
        return None, None, "אם בחרת שעת סיום — חייב גם שעת התחלה."
    if st and et:
        try:
            t1 = datetime.strptime(st, "%H:%M").time()
            t2 = datetime.strptime(et, "%H:%M").time()
            if t2 <= t1:
                return None, None, "שעת סיום חייבת להיות אחרי שעת התחלה."
        except Exception:
            return None, None, "פורמט שעות לא תקין. השתמש ב-HH:MM."
    return st, et, None


# ---------------------------
# Queries
# ---------------------------
def get_plan_or_404(plan_id: int, user_id: str) -> sqlite3.Row:
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT * FROM plans WHERE id = ? AND user_id = ?", (plan_id, user_id))
    row = cur.fetchone()
    conn.close()
    if not row:
        abort(404)
    return row


def get_task_or_404(task_id: int, user_id: str) -> sqlite3.Row:
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT * FROM tasks WHERE id = ? AND user_id = ?", (task_id, user_id))
    row = cur.fetchone()
    conn.close()
    if not row:
        abort(404)
    return row


def plan_used_hours(plan_id: int, user_id: str) -> float:
    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
        SELECT COALESCE(SUM(hours), 0) AS s
        FROM tasks
        WHERE plan_id = ? AND user_id = ?
    """, (plan_id, user_id))
    s = float(cur.fetchone()["s"] or 0.0)
    conn.close()
    return s


# ---------------------------
# Routes
# ---------------------------
@app.route("/")
def home():
    ensure_user()
    return redirect(url_for("plans_list"))


@app.route("/plans")
def plans_list():
    user_id = ensure_user()
    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
        SELECT *
        FROM plans
        WHERE user_id = ?
        ORDER BY start_date DESC, id DESC
    """, (user_id,))
    plans = cur.fetchall()
    conn.close()

    return render_template(
        "plans_list.html",
        plans=plans,
        format_ddmmyyyy=format_ddmmyyyy
    )


@app.route("/plans/new", methods=["GET", "POST"])
def new_plan():
    user_id = ensure_user()
    today_iso = date.today().strftime("%Y-%m-%d")

    if request.method == "POST":
        name = (request.form.get("name") or "").strip()
        plan_type = (request.form.get("plan_type") or "").strip()
        start_date_str = (request.form.get("start_date") or "").strip()
        free_hours_str = (request.form.get("free_hours") or "").strip()

        if not name:
            flash("חסר שם לתוכנית.", "error")
            return render_template("new_plan.html", today_iso=today_iso)

        if plan_type not in ("daily", "weekly", "monthly"):
            flash("סוג תוכנית לא תקין.", "error")
            return render_template("new_plan.html", today_iso=today_iso)

        try:
            sd = parse_iso_date(start_date_str)
        except Exception:
            flash("תאריך התחלה לא תקין.", "error")
            return render_template("new_plan.html", today_iso=today_iso)

        # לא מאפשרים תאריכים בעבר
        if sd < date.today():
            flash("אפשר לבחור רק תאריכים מהיום והלאה.", "error")
            return render_template("new_plan.html", today_iso=today_iso)

        try:
            free_hours = float(free_hours_str)
            if free_hours < 0:
                raise ValueError()
        except Exception:
            flash("שעות פנויות חייב להיות מספר 0 ומעלה.", "error")
            return render_template("new_plan.html", today_iso=today_iso)

        conn = get_db()
        cur = conn.cursor()
        cur.execute("""
            INSERT INTO plans(user_id, name, plan_type, start_date, free_hours)
            VALUES(?,?,?,?,?)
        """, (user_id, name, plan_type, start_date_str, free_hours))
        conn.commit()
        plan_id = cur.lastrowid
        conn.close()

        flash("התוכנית נוצרה בהצלחה.", "ok")
        return redirect(url_for("plan_detail", plan_id=plan_id))

    return render_template("new_plan.html", today_iso=today_iso)


@app.route("/plans/<int:plan_id>")
def plan_detail(plan_id: int):
    user_id = ensure_user()
    plan = get_plan_or_404(plan_id, user_id)

    sd = parse_iso_date(plan["start_date"])
    ed = plan_end_date(plan["plan_type"], sd)

    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
        SELECT *
        FROM tasks
        WHERE user_id = ? AND plan_id = ?
        ORDER BY task_date ASC, start_time IS NULL, start_time ASC, priority DESC, id DESC
    """, (user_id, plan_id))
    tasks = cur.fetchall()
    conn.close()

    open_tasks = [t for t in tasks if int(t["done"]) == 0]
    done_tasks = [t for t in tasks if int(t["done"]) == 1]

    used = plan_used_hours(plan_id, user_id)
    free = float(plan["free_hours"])

    return render_template(
        "plan_detail.html",
        plan=plan,
        sd=sd,
        ed=ed,
        open_tasks=open_tasks,
        done_tasks=done_tasks,
        used_hours=used,
        free_hours=free,
        format_ddmmyyyy=format_ddmmyyyy,
        weekday_letters=HEB_WEEKDAY_LETTERS
    )


@app.route("/plans/<int:plan_id>/delete", methods=["POST"])
def delete_plan(plan_id: int):
    user_id = ensure_user()
    _ = get_plan_or_404(plan_id, user_id)

    conn = get_db()
    cur = conn.cursor()
    cur.execute("DELETE FROM tasks WHERE plan_id = ? AND user_id = ?", (plan_id, user_id))
    cur.execute("DELETE FROM plans WHERE id = ? AND user_id = ?", (plan_id, user_id))
    conn.commit()
    conn.close()

    flash("התוכנית נמחקה.", "ok")
    return redirect(url_for("plans_list"))


@app.route("/plans/<int:plan_id>/tasks/add", methods=["POST"])
def add_task(plan_id: int):
    user_id = ensure_user()
    plan = get_plan_or_404(plan_id, user_id)

    name = (request.form.get("name") or "").strip()
    hours_str = (request.form.get("hours") or "").strip()
    priority_str = (request.form.get("priority") or "").strip()

    # שעות ביום + ימים לביצוע (לשבועי/חודשי)
    times_count_str = (request.form.get("times_count") or "").strip()
    selected_days = request.form.getlist("days")  # "0".."6"
    start_time_raw = request.form.get("start_time")
    end_time_raw = request.form.get("end_time")
    force_add = (request.form.get("force_add") == "1")

    if not name:
        flash("חסר שם משימה.", "error")
        return redirect(url_for("plan_detail", plan_id=plan_id))

    try:
        hours = float(hours_str)
        if hours <= 0:
            raise ValueError()
    except Exception:
        flash("כמה זמן (בשעות) חייב להיות מספר גדול מ-0. אם אתה לא יודע — מלא בערך. בעתיד תוכל לשנות.", "error")
        return redirect(url_for("plan_detail", plan_id=plan_id))

    try:
        priority = int(priority_str)
        if priority < 1 or priority > 5:
            raise ValueError()
    except Exception:
        priority = 3

    st, et, time_err = validate_time_range(start_time_raw, end_time_raw)
    if time_err:
        flash(time_err, "error")
        return redirect(url_for("plan_detail", plan_id=plan_id))

    sd = parse_iso_date(plan["start_date"])
    ed = plan_end_date(plan["plan_type"], sd)

    # חישוב כמה משימות "אירועים" ליצור (כל אירוע = שורה בטבלת tasks עם task_date)
    plan_type = plan["plan_type"]

    if plan_type == "daily":
        occurrences_dates = [sd]  # משימה אחת ביום הזה בלבד

    else:
        # weekly/monthly:
        try:
            times_count = int(times_count_str)
            if times_count <= 0:
                raise ValueError()
        except Exception:
            flash("בחר כמה פעמים בתקופה (שבוע/חודש).", "error")
            return redirect(url_for("plan_detail", plan_id=plan_id))

        if not selected_days:
            flash("בחר לפחות יום אחד לביצוע.", "error")
            return redirect(url_for("plan_detail", plan_id=plan_id))

        days = []
        for x in selected_days:
            try:
                v = int(x)
                if v < 0 or v > 6:
                    continue
                days.append(v)
            except Exception:
                continue
        days = sorted(set(days))

        if len(days) < min(times_count, 7):
            flash("בחר מספיק ימים כדי לכסות את מספר הפעמים שבחרת.", "error")
            return redirect(url_for("plan_detail", plan_id=plan_id))

        # נבנה רשימת תאריכים אפשריים בחלון התוכנית, לפי הימים שנבחרו
        candidates = []
        for d in iter_dates(sd, ed):
            if weekday_sun0(d) in days:
                candidates.append(d)

        if not candidates:
            flash("לא נמצאו תאריכים מתאימים בחלון התוכנית.", "error")
            return redirect(url_for("plan_detail", plan_id=plan_id))

        # אם weekly: נבחר את התאריכים הראשונים מתוך השבוע לפי הימים שנבחרו
        # אם monthly: נבחר את התאריכים הראשונים בחודש לפי הימים שנבחרו
        occurrences_dates = candidates[:times_count]

        if len(occurrences_dates) < times_count:
            flash("אין מספיק ימים מתאימים בתקופה כדי לשבץ את כל הפעמים.", "error")
            return redirect(url_for("plan_detail", plan_id=plan_id))

    # בדיקת שעות פנויות (לפי סה״כ שעות שהמשתמש הקצה בתוכנית)
    new_total = hours * len(occurrences_dates)
    used = plan_used_hours(plan_id, user_id)
    free = float(plan["free_hours"])
    if (used + new_total) > free and not force_add:
        flash(
            "השעות שהקצבת לתוכנית הזו מלאות. אם אתה בטוח שברצונך להוסיף עוד משימה — סמן 'הוסף בכל זאת'.",
            "warn"
        )
        return redirect(url_for("plan_detail", plan_id=plan_id))

    now_iso = datetime.now().isoformat(timespec="seconds")

    conn = get_db()
    cur = conn.cursor()
    for d in occurrences_dates:
        cur.execute("""
            INSERT INTO tasks(user_id, plan_id, name, hours, priority, done, task_date, start_time, end_time, created_at)
            VALUES(?,?,?,?,?,?,?,?,?,?)
        """, (
            user_id,
            plan_id,
            name,
            hours,
            priority,
            0,
            d.strftime("%Y-%m-%d"),
            st,
            et,
            now_iso
        ))
    conn.commit()
    conn.close()

    flash("המשימה נוספה בהצלחה.", "ok")
    return redirect(url_for("plan_detail", plan_id=plan_id))


@app.route("/tasks/<int:task_id>/toggle", methods=["POST"])
def toggle_task(task_id: int):
    user_id = ensure_user()
    task = get_task_or_404(task_id, user_id)
    new_done = 0 if int(task["done"]) == 1 else 1

    conn = get_db()
    cur = conn.cursor()
    cur.execute("UPDATE tasks SET done = ? WHERE id = ? AND user_id = ?", (new_done, task_id, user_id))
    conn.commit()
    conn.close()

    return redirect(url_for("plan_detail", plan_id=int(task["plan_id"])))


@app.route("/tasks/<int:task_id>/delete", methods=["POST"])
def delete_task(task_id: int):
    user_id = ensure_user()
    task = get_task_or_404(task_id, user_id)
    plan_id = int(task["plan_id"])

    conn = get_db()
    cur = conn.cursor()
    cur.execute("DELETE FROM tasks WHERE id = ? AND user_id = ?", (task_id, user_id))
    conn.commit()
    conn.close()

    flash("המשימה נמחקה.", "ok")
    return redirect(url_for("plan_detail", plan_id=plan_id))


@app.route("/tasks/<int:task_id>/edit", methods=["GET", "POST"])
def edit_task(task_id: int):
    user_id = ensure_user()
    task = get_task_or_404(task_id, user_id)
    plan = get_plan_or_404(int(task["plan_id"]), user_id)

    sd = parse_iso_date(plan["start_date"])
    ed = plan_end_date(plan["plan_type"], sd)

    if request.method == "POST":
        name = (request.form.get("name") or "").strip()
        hours_str = (request.form.get("hours") or "").strip()
        priority_str = (request.form.get("priority") or "").strip()
        task_date_str = (request.form.get("task_date") or "").strip()
        start_time_raw = request.form.get("start_time")
        end_time_raw = request.form.get("end_time")

        if not name:
            flash("חסר שם משימה.", "error")
            return redirect(url_for("edit_task", task_id=task_id))

        try:
            hours = float(hours_str)
            if hours <= 0:
                raise ValueError()
        except Exception:
            flash("כמה זמן (בשעות) חייב להיות מספר גדול מ-0. אם אתה לא יודע — מלא בערך. בעתיד תוכל לשנות.", "error")
            return redirect(url_for("edit_task", task_id=task_id))

        try:
            priority = int(priority_str)
            if priority < 1 or priority > 5:
                raise ValueError()
        except Exception:
            priority = 3

        st, et, time_err = validate_time_range(start_time_raw, end_time_raw)
        if time_err:
            flash(time_err, "error")
            return redirect(url_for("edit_task", task_id=task_id))

        # תאריך חייב להיות בתוך חלון התוכנית
        try:
            td = parse_iso_date(task_date_str)
        except Exception:
            flash("תאריך לא תקין.", "error")
            return redirect(url_for("edit_task", task_id=task_id))

        if td < sd or td > ed:
            flash("התאריך שבחרת חייב להיות בתוך טווח התוכנית.", "error")
            return redirect(url_for("edit_task", task_id=task_id))

        conn = get_db()
        cur = conn.cursor()
        cur.execute("""
            UPDATE tasks
            SET name=?, hours=?, priority=?, task_date=?, start_time=?, end_time=?
            WHERE id=? AND user_id=?
        """, (name, hours, priority, task_date_str, st, et, task_id, user_id))
        conn.commit()
        conn.close()

        flash("המשימה עודכנה.", "ok")
        return redirect(url_for("plan_detail", plan_id=int(task["plan_id"])))

    return render_template(
        "task_edit.html",
        task=task,
        plan=plan,
        sd=sd,
        ed=ed,
        format_ddmmyyyy=format_ddmmyyyy
    )


@app.route("/calendar")
def calendar_view():
    user_id = ensure_user()

    # month=YYYY-MM
    month_str = (request.args.get("month") or "").strip()
    today = date.today()
    if month_str:
        try:
            y, m = month_str.split("-")
            year = int(y)
            month = int(m)
            if month < 1 or month > 12:
                raise ValueError()
        except Exception:
            year = today.year
            month = today.month
    else:
        year = today.year
        month = today.month

    start, end = month_window(year, month)

    # להביא כל משימה שנופלת בחודש הזה
    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
        SELECT t.*, p.name AS plan_name, p.plan_type AS plan_type
        FROM tasks t
        JOIN plans p ON p.id = t.plan_id
        WHERE t.user_id = ?
          AND t.task_date BETWEEN ? AND ?
        ORDER BY t.task_date ASC, t.start_time IS NULL, t.start_time ASC, t.priority DESC, t.id DESC
    """, (user_id, start.strftime("%Y-%m-%d"), end.strftime("%Y-%m-%d")))
    tasks = cur.fetchall()
    conn.close()

    tasks_by_date: dict[str, list[sqlite3.Row]] = {}
    for t in tasks:
        tasks_by_date.setdefault(t["task_date"], []).append(t)

    # גריד חודש: שבוע מתחיל ביום א'
    first_weekday = weekday_sun0(start)  # 0..6
    days_in_month = pycal.monthrange(year, month)[1]

    cells = []
    # תאים ריקים לפני היום הראשון
    for _ in range(first_weekday):
        cells.append({"date": None})

    for day_num in range(1, days_in_month + 1):
        d = date(year, month, day_num)
        iso = d.strftime("%Y-%m-%d")
        cells.append({
            "date": d,
            "iso": iso,
            "greg": d.strftime("%d/%m/%Y"),
            "tasks": tasks_by_date.get(iso, [])
        })

    # להשלים לשבוע מלא
    while len(cells) % 7 != 0:
        cells.append({"date": None})

    # ניווט חודשים
    prev_month_date = (start.replace(day=1) - timedelta(days=1)).replace(day=1)
    next_month_date = (end.replace(day=1) + timedelta(days=32)).replace(day=1)

    return render_template(
        "calendar.html",
        year=year,
        month=month,
        month_label=f"{month:02d}/{year}",
        cells=cells,
        weekday_letters=HEB_WEEKDAY_LETTERS,
        prev_month=prev_month_date.strftime("%Y-%m"),
        next_month=next_month_date.strftime("%Y-%m"),
    )


@app.context_processor
def inject_globals():
    return dict(
        format_ddmmyyyy=format_ddmmyyyy
    )


if __name__ == "__main__":
    init_db()
    app.run(host="0.0.0.0", port=5000, debug=True)

