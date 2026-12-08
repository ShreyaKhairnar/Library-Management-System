-- =====================================================================
--  LibraTrack - Library Management System
--  Database : library_db      Engine : MySQL 8.0+
--  Contents : tables, indexes, constraints, trigger, function, views,
--             sample data and a set of reference queries (see bottom).
-- =====================================================================

DROP DATABASE IF EXISTS library_db;
CREATE DATABASE library_db CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE library_db;

-- ---------------------------------------------------------------------
-- 1. TABLES
-- ---------------------------------------------------------------------

CREATE TABLE users (
    user_id        INT AUTO_INCREMENT PRIMARY KEY,
    full_name      VARCHAR(100) NOT NULL,
    username       VARCHAR(50)  NOT NULL UNIQUE,
    password_hash  VARCHAR(255) NOT NULL,
    role           ENUM('admin','librarian') NOT NULL DEFAULT 'librarian',
    created_at     TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB;

CREATE TABLE categories (
    category_id    INT AUTO_INCREMENT PRIMARY KEY,
    name           VARCHAR(80) NOT NULL UNIQUE,
    description    VARCHAR(255)
) ENGINE=InnoDB;

CREATE TABLE books (
    book_id          INT AUTO_INCREMENT PRIMARY KEY,
    isbn             VARCHAR(20)  NOT NULL UNIQUE,
    title            VARCHAR(200) NOT NULL,
    author           VARCHAR(120) NOT NULL,
    publisher        VARCHAR(120),
    publish_year     SMALLINT,
    category_id      INT NULL,
    total_copies     INT NOT NULL DEFAULT 1,
    available_copies INT NOT NULL DEFAULT 1,
    shelf_location   VARCHAR(30),
    created_at       TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_books_category FOREIGN KEY (category_id)
        REFERENCES categories(category_id) ON DELETE SET NULL ON UPDATE CASCADE,
    CONSTRAINT chk_books_copies CHECK (
        total_copies >= 1 AND available_copies >= 0 AND available_copies <= total_copies),
    INDEX idx_books_title  (title),
    INDEX idx_books_author (author)
) ENGINE=InnoDB;

CREATE TABLE members (
    member_id        INT AUTO_INCREMENT PRIMARY KEY,
    full_name        VARCHAR(100) NOT NULL,
    email            VARCHAR(120) NOT NULL UNIQUE,
    phone            VARCHAR(20),
    address          VARCHAR(255),
    membership_type  ENUM('Student','Faculty','General') NOT NULL DEFAULT 'Student',
    status           ENUM('Active','Suspended') NOT NULL DEFAULT 'Active',
    joined_on        DATE NOT NULL DEFAULT (CURRENT_DATE),
    INDEX idx_members_name (full_name)
) ENGINE=InnoDB;

CREATE TABLE issues (
    issue_id     INT AUTO_INCREMENT PRIMARY KEY,
    book_id      INT NOT NULL,
    member_id    INT NOT NULL,
    issue_date   DATE NOT NULL,
    due_date     DATE NOT NULL,
    return_date  DATE NULL,
    fine_amount  DECIMAL(8,2) NOT NULL DEFAULT 0.00,
    issued_by    INT NULL,
    CONSTRAINT fk_issues_book   FOREIGN KEY (book_id)   REFERENCES books(book_id)     ON DELETE RESTRICT,
    CONSTRAINT fk_issues_member FOREIGN KEY (member_id) REFERENCES members(member_id) ON DELETE RESTRICT,
    CONSTRAINT fk_issues_user   FOREIGN KEY (issued_by) REFERENCES users(user_id)     ON DELETE SET NULL,
    CONSTRAINT chk_issues_dates CHECK (due_date >= issue_date),
    INDEX idx_issues_return (return_date),
    INDEX idx_issues_due    (due_date)
) ENGINE=InnoDB;

-- ---------------------------------------------------------------------
-- 2. FUNCTION, TRIGGERS AND VIEWS
-- ---------------------------------------------------------------------

DELIMITER $$

-- Fine = (days late) x (rate per day); 0 when returned on time
CREATE FUNCTION fn_calc_fine(p_due DATE, p_returned DATE, p_rate DECIMAL(6,2))
RETURNS DECIMAL(8,2)
DETERMINISTIC
BEGIN
    IF p_returned > p_due THEN
        RETURN DATEDIFF(p_returned, p_due) * p_rate;
    END IF;
    RETURN 0.00;
END$$

-- Issuing a book reduces available stock
CREATE TRIGGER trg_issues_after_insert
AFTER INSERT ON issues
FOR EACH ROW
BEGIN
    IF NEW.return_date IS NULL THEN
        UPDATE books SET available_copies = available_copies - 1
        WHERE book_id = NEW.book_id;
    END IF;
END$$

-- Returning a book restores stock
CREATE TRIGGER trg_issues_after_update
AFTER UPDATE ON issues
FOR EACH ROW
BEGIN
    IF OLD.return_date IS NULL AND NEW.return_date IS NOT NULL THEN
        UPDATE books SET available_copies = available_copies + 1
        WHERE book_id = NEW.book_id;
    END IF;
END$$

DELIMITER ;

CREATE VIEW v_overdue_issues AS
SELECT i.issue_id, b.title, m.full_name AS member_name, m.email, m.phone,
       i.issue_date, i.due_date, DATEDIFF(CURDATE(), i.due_date) AS days_overdue
FROM issues i
JOIN books   b ON b.book_id   = i.book_id
JOIN members m ON m.member_id = i.member_id
WHERE i.return_date IS NULL AND i.due_date < CURDATE();

CREATE VIEW v_member_summary AS
SELECT m.member_id, m.full_name, m.membership_type, m.status,
       COUNT(i.issue_id)                                   AS total_borrowed,
       SUM(CASE WHEN i.return_date IS NULL THEN 1 ELSE 0 END) AS currently_holding,
       COALESCE(SUM(i.fine_amount), 0)                     AS total_fines
FROM members m
LEFT JOIN issues i ON i.member_id = m.member_id
GROUP BY m.member_id, m.full_name, m.membership_type, m.status;

-- ---------------------------------------------------------------------
-- 3. SAMPLE DATA
--    Login:  admin / admin123      librarian / librarian123
-- ---------------------------------------------------------------------

INSERT INTO users (full_name, username, password_hash, role) VALUES
('System Administrator', 'admin',     'pbkdf2:sha256:1000000$EJb5tYkHoZmMraKH$f779d2aa23c44740ca00208cc2e9cb0a3a9ae7a5b4dfd4c93770554698267ab9', 'admin'),
('Front Desk Librarian', 'librarian', 'pbkdf2:sha256:1000000$GNUGuu5AM45tNwve$2fc5c5dfa7ee88f1ebbbe91d9aa506a44dc82ecce248ce65a0bbb65432f0c15f', 'librarian');

INSERT INTO categories (name, description) VALUES
('Computer Science',  'Programming, algorithms and software engineering'),
('Data Science & AI', 'Machine learning, statistics and analytics'),
('Fiction',           'Novels and short stories'),
('Science',           'Physics, chemistry, biology and astronomy'),
('History',           'World and regional history'),
('Business',          'Management, finance and entrepreneurship'),
('Self Help',         'Personal growth and productivity'),
('Biography',         'Life stories and memoirs');

INSERT INTO books (isbn, title, author, publisher, publish_year, category_id, total_copies, available_copies, shelf_location) VALUES
('9780132350884', 'Clean Code',                              'Robert C. Martin',   'Prentice Hall',    2008, 1, 4, 4, 'A-01'),
('9780262033848', 'Introduction to Algorithms',              'Thomas H. Cormen',   'MIT Press',        2009, 1, 3, 3, 'A-02'),
('9780135957059', 'The Pragmatic Programmer',                'Andrew Hunt',        'Addison-Wesley',   2019, 1, 3, 3, 'A-03'),
('9781492056355', 'Fluent Python',                           'Luciano Ramalho',    'O''Reilly',        2022, 1, 2, 2, 'A-04'),
('9781098125974', 'Hands-On Machine Learning',               'Aurelien Geron',     'O''Reilly',        2022, 2, 4, 4, 'B-01'),
('9780387310732', 'Pattern Recognition and Machine Learning','Christopher Bishop', 'Springer',         2006, 2, 2, 2, 'B-02'),
('9781491957660', 'Python for Data Analysis',                'Wes McKinney',       'O''Reilly',        2022, 2, 3, 3, 'B-03'),
('9780262035613', 'Deep Learning',                           'Ian Goodfellow',     'MIT Press',        2016, 2, 3, 3, 'B-04'),
('9780061120084', 'To Kill a Mockingbird',                   'Harper Lee',         'Harper Perennial', 2002, 3, 3, 3, 'C-01'),
('9780743273565', 'The Great Gatsby',                        'F. Scott Fitzgerald','Scribner',         2004, 3, 2, 2, 'C-02'),
('9780451524935', '1984',                                    'George Orwell',      'Signet Classics',  1950, 3, 4, 4, 'C-03'),
('9780141439518', 'Pride and Prejudice',                     'Jane Austen',        'Penguin Classics', 2002, 3, 2, 2, 'C-04'),
('9780553380163', 'A Brief History of Time',                 'Stephen Hawking',    'Bantam',           1998, 4, 3, 3, 'D-01'),
('9780062316110', 'Sapiens',                                 'Yuval Noah Harari',  'Harper',           2015, 5, 4, 4, 'E-01'),
('9780143127741', 'The Discovery of India',                  'Jawaharlal Nehru',   'Penguin India',    2004, 5, 2, 2, 'E-02'),
('9780062301237', 'The Lean Startup',                        'Eric Ries',          'Currency',         2011, 6, 3, 3, 'F-01'),
('9780743269513', 'Good to Great',                           'Jim Collins',        'HarperBusiness',   2001, 6, 2, 2, 'F-02'),
('9780735211292', 'Atomic Habits',                           'James Clear',        'Avery',            2018, 7, 5, 5, 'G-01'),
('9780743269518', 'The 7 Habits of Highly Effective People', 'Stephen R. Covey',   'Free Press',       2004, 7, 3, 3, 'G-02'),
('9788129135155', 'Wings of Fire',                           'A.P.J. Abdul Kalam', 'Universities Press',1999, 8, 4, 4, 'H-01'),
('9781501127625', 'Steve Jobs',                              'Walter Isaacson',    'Simon & Schuster', 2011, 8, 2, 2, 'H-02');

INSERT INTO members (full_name, email, phone, address, membership_type, status, joined_on) VALUES
('Aarav Patil',     'aarav.patil@example.com',   '9822000001', 'College Road, Nashik',      'Student', 'Active',    CURDATE() - INTERVAL 300 DAY),
('Diya Deshmukh',   'diya.deshmukh@example.com', '9822000002', 'Gangapur Road, Nashik',     'Student', 'Active',    CURDATE() - INTERVAL 280 DAY),
('Rohan Joshi',     'rohan.joshi@example.com',   '9822000003', 'Panchavati, Nashik',        'Student', 'Active',    CURDATE() - INTERVAL 250 DAY),
('Sneha Kulkarni',  'sneha.kulkarni@example.com','9822000004', 'Nashik Road, Nashik',       'Faculty', 'Active',    CURDATE() - INTERVAL 400 DAY),
('Kunal Shinde',    'kunal.shinde@example.com',  '9822000005', 'Indira Nagar, Nashik',      'Student', 'Active',    CURDATE() - INTERVAL 200 DAY),
('Pooja More',      'pooja.more@example.com',    '9822000006', 'Satpur, Nashik',            'Student', 'Active',    CURDATE() - INTERVAL 190 DAY),
('Vikram Pawar',    'vikram.pawar@example.com',  '9822000007', 'Cidco, Nashik',             'General', 'Active',    CURDATE() - INTERVAL 150 DAY),
('Neha Gaikwad',    'neha.gaikwad@example.com',  '9822000008', 'Deolali Camp, Nashik',      'General', 'Active',    CURDATE() - INTERVAL 120 DAY),
('Prasad Jadhav',   'prasad.jadhav@example.com', '9822000009', 'Mhasrul, Nashik',           'Faculty', 'Active',    CURDATE() - INTERVAL 365 DAY),
('Ishita Bhosale',  'ishita.bhosale@example.com','9822000010', 'Dwarka, Nashik',            'Student', 'Active',    CURDATE() - INTERVAL 90 DAY),
('Manish Thakur',   'manish.thakur@example.com', '9822000011', 'Ambad, Nashik',             'General', 'Suspended', CURDATE() - INTERVAL 220 DAY),
('Riya Chavan',     'riya.chavan@example.com',   '9822000012', 'Tidke Colony, Nashik',      'Student', 'Active',    CURDATE() - INTERVAL 60 DAY);

-- Historical (returned) loans. Triggers do not change stock for these rows.
INSERT INTO issues (book_id, member_id, issue_date, due_date, return_date, fine_amount, issued_by) VALUES
(1,  1,  CURDATE() - INTERVAL 150 DAY, CURDATE() - INTERVAL 136 DAY, CURDATE() - INTERVAL 140 DAY,  0.00, 2),
(11, 2,  CURDATE() - INTERVAL 140 DAY, CURDATE() - INTERVAL 126 DAY, CURDATE() - INTERVAL 120 DAY,  0.00, 2),
(18, 3,  CURDATE() - INTERVAL 130 DAY, CURDATE() - INTERVAL 116 DAY, CURDATE() - INTERVAL 110 DAY,  0.00, 1),
(5,  4,  CURDATE() - INTERVAL 120 DAY, CURDATE() - INTERVAL 106 DAY, CURDATE() - INTERVAL 100 DAY,  0.00, 2),
(14, 5,  CURDATE() - INTERVAL 110 DAY, CURDATE() - INTERVAL 96 DAY,  CURDATE() - INTERVAL 90 DAY,   0.00, 2),
(11, 6,  CURDATE() - INTERVAL 100 DAY, CURDATE() - INTERVAL 86 DAY,  CURDATE() - INTERVAL 80 DAY,   0.00, 1),
(18, 7,  CURDATE() - INTERVAL 95 DAY,  CURDATE() - INTERVAL 81 DAY,  CURDATE() - INTERVAL 76 DAY,   8.00, 2),
(20, 8,  CURDATE() - INTERVAL 85 DAY,  CURDATE() - INTERVAL 71 DAY,  CURDATE() - INTERVAL 66 DAY,   0.00, 2),
(7,  9,  CURDATE() - INTERVAL 75 DAY,  CURDATE() - INTERVAL 61 DAY,  CURDATE() - INTERVAL 58 DAY,   0.00, 1),
(1,  10, CURDATE() - INTERVAL 70 DAY,  CURDATE() - INTERVAL 56 DAY,  CURDATE() - INTERVAL 50 DAY,   0.00, 2),
(11, 1,  CURDATE() - INTERVAL 60 DAY,  CURDATE() - INTERVAL 46 DAY,  CURDATE() - INTERVAL 40 DAY,  12.00, 2),
(18, 2,  CURDATE() - INTERVAL 55 DAY,  CURDATE() - INTERVAL 41 DAY,  CURDATE() - INTERVAL 38 DAY,   0.00, 2),
(5,  3,  CURDATE() - INTERVAL 45 DAY,  CURDATE() - INTERVAL 31 DAY,  CURDATE() - INTERVAL 28 DAY,   0.00, 1),
(9,  12, CURDATE() - INTERVAL 35 DAY,  CURDATE() - INTERVAL 21 DAY,  CURDATE() - INTERVAL 18 DAY,   0.00, 2),
(3,  5,  CURDATE() - INTERVAL 30 DAY,  CURDATE() - INTERVAL 16 DAY,  CURDATE() - INTERVAL 12 DAY,   0.00, 2);

-- Currently issued (triggers reduce available_copies automatically)
INSERT INTO issues (book_id, member_id, issue_date, due_date, return_date, fine_amount, issued_by) VALUES
(1,  3,  CURDATE() - INTERVAL 30 DAY, CURDATE() - INTERVAL 16 DAY, NULL, 0.00, 2),  -- overdue
(14, 6,  CURDATE() - INTERVAL 25 DAY, CURDATE() - INTERVAL 11 DAY, NULL, 0.00, 2),  -- overdue
(20, 7,  CURDATE() - INTERVAL 20 DAY, CURDATE() - INTERVAL 6 DAY,  NULL, 0.00, 1),  -- overdue
(18, 1,  CURDATE() - INTERVAL 10 DAY, CURDATE() + INTERVAL 4 DAY,  NULL, 0.00, 2),
(11, 4,  CURDATE() - INTERVAL 8 DAY,  CURDATE() + INTERVAL 6 DAY,  NULL, 0.00, 2),
(5,  8,  CURDATE() - INTERVAL 5 DAY,  CURDATE() + INTERVAL 9 DAY,  NULL, 0.00, 1),
(16, 10, CURDATE() - INTERVAL 3 DAY,  CURDATE() + INTERVAL 11 DAY, NULL, 0.00, 2),
(2,  12, CURDATE() - INTERVAL 1 DAY,  CURDATE() + INTERVAL 13 DAY, NULL, 0.00, 2);

-- ---------------------------------------------------------------------
-- 4. REFERENCE QUERIES (the application runs similar queries)
-- ---------------------------------------------------------------------
-- a) Books currently available, with category
--    SELECT b.title, b.author, c.name AS category, b.available_copies
--    FROM books b LEFT JOIN categories c ON c.category_id = b.category_id
--    WHERE b.available_copies > 0 ORDER BY b.title;
--
-- b) Top 5 most borrowed books
--    SELECT b.title, COUNT(*) AS times_issued
--    FROM issues i JOIN books b ON b.book_id = i.book_id
--    GROUP BY b.book_id, b.title ORDER BY times_issued DESC LIMIT 5;
--
-- c) Overdue books (uses a view)
--    SELECT * FROM v_overdue_issues ORDER BY days_overdue DESC;
--
-- d) Members holding more than one book right now
--    SELECT full_name, currently_holding FROM v_member_summary
--    WHERE currently_holding > 1;
--
-- e) Total fine collected per month
--    SELECT DATE_FORMAT(return_date, '%Y-%m') AS month, SUM(fine_amount) AS fines
--    FROM issues WHERE return_date IS NOT NULL GROUP BY month ORDER BY month;
--
-- f) Books per category (including empty categories)
--    SELECT c.name, COUNT(b.book_id) AS titles
--    FROM categories c LEFT JOIN books b ON b.category_id = c.category_id
--    GROUP BY c.category_id, c.name;
