"""LibraTrack - Library Management System (Flask + MySQL)."""
import csv
import io
import math
import re
import secrets
from datetime import date
from functools import wraps

import pymysql
from flask import (Flask, Response, abort, flash, jsonify, redirect,
                   render_template, request, session, url_for)
from werkzeug.security import check_password_hash

import config
from db import close_db, execute, get_db, query

app = Flask(__name__)
app.secret_key = config.SECRET_KEY
app.teardown_appcontext(close_db)

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


# ----------------------------------------------------------------------
# Security helpers: login, roles, CSRF
# ----------------------------------------------------------------------
def login_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("login", next=request.path))
        return view(*args, **kwargs)
    return wrapper


def admin_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if session.get("role") != "admin":
            flash("Only administrators can do that.", "warning")
            return redirect(request.referrer or url_for("dashboard"))
        return view(*args, **kwargs)
    return wrapper


def csrf_token():
    if "_csrf" not in session:
        session["_csrf"] = secrets.token_hex(16)
    return session["_csrf"]


@app.before_request
def csrf_protect():
    if request.method == "POST":
        token = session.get("_csrf")
        if not token or not secrets.compare_digest(token, request.form.get("_csrf", "")):
            abort(400, "Invalid or missing security token. Reload the page and try again.")


app.jinja_env.globals.update(csrf_token=csrf_token, config=config)


@app.template_filter("fmt_date")
def fmt_date(value):
    return value.strftime("%d %b %Y") if value else "-"


@app.template_filter("money")
def money(value):
    return f"{config.CURRENCY}{float(value or 0):,.2f}"


# ----------------------------------------------------------------------
# Utilities
# ----------------------------------------------------------------------
def page_info(count_sql, args):
    """Return (page, pages, total, offset) for the ?page= parameter."""
    total = query(count_sql, args, one=True)["c"]
    pages = max(1, math.ceil(total / config.PER_PAGE))
    page = min(max(request.args.get("page", 1, type=int), 1), pages)
    return page, pages, total, (page - 1) * config.PER_PAGE


def to_int(value, default=None):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


ISSUE_STATUS_SQL = """
    CASE WHEN i.return_date IS NOT NULL THEN 'Returned'
         WHEN i.due_date < CURDATE()    THEN 'Overdue'
         ELSE 'Issued' END
"""


# ----------------------------------------------------------------------
# Authentication
# ----------------------------------------------------------------------
@app.route("/login", methods=["GET", "POST"])
def login():
    if "user_id" in session:
        return redirect(url_for("dashboard"))
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        user = query("SELECT * FROM users WHERE username = %s", (username,), one=True)
        if user and check_password_hash(user["password_hash"], password):
            session.clear()
            session.update(user_id=user["user_id"], full_name=user["full_name"],
                           role=user["role"])
            nxt = request.args.get("next", "")
            return redirect(nxt if nxt.startswith("/") and not nxt.startswith("//")
                            else url_for("dashboard"))
        flash("Invalid username or password.", "danger")
    return render_template("login.html")


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("You have been signed out.", "info")
    return redirect(url_for("login"))


# ----------------------------------------------------------------------
# Dashboard
# ----------------------------------------------------------------------
@app.route("/")
@login_required
def dashboard():
    stats = query("""
        SELECT
          (SELECT COUNT(*) FROM books)                                          AS titles,
          (SELECT COALESCE(SUM(total_copies), 0) FROM books)                    AS copies,
          (SELECT COUNT(*) FROM members WHERE status = 'Active')                AS members,
          (SELECT COUNT(*) FROM issues WHERE return_date IS NULL)               AS active_loans,
          (SELECT COUNT(*) FROM issues
             WHERE return_date IS NULL AND due_date < CURDATE())                AS overdue,
          (SELECT COALESCE(SUM(fine_amount), 0) FROM issues)                    AS fines
    """, one=True)
    recent = query(f"""
        SELECT i.issue_id, b.title, m.full_name AS member_name, i.issue_date,
               i.due_date, {ISSUE_STATUS_SQL} AS status
        FROM issues i
        JOIN books b   ON b.book_id = i.book_id
        JOIN members m ON m.member_id = i.member_id
        ORDER BY i.issue_id DESC LIMIT 6
    """)
    due_soon = query("""
        SELECT i.issue_id, b.title, m.full_name AS member_name, i.due_date
        FROM issues i
        JOIN books b   ON b.book_id = i.book_id
        JOIN members m ON m.member_id = i.member_id
        WHERE i.return_date IS NULL AND i.due_date BETWEEN CURDATE() AND CURDATE() + INTERVAL 5 DAY
        ORDER BY i.due_date LIMIT 5
    """)
    return render_template("dashboard.html", stats=stats, recent=recent, due_soon=due_soon)


@app.route("/api/stats")
@login_required
def api_stats():
    by_category = query("""
        SELECT c.name, COUNT(b.book_id) AS total
        FROM categories c LEFT JOIN books b ON b.category_id = c.category_id
        GROUP BY c.category_id, c.name ORDER BY total DESC
    """)
    monthly = query("""
        SELECT DATE_FORMAT(issue_date, '%%b %%Y') AS label, COUNT(*) AS total
        FROM issues
        WHERE issue_date >= DATE_SUB(DATE_FORMAT(CURDATE(), '%%Y-%%m-01'), INTERVAL 5 MONTH)
        GROUP BY DATE_FORMAT(issue_date, '%%Y-%%m'), DATE_FORMAT(issue_date, '%%b %%Y')
        ORDER BY DATE_FORMAT(issue_date, '%%Y-%%m')
    """)
    return jsonify(
        categories={"labels": [r["name"] for r in by_category],
                    "data": [int(r["total"]) for r in by_category]},
        monthly={"labels": [r["label"] for r in monthly],
                 "data": [int(r["total"]) for r in monthly]},
    )


# ----------------------------------------------------------------------
# Books
# ----------------------------------------------------------------------
def read_book_form():
    f = request.form
    data = {
        "isbn": f.get("isbn", "").strip(),
        "title": f.get("title", "").strip(),
        "author": f.get("author", "").strip(),
        "publisher": f.get("publisher", "").strip() or None,
        "publish_year": to_int(f.get("publish_year")),
        "category_id": to_int(f.get("category_id")),
        "total_copies": to_int(f.get("total_copies"), 0),
        "shelf_location": f.get("shelf_location", "").strip() or None,
    }
    errors = []
    if not data["isbn"]:
        errors.append("ISBN is required.")
    if not data["title"]:
        errors.append("Title is required.")
    if not data["author"]:
        errors.append("Author is required.")
    if data["total_copies"] < 1:
        errors.append("Total copies must be at least 1.")
    if data["publish_year"] is not None and not 1000 <= data["publish_year"] <= date.today().year + 1:
        errors.append("Publish year looks invalid.")
    return data, errors


@app.route("/books")
@login_required
def books():
    q = request.args.get("q", "").strip()
    cat = request.args.get("category", type=int)
    avail = request.args.get("available") == "1"
    where, args = ["1=1"], []
    if q:
        where.append("(b.title LIKE %s OR b.author LIKE %s OR b.isbn LIKE %s)")
        args += [f"%{q}%"] * 3
    if cat:
        where.append("b.category_id = %s")
        args.append(cat)
    if avail:
        where.append("b.available_copies > 0")
    clause = " AND ".join(where)
    page, pages, total, offset = page_info(f"SELECT COUNT(*) AS c FROM books b WHERE {clause}", args)
    rows = query(f"""
        SELECT b.*, c.name AS category
        FROM books b LEFT JOIN categories c ON c.category_id = b.category_id
        WHERE {clause} ORDER BY b.title LIMIT %s OFFSET %s
    """, args + [config.PER_PAGE, offset])
    cats = query("SELECT category_id, name FROM categories ORDER BY name")
    return render_template("books.html", books=rows, cats=cats, q=q, cat=cat, avail=avail,
                           page=page, pages=pages, total=total)


@app.route("/books/add", methods=["GET", "POST"])
@login_required
def book_add():
    cats = query("SELECT category_id, name FROM categories ORDER BY name")
    if request.method == "POST":
        data, errors = read_book_form()
        if errors:
            for e in errors:
                flash(e, "danger")
            return render_template("book_form.html", book=data, cats=cats, mode="add")
        try:
            execute("""
                INSERT INTO books (isbn, title, author, publisher, publish_year, category_id,
                                   total_copies, available_copies, shelf_location)
                VALUES (%(isbn)s, %(title)s, %(author)s, %(publisher)s, %(publish_year)s,
                        %(category_id)s, %(total_copies)s, %(total_copies)s, %(shelf_location)s)
            """, data)
        except pymysql.err.IntegrityError:
            flash("A book with that ISBN already exists.", "danger")
            return render_template("book_form.html", book=data, cats=cats, mode="add")
        flash(f"'{data['title']}' was added to the catalogue.", "success")
        return redirect(url_for("books"))
    return render_template("book_form.html", book={"total_copies": 1}, cats=cats, mode="add")


@app.route("/books/<int:book_id>/edit", methods=["GET", "POST"])
@login_required
def book_edit(book_id):
    book = query("SELECT * FROM books WHERE book_id = %s", (book_id,), one=True)
    if not book:
        abort(404)
    cats = query("SELECT category_id, name FROM categories ORDER BY name")
    if request.method == "POST":
        data, errors = read_book_form()
        on_loan = book["total_copies"] - book["available_copies"]
        if data["total_copies"] < on_loan:
            errors.append(f"{on_loan} copies are on loan, so total copies cannot be lower than that.")
        if errors:
            for e in errors:
                flash(e, "danger")
            data["book_id"] = book_id
            return render_template("book_form.html", book=data, cats=cats, mode="edit")
        data["book_id"] = book_id
        data["available"] = data["total_copies"] - on_loan
        try:
            execute("""
                UPDATE books SET isbn=%(isbn)s, title=%(title)s, author=%(author)s,
                       publisher=%(publisher)s, publish_year=%(publish_year)s,
                       category_id=%(category_id)s, total_copies=%(total_copies)s,
                       available_copies=%(available)s, shelf_location=%(shelf_location)s
                WHERE book_id=%(book_id)s
            """, data)
        except pymysql.err.IntegrityError:
            flash("Another book already uses that ISBN.", "danger")
            return render_template("book_form.html", book=data, cats=cats, mode="edit")
        flash("Book updated.", "success")
        return redirect(url_for("books"))
    return render_template("book_form.html", book=book, cats=cats, mode="edit")


@app.route("/books/<int:book_id>/delete", methods=["POST"])
@login_required
@admin_required
def book_delete(book_id):
    try:
        _, count = execute("DELETE FROM books WHERE book_id = %s", (book_id,))
        flash("Book deleted." if count else "Book not found.", "success" if count else "warning")
    except pymysql.err.IntegrityError:
        flash("This book has borrowing history and cannot be deleted.", "danger")
    return redirect(url_for("books"))


# ----------------------------------------------------------------------
# Members
# ----------------------------------------------------------------------
def read_member_form():
    f = request.form
    data = {
        "full_name": f.get("full_name", "").strip(),
        "email": f.get("email", "").strip().lower(),
        "phone": f.get("phone", "").strip() or None,
        "address": f.get("address", "").strip() or None,
        "membership_type": f.get("membership_type", "Student"),
        "status": f.get("status", "Active"),
    }
    errors = []
    if not data["full_name"]:
        errors.append("Full name is required.")
    if not EMAIL_RE.match(data["email"]):
        errors.append("Enter a valid email address.")
    if data["phone"] and not re.fullmatch(r"[0-9+\-\s]{7,15}", data["phone"]):
        errors.append("Phone number looks invalid.")
    if data["membership_type"] not in ("Student", "Faculty", "General"):
        errors.append("Invalid membership type.")
    if data["status"] not in ("Active", "Suspended"):
        errors.append("Invalid status.")
    return data, errors


@app.route("/members")
@login_required
def members():
    q = request.args.get("q", "").strip()
    where, args = ["1=1"], []
    if q:
        where.append("(m.full_name LIKE %s OR m.email LIKE %s OR m.phone LIKE %s)")
        args += [f"%{q}%"] * 3
    clause = " AND ".join(where)
    page, pages, total, offset = page_info(
        f"SELECT COUNT(*) AS c FROM members m WHERE {clause}", args)
    rows = query(f"""
        SELECT s.*, m.email, m.phone, m.joined_on
        FROM members m JOIN v_member_summary s ON s.member_id = m.member_id
        WHERE {clause} ORDER BY m.full_name LIMIT %s OFFSET %s
    """, args + [config.PER_PAGE, offset])
    return render_template("members.html", members=rows, q=q, page=page, pages=pages, total=total)


@app.route("/members/add", methods=["GET", "POST"])
@login_required
def member_add():
    if request.method == "POST":
        data, errors = read_member_form()
        if errors:
            for e in errors:
                flash(e, "danger")
            return render_template("member_form.html", member=data, mode="add")
        try:
            execute("""
                INSERT INTO members (full_name, email, phone, address, membership_type, status)
                VALUES (%(full_name)s, %(email)s, %(phone)s, %(address)s, %(membership_type)s, %(status)s)
            """, data)
        except pymysql.err.IntegrityError:
            flash("A member with that email already exists.", "danger")
            return render_template("member_form.html", member=data, mode="add")
        flash(f"{data['full_name']} is now a library member.", "success")
        return redirect(url_for("members"))
    return render_template("member_form.html", member={"membership_type": "Student", "status": "Active"},
                           mode="add")


@app.route("/members/<int:member_id>/edit", methods=["GET", "POST"])
@login_required
def member_edit(member_id):
    member = query("SELECT * FROM members WHERE member_id = %s", (member_id,), one=True)
    if not member:
        abort(404)
    if request.method == "POST":
        data, errors = read_member_form()
        data["member_id"] = member_id
        if errors:
            for e in errors:
                flash(e, "danger")
            return render_template("member_form.html", member=data, mode="edit")
        try:
            execute("""
                UPDATE members SET full_name=%(full_name)s, email=%(email)s, phone=%(phone)s,
                       address=%(address)s, membership_type=%(membership_type)s, status=%(status)s
                WHERE member_id=%(member_id)s
            """, data)
        except pymysql.err.IntegrityError:
            flash("Another member already uses that email.", "danger")
            return render_template("member_form.html", member=data, mode="edit")
        flash("Member updated.", "success")
        return redirect(url_for("members"))
    history = query(f"""
        SELECT i.issue_id, b.title, i.issue_date, i.due_date, i.return_date, i.fine_amount,
               {ISSUE_STATUS_SQL} AS status
        FROM issues i JOIN books b ON b.book_id = i.book_id
        WHERE i.member_id = %s ORDER BY i.issue_id DESC LIMIT 10
    """, (member_id,))
    return render_template("member_form.html", member=member, mode="edit", history=history)


@app.route("/members/<int:member_id>/delete", methods=["POST"])
@login_required
@admin_required
def member_delete(member_id):
    try:
        _, count = execute("DELETE FROM members WHERE member_id = %s", (member_id,))
        flash("Member deleted." if count else "Member not found.", "success" if count else "warning")
    except pymysql.err.IntegrityError:
        flash("This member has borrowing history and cannot be deleted. Suspend them instead.", "danger")
    return redirect(url_for("members"))


# ----------------------------------------------------------------------
# Categories
# ----------------------------------------------------------------------
@app.route("/categories", methods=["GET", "POST"])
@login_required
def categories():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        desc = request.form.get("description", "").strip() or None
        if not name:
            flash("Category name is required.", "danger")
        else:
            try:
                execute("INSERT INTO categories (name, description) VALUES (%s, %s)", (name, desc))
                flash(f"Category '{name}' added.", "success")
            except pymysql.err.IntegrityError:
                flash("That category already exists.", "danger")
        return redirect(url_for("categories"))
    rows = query("""
        SELECT c.*, COUNT(b.book_id) AS titles
        FROM categories c LEFT JOIN books b ON b.category_id = c.category_id
        GROUP BY c.category_id, c.name, c.description ORDER BY c.name
    """)
    return render_template("categories.html", categories=rows)


@app.route("/categories/<int:category_id>/delete", methods=["POST"])
@login_required
@admin_required
def category_delete(category_id):
    execute("DELETE FROM categories WHERE category_id = %s", (category_id,))
    flash("Category deleted. Its books are now uncategorised.", "success")
    return redirect(url_for("categories"))


# ----------------------------------------------------------------------
# Issue / return
# ----------------------------------------------------------------------
@app.route("/issues")
@login_required
def issues():
    status = request.args.get("status", "all")
    q = request.args.get("q", "").strip()
    where, args = ["1=1"], []
    if status == "active":
        where.append("i.return_date IS NULL")
    elif status == "overdue":
        where.append("i.return_date IS NULL AND i.due_date < CURDATE()")
    elif status == "returned":
        where.append("i.return_date IS NOT NULL")
    else:
        status = "all"
    if q:
        where.append("(b.title LIKE %s OR m.full_name LIKE %s)")
        args += [f"%{q}%"] * 2
    clause = " AND ".join(where)
    base = """FROM issues i JOIN books b ON b.book_id = i.book_id
              JOIN members m ON m.member_id = i.member_id"""
    page, pages, total, offset = page_info(f"SELECT COUNT(*) AS c {base} WHERE {clause}", args)
    rows = query(f"""
        SELECT i.*, b.title, m.full_name AS member_name, {ISSUE_STATUS_SQL} AS status,
               CASE WHEN i.return_date IS NULL AND i.due_date < CURDATE()
                    THEN DATEDIFF(CURDATE(), i.due_date) ELSE 0 END AS days_overdue
        {base} WHERE {clause} ORDER BY i.issue_id DESC LIMIT %s OFFSET %s
    """, args + [config.PER_PAGE, offset])
    return render_template("issues.html", issues=rows, status=status, q=q,
                           page=page, pages=pages, total=total)


@app.route("/issues/new", methods=["GET", "POST"])
@login_required
def issue_new():
    if request.method == "POST":
        book_id = to_int(request.form.get("book_id"))
        member_id = to_int(request.form.get("member_id"))
        days = min(max(to_int(request.form.get("days"), config.LOAN_DAYS), 1), 60)
        db = get_db()
        try:
            with db.cursor() as cur:
                cur.execute("SELECT title, available_copies FROM books WHERE book_id=%s FOR UPDATE",
                            (book_id,))
                book = cur.fetchone()
                cur.execute("SELECT full_name, status FROM members WHERE member_id=%s", (member_id,))
                member = cur.fetchone()
                if not book or not member:
                    raise ValueError("Please select a valid book and member.")
                if book["available_copies"] < 1:
                    raise ValueError(f"No copies of '{book['title']}' are available right now.")
                if member["status"] != "Active":
                    raise ValueError(f"{member['full_name']}'s membership is suspended.")
                cur.execute("""SELECT COUNT(*) AS c FROM issues
                               WHERE member_id=%s AND return_date IS NULL""", (member_id,))
                if cur.fetchone()["c"] >= config.MAX_BOOKS_PER_MEMBER:
                    raise ValueError(f"{member['full_name']} already holds "
                                     f"{config.MAX_BOOKS_PER_MEMBER} books (the maximum).")
                cur.execute("""SELECT COUNT(*) AS c FROM issues
                               WHERE member_id=%s AND book_id=%s AND return_date IS NULL""",
                            (member_id, book_id))
                if cur.fetchone()["c"]:
                    raise ValueError("This member already has a copy of this book.")
                cur.execute("""
                    INSERT INTO issues (book_id, member_id, issue_date, due_date, issued_by)
                    VALUES (%s, %s, CURDATE(), DATE_ADD(CURDATE(), INTERVAL %s DAY), %s)
                """, (book_id, member_id, days, session["user_id"]))
            db.commit()
            flash(f"Issued '{book['title']}' to {member['full_name']} for {days} days.", "success")
            return redirect(url_for("issues"))
        except ValueError as exc:
            db.rollback()
            flash(str(exc), "danger")
        except pymysql.MySQLError:
            db.rollback()
            flash("Database error while issuing the book. Please try again.", "danger")
    books_ = query("""SELECT book_id, title, author, available_copies FROM books
                      WHERE available_copies > 0 ORDER BY title""")
    members_ = query("SELECT member_id, full_name, membership_type FROM members "
                     "WHERE status = 'Active' ORDER BY full_name")
    return render_template("issue_form.html", books=books_, members=members_,
                           preset_book=request.args.get("book", type=int))


@app.route("/issues/<int:issue_id>/return", methods=["POST"])
@login_required
def issue_return(issue_id):
    _, count = execute("""
        UPDATE issues
        SET return_date = CURDATE(),
            fine_amount = fn_calc_fine(due_date, CURDATE(), %s)
        WHERE issue_id = %s AND return_date IS NULL
    """, (config.FINE_PER_DAY, issue_id))
    if not count:
        flash("That loan was not found or is already returned.", "warning")
    else:
        row = query("SELECT fine_amount FROM issues WHERE issue_id = %s", (issue_id,), one=True)
        fine = float(row["fine_amount"])
        if fine > 0:
            flash(f"Book returned. Late fine to collect: {config.CURRENCY}{fine:,.2f}", "warning")
        else:
            flash("Book returned on time. No fine.", "success")
    return redirect(request.referrer or url_for("issues"))


@app.route("/issues/export.csv")
@login_required
def issues_export():
    rows = query("""
        SELECT i.issue_id, b.title, b.isbn, m.full_name AS member, i.issue_date, i.due_date,
               i.return_date, i.fine_amount
        FROM issues i JOIN books b ON b.book_id = i.book_id
        JOIN members m ON m.member_id = i.member_id ORDER BY i.issue_id
    """)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Issue ID", "Title", "ISBN", "Member", "Issue date", "Due date",
                     "Return date", "Fine"])
    for r in rows:
        writer.writerow([r["issue_id"], r["title"], r["isbn"], r["member"], r["issue_date"],
                         r["due_date"], r["return_date"] or "", r["fine_amount"]])
    return Response(buf.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=issues.csv"})


# ----------------------------------------------------------------------
# Reports
# ----------------------------------------------------------------------
@app.route("/reports")
@login_required
def reports():
    top_books = query("""
        SELECT b.title, b.author, COUNT(i.issue_id) AS times_issued
        FROM books b JOIN issues i ON i.book_id = b.book_id
        GROUP BY b.book_id, b.title, b.author ORDER BY times_issued DESC, b.title LIMIT 5
    """)
    top_members = query("""
        SELECT full_name, membership_type, total_borrowed, total_fines
        FROM v_member_summary WHERE total_borrowed > 0
        ORDER BY total_borrowed DESC, full_name LIMIT 5
    """)
    overdue = query("SELECT * FROM v_overdue_issues ORDER BY days_overdue DESC")
    low_stock = query("""
        SELECT title, author, available_copies, total_copies FROM books
        WHERE available_copies <= 1 ORDER BY available_copies, title LIMIT 8
    """)
    return render_template("reports.html", top_books=top_books, top_members=top_members,
                           overdue=overdue, low_stock=low_stock)


# ----------------------------------------------------------------------
# Errors
# ----------------------------------------------------------------------
@app.errorhandler(404)
def not_found(_e):
    return render_template("error.html", code=404, message="We couldn't find that page."), 404


@app.errorhandler(400)
def bad_request(e):
    return render_template("error.html", code=400, message=getattr(e, "description", "Bad request.")), 400


@app.errorhandler(pymysql.err.OperationalError)
def db_down(_e):
    return render_template("error.html", code=500,
                           message="Cannot reach the database. Check config.py and that MySQL is running."), 500


if __name__ == "__main__":
    app.run(debug=True, port=5000)
