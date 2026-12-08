# 📚 LibraTrack – Library Management System

A complete, professional database project: **MySQL + Flask (Python) + Bootstrap 5**.
Librarians can manage books, members and categories, issue and return books, calculate late fines
automatically, and view live dashboards and reports.

---

## ✨ Features

| Area | What it does |
|------|--------------|
| **Authentication** | Secure login (hashed passwords), two roles: `admin` and `librarian`, CSRF protection on every form |
| **Dashboard** | Live statistics, "books issued per month" bar chart, "titles by category" doughnut chart, recent activity, books due soon |
| **Books** | Add / edit / delete, search by title, author or ISBN, filter by category and stock, pagination |
| **Members** | Add / edit / delete, search, suspend/activate, per-member borrowing history |
| **Categories** | Add / delete, shows how many titles each category holds |
| **Issue & Return** | Issue with due date, one-click return, automatic fine calculation, filter by *On loan / Overdue / Returned*, CSV export |
| **Business rules** | Max 3 books per member, no borrowing while suspended, no duplicate copy per member, no issue when out of stock |
| **Reports** | Most borrowed books, most active members, overdue list with contact details, low-stock list |

**Database features used:** primary/foreign keys, `UNIQUE` and `CHECK` constraints, indexes, `ENUM`, one
**stored function** (`fn_calc_fine`), two **triggers** (stock update on issue/return), two **views**,
`JOIN`s, `GROUP BY` aggregates, sub-queries, `CASE` expressions, date functions and transactions with row locking
(`SELECT … FOR UPDATE`).

---

## 🗂 Project structure

```
library-management-system/
├── app.py              # Flask backend: routes, validation, business logic
├── config.py           # Database credentials and library rules (edit this)
├── db.py               # MySQL connection + query helpers (PyMySQL)
├── setup_db.py         # Optional: creates the database by running database.sql
├── database.sql        # Schema, trigger, function, views, sample data, example queries
├── requirements.txt    # Python dependencies
├── README.md
├── templates/          # Jinja2 HTML pages (frontend)
│   ├── base.html  login.html  dashboard.html  books.html  book_form.html
│   ├── members.html  member_form.html  categories.html
│   ├── issues.html  issue_form.html  reports.html  error.html  _macros.html
└── static/
    ├── css/style.css   # Custom styling
    └── js/app.js       # Confirm dialogs, alert auto-dismiss
```

---

## 🗄 Database design

```
categories 1 ───< books 1 ───< issues >─── 1 members
                                  │
                                  └─── 1 users (issued_by)
```

| Table | Purpose | Key columns |
|-------|---------|-------------|
| `users` | Staff logins | `username` (unique), `password_hash`, `role` |
| `categories` | Book categories | `name` (unique) |
| `books` | Catalogue | `isbn` (unique), `total_copies`, `available_copies`, `category_id` → categories |
| `members` | Library members | `email` (unique), `membership_type`, `status` |
| `issues` | Every loan | `book_id`, `member_id`, `issue_date`, `due_date`, `return_date`, `fine_amount` |

**Other objects**

- `fn_calc_fine(due, returned, rate)` – returns `days late × rate`, or 0 when on time.
- `trg_issues_after_insert` – decreases `available_copies` when a book is issued.
- `trg_issues_after_update` – increases `available_copies` when `return_date` is set.
- `v_overdue_issues` – every unreturned book past its due date.
- `v_member_summary` – per-member totals: borrowed, currently holding, fines.

---

## 🚀 Setup (Windows, step by step)

### 1. Requirements
- **Python 3.9+** – <https://www.python.org/downloads/> (tick *Add Python to PATH* during install)
- **MySQL 8.0+** – MySQL Community Server (and optionally MySQL Workbench)
- An internet connection when you open the app (Bootstrap, icons and Chart.js load from a CDN)

### 2. Unzip and open the folder
Open **Command Prompt** inside the project folder:

```bat
cd path\to\library-management-system
```

### 3. Create a virtual environment and install packages
```bat
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
```

### 4. Set your MySQL password
Open `config.py` and change:

```python
DB_PASSWORD = os.getenv("DB_PASSWORD", "your_mysql_password")
```
(Also change `DB_USER` / `DB_HOST` if you don't use `root` on `localhost`.)

### 5. Create the database – choose ONE option

**Option A – one command (recommended)**
```bat
python setup_db.py
```

**Option B – MySQL command line**
```bat
mysql -u root -p < database.sql
```

**Option C – MySQL Workbench**
*File → Open SQL Script → `database.sql` → click the ⚡ Execute button.*

> ⚠️ `database.sql` starts with `DROP DATABASE IF EXISTS library_db;` so running it again **resets** the data.

### 6. Run the application
```bat
python app.py
```
Open **http://127.0.0.1:5000** in your browser.

### 7. Sign in

| Role | Username | Password |
|------|----------|----------|
| Admin (can also delete records) | `admin` | `admin123` |
| Librarian | `librarian` | `librarian123` |

---

## 🧪 Quick tour (to check everything works)

1. **Dashboard** – you should see 21 titles, 11 active members, 8 books on loan, 3 overdue and two charts.
2. **Issue / Return → Overdue** – three overdue loans with the fine accumulating so far.
3. Click **Return** on an overdue loan – a fine message appears (`days late × ₹2`), and the book's stock goes up (done by the trigger).
4. **Issue a book** – pick a book and member. Try issuing a 4th book to the same member: the rule is enforced.
5. **Reports** – top books, top members, overdue list with phone/email, low-stock list.

---

## 🔍 Useful SQL queries

The same queries are listed at the bottom of `database.sql`.

```sql
-- Top 5 most borrowed books
SELECT b.title, COUNT(*) AS times_issued
FROM issues i JOIN books b ON b.book_id = i.book_id
GROUP BY b.book_id, b.title ORDER BY times_issued DESC LIMIT 5;

-- Overdue books (via the view)
SELECT * FROM v_overdue_issues ORDER BY days_overdue DESC;

-- Members holding more than one book
SELECT full_name, currently_holding FROM v_member_summary WHERE currently_holding > 1;

-- Books per category (including empty categories)
SELECT c.name, COUNT(b.book_id) AS titles
FROM categories c LEFT JOIN books b ON b.category_id = c.category_id
GROUP BY c.category_id, c.name;
```

---

## ⚙️ Configuration

All settings are in `config.py`:

| Setting | Default | Meaning |
|---------|---------|---------|
| `LOAN_DAYS` | 14 | Default loan period |
| `FINE_PER_DAY` | 2.00 | Fine per overdue day |
| `MAX_BOOKS_PER_MEMBER` | 3 | Books a member may hold at once |
| `CURRENCY` | ₹ | Symbol shown in the UI |
| `PER_PAGE` | 10 | Rows per table page |
| `SECRET_KEY` | placeholder | **Change before deploying** |

You can also use environment variables: `DB_HOST`, `DB_PORT`, `DB_USER`, `DB_PASSWORD`, `DB_NAME`, `SECRET_KEY`.

---

## 🛠 Troubleshooting

| Problem | Fix |
|---------|-----|
| `Access denied for user 'root'` | Wrong password in `config.py` |
| `Can't connect to MySQL server` | Start MySQL (Services → *MySQL80* → Start) |
| `Unknown database 'library_db'` | Run step 5 |
| `'mysql' is not recognized` | Use Option A or C, or add MySQL's `bin` folder to PATH |
| `cryptography` error on login to MySQL 8 | `pip install cryptography` (already in requirements.txt) |
| Page looks unstyled | You're offline – Bootstrap loads from a CDN |
| `ModuleNotFoundError: flask` | Activate the venv: `venv\Scripts\activate` |

---

## 🔒 Security notes

- Passwords are stored as salted PBKDF2 hashes – never plain text.
- All SQL uses parameterised queries (protects against SQL injection).
- Every POST form carries a CSRF token; deletes are POST-only and admin-only.
- Before any real deployment: change `SECRET_KEY`, change the demo passwords, set `debug=False`
  in `app.py`, and run behind a production server such as Waitress or Gunicorn.

## 🌱 Ideas for extending the project

Reservations/holds, email reminders for overdue books, book cover uploads, user management screen,
fine payment tracking, barcode scanning, REST API.

---
*Built with Flask, PyMySQL, MySQL, Bootstrap 5 and Chart.js.*
