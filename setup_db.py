"""Creates the database and loads sample data by running database.sql.

Usage:  python setup_db.py
(Alternative: mysql -u root -p < database.sql   or run it in MySQL Workbench.)
"""
import os
import sys

import pymysql

import config


def split_sql(text):
    """Split a SQL script into statements, honouring DELIMITER changes."""
    statements, buf, delim = [], [], ";"
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.upper().startswith("DELIMITER "):
            delim = stripped.split(None, 1)[1]
            continue
        if not buf and (not stripped or stripped.startswith("--")):
            continue
        buf.append(line)
        if stripped.endswith(delim):
            stmt = "\n".join(buf).strip()
            stmt = stmt[: -len(delim)].strip()
            if stmt:
                statements.append(stmt)
            buf = []
    return statements


def main():
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "database.sql")
    with open(path, encoding="utf-8") as fh:
        statements = split_sql(fh.read())

    try:
        conn = pymysql.connect(host=config.DB_HOST, port=config.DB_PORT,
                               user=config.DB_USER, password=config.DB_PASSWORD,
                               charset="utf8mb4", autocommit=True)
    except pymysql.err.OperationalError as exc:
        print(f"Could not connect to MySQL: {exc}")
        print("Check DB_HOST / DB_USER / DB_PASSWORD in config.py and that MySQL is running.")
        sys.exit(1)

    with conn.cursor() as cur:
        for i, stmt in enumerate(statements, 1):
            try:
                cur.execute(stmt)
            except pymysql.MySQLError as exc:
                print(f"Error in statement {i}: {exc}\n{stmt[:200]}")
                sys.exit(1)
    conn.close()
    print(f"Done. Executed {len(statements)} statements - database '{config.DB_NAME}' is ready.")
    print("Login with  admin / admin123   or   librarian / librarian123")


if __name__ == "__main__":
    main()
