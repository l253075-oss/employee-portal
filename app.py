"""GIVE Employee Management System - browser-based multi-user edition.

Run locally:
    set ADMIN_PASSWORD=use-a-long-random-password   # Windows CMD
    python -m flask --app app run --debug

For production use a real PostgreSQL DATABASE_URL and a production WSGI server.
"""
from __future__ import annotations

import calendar
import csv
import io
import os
import secrets
import sqlite3
import tempfile
from collections import Counter
from datetime import date, datetime
from functools import wraps
from pathlib import Path

from flask import (Flask, Response, abort, flash, redirect, render_template,
                   request, session, url_for)
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import UniqueConstraint, func
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename


BASE_DIR = Path(__file__).resolve().parent
app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY") or "local-development-only-change-me"
raw_database_url = os.environ.get("DATABASE_URL", "sqlite:///give_employee_web.db")
# Some hosts use postgres://, while SQLAlchemy expects postgresql://.
if raw_database_url.startswith("postgres://"):
    raw_database_url = raw_database_url.replace("postgres://", "postgresql://", 1)
app.config["SQLALCHEMY_DATABASE_URI"] = raw_database_url
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["MAX_CONTENT_LENGTH"] = 8 * 1024 * 1024  # SQLite import upload limit: 8 MB.

db = SQLAlchemy(app)

EMPLOYEE_FIELDS = [
    ("card_id", "Card ID", True),
    ("appointment_ref", "Appointment Ref", False),
    ("name", "Full Name", True),
    ("father_name", "Father's Name", False),
    ("cnic", "CNIC", False),
    ("dob", "Date of Birth", False),
    ("designation", "Designation", False),
    ("hiring_date", "Hiring Date", False),
    ("residential_address", "Residential Address", False),
    ("permanent_address", "Permanent Address", False),
    ("blood_group", "Blood Group", False),
    ("contact_no", "Employee Contact No", False),
    ("emergency_contact_no", "Emergency Contact No", False),
    ("card_issue_date", "Card Issue Date", False),
    ("card_expiry_date", "Card Expiry Date", False),
    ("card_status", "Card Status", False),
    ("employment_status", "Employment Status", False),
    ("salary_on_joining", "Salary on Joining", False),
    ("current_salary", "Current Salary", False),
    ("remarks", "Internal HR Remarks", False),
]


class AdminUser(db.Model):
    __tablename__ = "admin_users"
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)


class Employee(db.Model):
    __tablename__ = "employees"
    card_id = db.Column(db.String(40), primary_key=True)
    appointment_ref = db.Column(db.String(80))
    name = db.Column(db.String(180), nullable=False, index=True)
    father_name = db.Column(db.String(180))
    cnic = db.Column(db.String(40), index=True)
    dob = db.Column(db.String(40))
    designation = db.Column(db.String(180), index=True)
    hiring_date = db.Column(db.String(40))
    residential_address = db.Column(db.Text)
    permanent_address = db.Column(db.Text)
    blood_group = db.Column(db.String(20))
    contact_no = db.Column(db.String(50))
    emergency_contact_no = db.Column(db.String(80))
    card_issue_date = db.Column(db.String(40))
    card_expiry_date = db.Column(db.String(40))
    card_status = db.Column(db.String(50))
    employment_status = db.Column(db.String(30), nullable=False, default="Active")
    salary_on_joining = db.Column(db.Float)
    current_salary = db.Column(db.Float)
    remarks = db.Column(db.Text)
    # Employee portal password only. It is deliberately a one-way hash, never plain text.
    password_hash = db.Column(db.String(255))
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    attendance = db.relationship("Attendance", backref="employee", cascade="all, delete-orphan", lazy=True)
    payroll_rows = db.relationship("Payroll", backref="employee", cascade="all, delete-orphan", lazy=True)

    def set_password(self, password: str) -> None:
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        return bool(self.password_hash) and check_password_hash(self.password_hash, password)


class Attendance(db.Model):
    __tablename__ = "attendance"
    id = db.Column(db.Integer, primary_key=True)
    card_id = db.Column(db.String(40), db.ForeignKey("employees.card_id"), nullable=False, index=True)
    att_date = db.Column(db.Date, nullable=False, index=True)
    status = db.Column(db.String(12), nullable=False)  # Present / Absent / Leave
    notes = db.Column(db.Text)
    leave_reason = db.Column(db.Text)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    __table_args__ = (UniqueConstraint("card_id", "att_date", name="uq_attendance_employee_date"),)


class Payroll(db.Model):
    __tablename__ = "payroll"
    id = db.Column(db.Integer, primary_key=True)
    card_id = db.Column(db.String(40), db.ForeignKey("employees.card_id"), nullable=False, index=True)
    month_year = db.Column(db.String(20), nullable=False, index=True)  # e.g. Jul-2026
    name = db.Column(db.String(180))
    designation = db.Column(db.String(180))
    date_of_joining = db.Column(db.String(40))
    job_duration_years = db.Column(db.Float)
    basic_salary = db.Column(db.Float)
    other_social_charges = db.Column(db.Float, default=0)
    increment_percent = db.Column(db.Float, default=0)
    increment_amount = db.Column(db.Float, default=0)
    total_salary = db.Column(db.Float, default=0)
    allowances = db.Column(db.Float, default=0)
    attendance_days = db.Column(db.Integer, default=0)
    gross_salary = db.Column(db.Float, default=0)
    deductions = db.Column(db.Float, default=0)
    advance_deduction = db.Column(db.Float, default=0)
    loan_deduction = db.Column(db.Float, default=0)
    attendance_deduction = db.Column(db.Float, default=0)
    cheque_amount = db.Column(db.Float, default=0)
    cash_salary = db.Column(db.Float, default=0)
    net_salary = db.Column(db.Float, default=0)
    pol_ltr = db.Column(db.Float, default=0)
    pol_rate = db.Column(db.Float, default=0)
    pol_amount = db.Column(db.Float, default=0)
    cash_salary_plus_pol = db.Column(db.Float, default=0)
    balance_payment = db.Column(db.Float, default=0)
    payment_date = db.Column(db.Date)
    payment_status = db.Column(db.String(20), default="Pending")
    remarks = db.Column(db.Text)
    present_days = db.Column(db.Integer, default=0)
    absent_days = db.Column(db.Integer, default=0)
    leave_days = db.Column(db.Integer, default=0)
    __table_args__ = (UniqueConstraint("card_id", "month_year", name="uq_payroll_employee_month"),)


# ------------------------------- security ---------------------------------
def csrf_token() -> str:
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_urlsafe(32)
    return session["csrf_token"]


@app.before_request
def ensure_csrf_token():
    # Ensure every rendered page and POST route shares a session-bound token.
    csrf_token()


@app.context_processor
def inject_globals():
    return {"csrf_token": csrf_token, "current_user_type": session.get("user_type"),
            "today_iso": date.today().isoformat()}


@app.template_filter("money")
def money_filter(value):
    return "-" if value in (None, "") else f"PKR {float(value):,.2f}"


@app.template_filter("date_display")
def date_display(value):
    return value.strftime("%d %b %Y") if value else "-"


def validate_csrf() -> None:
    submitted = request.form.get("csrf_token", "")
    if not submitted or not secrets.compare_digest(submitted, session.get("csrf_token", "")):
        abort(400, "Invalid or missing form token. Please refresh the page and try again.")


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("user_type"):
            flash("Please sign in first.", "warning")
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapped


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if session.get("user_type") != "admin":
            abort(403)
        return view(*args, **kwargs)
    return wrapped


def employee_session_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if session.get("user_type") != "employee" or not session.get("employee_card_id"):
            abort(403)
        return view(*args, **kwargs)
    return wrapped


# ---------------------------- helpers / domain -----------------------------
def as_float(value, default=0.0):
    if value is None or str(value).strip() == "":
        return default
    try:
        return float(str(value).replace(",", "").strip())
    except ValueError:
        raise ValueError("Enter a valid numeric amount.")


def flexible_date(value: str):
    if not value:
        return None
    for fmt in ("%Y-%m-%d", "%d-%b-%Y", "%d-%b-%y", "%d %b %Y", "%d/%m/%Y", "%d-%B-%Y"):
        try:
            return datetime.strptime(value.strip(), fmt).date()
        except ValueError:
            pass
    return None


def job_duration_years(hiring_date: str | None) -> float | None:
    hired = flexible_date(hiring_date or "")
    return round((date.today() - hired).days / 365.25, 1) if hired and hired <= date.today() else None


def parse_month_year(month_year: str):
    try:
        mon, year = month_year.strip().split("-")
        month_num = datetime.strptime(mon.title(), "%b").month
        return int(year), month_num
    except (ValueError, AttributeError):
        raise ValueError("Month must be in the format Jul-2026.")


def month_bounds(month_year: str):
    year, month = parse_month_year(month_year)
    first = date(year, month, 1)
    last = date(year, month, calendar.monthrange(year, month)[1])
    return first, last


def attendance_counts(card_id: str, month_year: str):
    start, end = month_bounds(month_year)
    rows = (db.session.query(Attendance.status, func.count(Attendance.id))
            .filter(Attendance.card_id == card_id, Attendance.att_date >= start, Attendance.att_date <= end)
            .group_by(Attendance.status).all())
    counts = Counter({"Present": 0, "Absent": 0, "Leave": 0})
    counts.update({status: total for status, total in rows})
    return counts, calendar.monthrange(start.year, start.month)[1]


def calculate_payroll_values(employee: Employee, month_year: str, form):
    counts, working_days = attendance_counts(employee.card_id, month_year)
    if sum(counts.values()) == 0:
        raise ValueError(f"No attendance is logged for {employee.name} in {month_year}.")
    basic = as_float(form.get("basic_salary"), employee.current_salary or 0)
    if basic <= 0:
        raise ValueError("This employee has no valid basic/current salary.")
    allowances = as_float(form.get("allowances"))
    deductions = as_float(form.get("deductions"))
    advance = as_float(form.get("advance_deduction"))
    loan = as_float(form.get("loan_deduction"))
    social = as_float(form.get("other_social_charges"))
    increment_percent = as_float(form.get("increment_percent"))
    cheque_amount = as_float(form.get("cheque_amount"))
    cash_override = form.get("cash_salary", "").strip()
    pol_ltr = as_float(form.get("pol_ltr"))
    pol_rate = as_float(form.get("pol_rate"), 272)

    per_day = basic / working_days
    attendance_deduction = round(counts["Absent"] * per_day, 2)
    increment_amount = round(basic * increment_percent / 100, 2)
    total_salary = basic + social + increment_amount
    gross_salary = basic + allowances
    net_salary = round(gross_salary - deductions - advance - loan - attendance_deduction, 2)
    cash_salary = max(net_salary - cheque_amount, 0) if not cash_override else as_float(cash_override)
    pol_amount = round(pol_ltr * pol_rate, 2)
    return {
        "name": employee.name, "designation": employee.designation, "date_of_joining": employee.hiring_date,
        "job_duration_years": job_duration_years(employee.hiring_date), "basic_salary": basic,
        "other_social_charges": social, "increment_percent": increment_percent,
        "increment_amount": increment_amount, "total_salary": total_salary, "allowances": allowances,
        "attendance_days": counts["Present"], "gross_salary": gross_salary, "deductions": deductions,
        "advance_deduction": advance, "loan_deduction": loan, "attendance_deduction": attendance_deduction,
        "cheque_amount": cheque_amount, "cash_salary": cash_salary, "net_salary": net_salary,
        "pol_ltr": pol_ltr, "pol_rate": pol_rate, "pol_amount": pol_amount,
        "cash_salary_plus_pol": round(cash_salary + pol_amount, 2),
        "balance_payment": round(net_salary - cheque_amount - cash_salary, 2),
        "payment_status": form.get("payment_status", "Pending"), "remarks": form.get("remarks", "").strip() or None,
        "present_days": counts["Present"], "absent_days": counts["Absent"], "leave_days": counts["Leave"],
    }


def bootstrap_database() -> None:
    db.create_all()
    # Configure this in the host dashboard. A default is retained only for a first local demo.
    if not AdminUser.query.first():
        username = os.environ.get("ADMIN_USERNAME", "admin")
        password = os.environ.get("ADMIN_PASSWORD", "ChangeThisImmediately123!")
        admin = AdminUser(username=username, password_hash=generate_password_hash(password))
        db.session.add(admin)
        db.session.commit()
        if "ADMIN_PASSWORD" not in os.environ:
            app.logger.warning("Using unsafe local bootstrap password. Set ADMIN_PASSWORD before public deployment.")


# --------------------------- old SQLite importer ---------------------------
def import_old_sqlite(source_path: str) -> dict:
    """Imports the legacy Tkinter database. Existing card IDs/month rows are skipped.

    It never imports or preserves a legacy plaintext password. Admin sets new employee
    passwords from the secure web portal after import.
    """
    src = sqlite3.connect(source_path)
    src.row_factory = sqlite3.Row
    report = Counter()
    try:
        table_names = {r[0] for r in src.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "employees" not in table_names:
            raise ValueError("The uploaded file does not appear to contain an employees table.")

        for row in src.execute("SELECT * FROM employees"):
            item = dict(row)
            card_id = (item.get("card_id") or "").strip()
            name = (item.get("name") or "").strip()
            if not card_id or not name:
                report["employees_invalid"] += 1
                continue
            if db.session.get(Employee, card_id):
                report["employees_skipped"] += 1
                continue
            values = {key: item.get(key) for key, _, _ in EMPLOYEE_FIELDS if key != "card_id"}
            for key in ("salary_on_joining", "current_salary"):
                try:
                    values[key] = as_float(values.get(key), None)
                except ValueError:
                    values[key] = None
            db.session.add(Employee(card_id=card_id, **values))
            report["employees_imported"] += 1

        if "attendance" in table_names:
            for row in src.execute("SELECT * FROM attendance"):
                item = dict(row)
                card_id = item.get("card_id")
                att_date = flexible_date(str(item.get("att_date") or ""))
                status = item.get("status")
                if not db.session.get(Employee, card_id) or not att_date or status not in {"Present", "Absent", "Leave"}:
                    report["attendance_invalid"] += 1
                    continue
                exists = Attendance.query.filter_by(card_id=card_id, att_date=att_date).first()
                if exists:
                    report["attendance_skipped"] += 1
                    continue
                db.session.add(Attendance(card_id=card_id, att_date=att_date, status=status,
                                          notes=item.get("notes"), leave_reason=item.get("leave_reason")))
                report["attendance_imported"] += 1

        if "payroll" in table_names:
            columns = [r[1] for r in src.execute("PRAGMA table_info(payroll)")]
            payroll_fields = {col.name for col in Payroll.__table__.columns} - {"id", "card_id", "month_year"}
            for row in src.execute("SELECT * FROM payroll"):
                item = dict(row)
                card_id, month_year = item.get("card_id"), item.get("month_year")
                if not db.session.get(Employee, card_id) or not card_id or not month_year:
                    report["payroll_invalid"] += 1
                    continue
                if Payroll.query.filter_by(card_id=card_id, month_year=month_year).first():
                    report["payroll_skipped"] += 1
                    continue
                values = {key: item.get(key) for key in payroll_fields if key in columns}
                if values.get("payment_date"):
                    values["payment_date"] = flexible_date(str(values["payment_date"]))
                db.session.add(Payroll(card_id=card_id, month_year=month_year, **values))
                report["payroll_imported"] += 1
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise
    finally:
        src.close()
    return dict(report)


# --------------------------------- routes ----------------------------------
@app.route("/")
def index():
    if session.get("user_type") == "admin":
        return redirect(url_for("admin_dashboard"))
    if session.get("user_type") == "employee":
        return redirect(url_for("employee_portal"))
    return redirect(url_for("login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        validate_csrf()
        identifier = request.form.get("identifier", "").strip()
        password = request.form.get("password", "")
        admin = AdminUser.query.filter(func.lower(AdminUser.username) == identifier.lower()).first()
        if admin and check_password_hash(admin.password_hash, password):
            session.clear(); session["user_type"] = "admin"; session["admin_id"] = admin.id
            flash("Signed in as administrator.", "success")
            return redirect(url_for("admin_dashboard"))
        employee = db.session.get(Employee, identifier)
        if employee and employee.check_password(password):
            session.clear(); session["user_type"] = "employee"; session["employee_card_id"] = employee.card_id
            flash(f"Welcome, {employee.name}.", "success")
            return redirect(url_for("employee_portal"))
        flash("Incorrect username/Card ID or password.", "danger")
    return render_template("login.html")


@app.post("/logout")
@login_required
def logout():
    validate_csrf()
    session.clear()
    flash("You have been signed out.", "success")
    return redirect(url_for("login"))


@app.route("/admin")
@admin_required
def admin_dashboard():
    return render_template("dashboard.html", employee_count=Employee.query.count(),
                           active_count=Employee.query.filter_by(employment_status="Active").count(),
                           attendance_today=Attendance.query.filter_by(att_date=date.today()).count(),
                           pending_payroll=Payroll.query.filter_by(payment_status="Pending").count())


@app.route("/admin/employees")
@admin_required
def employees():
    term = request.args.get("q", "").strip()
    query = Employee.query
    if term:
        like = f"%{term}%"
        query = query.filter(db.or_(Employee.card_id.ilike(like), Employee.name.ilike(like),
                                    Employee.cnic.ilike(like), Employee.designation.ilike(like)))
    return render_template("employees.html", employees=query.order_by(Employee.card_id).all(), term=term)


def populate_employee_from_form(employee: Employee, creating=False):
    for field, _, required in EMPLOYEE_FIELDS:
        if field == "card_id" and not creating:
            continue
        value = request.form.get(field, "").strip()
        if required and not value:
            raise ValueError(f"{field.replace('_', ' ').title()} is required.")
        if field in {"salary_on_joining", "current_salary"}:
            setattr(employee, field, as_float(value, None))
        elif field == "employment_status":
            setattr(employee, field, value or "Active")
        else:
            setattr(employee, field, value or None)
    new_password = request.form.get("new_password", "")
    if new_password:
        if len(new_password) < 10:
            raise ValueError("Employee password must contain at least 10 characters.")
        employee.set_password(new_password)


@app.route("/admin/employees/new", methods=["GET", "POST"])
@admin_required
def employee_new():
    if request.method == "POST":
        validate_csrf()
        try:
            card_id = request.form.get("card_id", "").strip()
            if db.session.get(Employee, card_id):
                raise ValueError("This Card ID already exists.")
            employee = Employee(card_id=card_id)
            populate_employee_from_form(employee, creating=True)
            db.session.add(employee); db.session.commit()
            flash(f"Employee {employee.name} was added.", "success")
            return redirect(url_for("employees"))
        except ValueError as exc:
            db.session.rollback(); flash(str(exc), "danger")
    return render_template("employee_form.html", employee=None, fields=EMPLOYEE_FIELDS)


@app.route("/admin/employees/<card_id>/edit", methods=["GET", "POST"])
@admin_required
def employee_edit(card_id):
    employee = db.session.get(Employee, card_id) or abort(404)
    if request.method == "POST":
        validate_csrf()
        try:
            populate_employee_from_form(employee)
            db.session.commit(); flash(f"Employee {employee.name} was updated.", "success")
            return redirect(url_for("employees"))
        except ValueError as exc:
            db.session.rollback(); flash(str(exc), "danger")
    return render_template("employee_form.html", employee=employee, fields=EMPLOYEE_FIELDS)


@app.post("/admin/employees/<card_id>/delete")
@admin_required
def employee_delete(card_id):
    validate_csrf()
    employee = db.session.get(Employee, card_id) or abort(404)
    db.session.delete(employee); db.session.commit()
    flash(f"Employee {employee.name} and linked attendance/payroll records were deleted.", "success")
    return redirect(url_for("employees"))


@app.route("/admin/attendance", methods=["GET", "POST"])
@admin_required
def admin_attendance():
    if request.method == "POST":
        validate_csrf()
        try:
            card_id = request.form.get("card_id", "")
            att_date = datetime.strptime(request.form.get("att_date", ""), "%Y-%m-%d").date()
            status = request.form.get("status", "")
            if not db.session.get(Employee, card_id): raise ValueError("Choose a valid employee.")
            if status not in {"Present", "Absent", "Leave"}: raise ValueError("Choose attendance status.")
            record = Attendance.query.filter_by(card_id=card_id, att_date=att_date).first()
            if not record:
                record = Attendance(card_id=card_id, att_date=att_date, status=status)
                db.session.add(record)
            record.status, record.notes = status, request.form.get("notes", "").strip() or None
            record.leave_reason = request.form.get("leave_reason", "").strip() or None
            db.session.commit(); flash("Attendance saved.", "success")
        except (ValueError, TypeError) as exc:
            db.session.rollback(); flash(str(exc), "danger")
        return redirect(url_for("admin_attendance", month=request.args.get("month", "")))

    month = request.args.get("month", "") or date.today().strftime("%Y-%m")
    try:
        year, month_num = [int(x) for x in month.split("-")]
        first, last = date(year, month_num, 1), date(year, month_num, calendar.monthrange(year, month_num)[1])
    except (ValueError, IndexError):
        month = date.today().strftime("%Y-%m"); first = date.today().replace(day=1); last = date.today()
    records = (Attendance.query.filter(Attendance.att_date >= first, Attendance.att_date <= last)
               .order_by(Attendance.att_date.desc(), Attendance.card_id).all())
    return render_template("attendance.html", employees=Employee.query.order_by(Employee.name).all(), records=records, month=month)


@app.post("/admin/attendance/<int:record_id>/delete")
@admin_required
def admin_attendance_delete(record_id):
    validate_csrf()
    record = db.session.get(Attendance, record_id) or abort(404)
    db.session.delete(record); db.session.commit(); flash("Attendance record deleted.", "success")
    return redirect(url_for("admin_attendance"))


@app.route("/admin/payroll")
@admin_required
def payroll():
    month = request.args.get("month", "").strip()
    query = Payroll.query
    if month: query = query.filter_by(month_year=month)
    rows = query.order_by(Payroll.month_year.desc(), Payroll.card_id).all()
    return render_template("payroll.html", rows=rows, employees=Employee.query.order_by(Employee.name).all(), month=month,
                           default_month=date.today().strftime("%b-%Y"))


@app.post("/admin/payroll/generate")
@admin_required
def payroll_generate():
    validate_csrf()
    card_id = request.form.get("card_id", "")
    month_year = request.form.get("month_year", "").strip()
    employee = db.session.get(Employee, card_id)
    try:
        if not employee: raise ValueError("Choose a valid employee.")
        parse_month_year(month_year)
        values = calculate_payroll_values(employee, month_year, request.form)
        row = Payroll.query.filter_by(card_id=card_id, month_year=month_year).first()
        if not row:
            row = Payroll(card_id=card_id, month_year=month_year); db.session.add(row)
        for key, value in values.items(): setattr(row, key, value)
        db.session.commit(); flash(f"Payroll generated for {employee.name}: {row.net_salary:,.2f} PKR net.", "success")
    except ValueError as exc:
        db.session.rollback(); flash(str(exc), "danger")
    return redirect(url_for("payroll", month=month_year))


@app.post("/admin/payroll/<int:row_id>/mark-paid")
@admin_required
def payroll_mark_paid(row_id):
    validate_csrf()
    row = db.session.get(Payroll, row_id) or abort(404)
    row.payment_status, row.payment_date = "Paid", date.today()
    db.session.commit(); flash("Payroll record marked paid.", "success")
    return redirect(url_for("payroll", month=row.month_year))


@app.route("/admin/payroll/export")
@admin_required
def payroll_export():
    month = request.args.get("month", "").strip()
    query = Payroll.query
    if month: query = query.filter_by(month_year=month)
    rows = query.order_by(Payroll.month_year, Payroll.card_id).all()
    stream = io.StringIO(); writer = csv.writer(stream)
    headers = [c.name for c in Payroll.__table__.columns]
    writer.writerow(headers)
    for row in rows: writer.writerow([getattr(row, h) for h in headers])
    suffix = month or "all_months"
    return Response(stream.getvalue(), mimetype="text/csv", headers={"Content-Disposition": f"attachment; filename=payroll_{suffix}.csv"})


@app.route("/admin/import-sqlite", methods=["GET", "POST"])
@admin_required
def import_sqlite():
    if request.method == "POST":
        validate_csrf()
        upload = request.files.get("database_file")
        if not upload or not upload.filename:
            flash("Choose the legacy .db file first.", "danger")
            return redirect(url_for("import_sqlite"))
        if not upload.filename.lower().endswith(".db"):
            flash("Only a .db SQLite database can be imported.", "danger")
            return redirect(url_for("import_sqlite"))
        with tempfile.NamedTemporaryFile(suffix="_" + secure_filename(upload.filename), delete=False) as tmp:
            upload.save(tmp.name); temp_path = tmp.name
        try:
            report = import_old_sqlite(temp_path)
            summary = ", ".join(f"{key.replace('_', ' ')}: {value}" for key, value in sorted(report.items()))
            flash("Legacy database import completed. " + (summary or "No new records found."), "success")
        except Exception as exc:
            flash(f"Import failed: {exc}", "danger")
        finally:
            try: os.unlink(temp_path)
            except OSError: pass
        return redirect(url_for("import_sqlite"))
    return render_template("import_sqlite.html")


@app.route("/me")
@employee_session_required
def employee_portal():
    employee = db.session.get(Employee, session["employee_card_id"]) or abort(404)
    records = Attendance.query.filter_by(card_id=employee.card_id).order_by(Attendance.att_date.desc()).limit(90).all()
    today_record = Attendance.query.filter_by(card_id=employee.card_id, att_date=date.today()).first()
    return render_template("employee_portal.html", employee=employee, records=records, today_record=today_record)


@app.post("/me/punch-in")
@employee_session_required
def employee_punch_in():
    """Employee may submit only one Present record for today. Admin can correct it.

    This is deliberately not treated as biometric/GPS proof of presence; organisations
    needing verified attendance should later add a QR, GPS, biometric or supervisor workflow.
    """
    validate_csrf()
    card_id = session["employee_card_id"]
    record = Attendance.query.filter_by(card_id=card_id, att_date=date.today()).first()
    if record:
        flash("Today's attendance is already recorded. Contact HR for correction.", "warning")
    else:
        db.session.add(Attendance(card_id=card_id, att_date=date.today(), status="Present", notes="Employee self check-in"))
        db.session.commit(); flash("Today's attendance has been submitted for HR review.", "success")
    return redirect(url_for("employee_portal"))


@app.errorhandler(400)
def bad_request(error):
    return render_template("error.html", code=400, message=getattr(error, "description", "Bad request.")), 400


@app.errorhandler(403)
def forbidden(error):
    return render_template("error.html", code=403, message="You do not have permission to access this page."), 403


@app.errorhandler(404)
def not_found(error):
    return render_template("error.html", code=404, message="The requested page does not exist."), 404


with app.app_context():
    bootstrap_database()


if __name__ == "__main__":
    app.run(debug=True)
