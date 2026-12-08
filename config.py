"""Application settings. Edit DB_PASSWORD (or set environment variables)."""
import os

DB_HOST = os.getenv("DB_HOST", "localhost")
DB_PORT = int(os.getenv("DB_PORT", "3306"))
DB_USER = os.getenv("DB_USER", "root")
DB_PASSWORD = os.getenv("DB_PASSWORD", "shreya29")   # <-- change this
DB_NAME = os.getenv("DB_NAME", "library_db")

# Used to sign login sessions. Change it before deploying anywhere public.
SECRET_KEY = os.getenv("SECRET_KEY", "change-this-secret-key-before-production")

# Library rules
LOAN_DAYS = 14               # default loan period
FINE_PER_DAY = 2.00          # fine per overdue day
MAX_BOOKS_PER_MEMBER = 3     # maximum books a member may hold at once
CURRENCY = "₹"
PER_PAGE = 10                # rows per page in tables
