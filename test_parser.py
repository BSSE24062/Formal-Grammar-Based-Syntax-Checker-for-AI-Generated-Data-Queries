"""
Sample test runner for query_parser.py.

Run all sample tests:
    python test_parser.py

Test a single custom SQL query from the terminal:
    python test_parser.py "SELECT name FROM students WHERE age >= 18;"
"""

import re
import sys

# Import the parser and custom error class from src/query_parser.py
from src.query_parser import QueryParser, QuerySyntaxError


# ---------------------------------------------------------------------------
# TEMPORARY TOKENIZER (just for running tests until tokenizer.py is merged)
# ---------------------------------------------------------------------------
KEYWORDS = {
    "SELECT", "DISTINCT", "FROM", "AS", "WHERE", "GROUP", "BY",
    "HAVING", "ORDER", "ASC", "DESC", "AND", "OR", "NOT",
    "IS", "NULL", "TRUE", "FALSE",
    "COUNT", "SUM", "AVG", "MIN", "MAX",
}

OPERATORS = {"<>", ">=", "<=", "!=", "=", ">", "<"}
SYMBOLS = {"*", ",", ";", "(", ")"}

# Regex pattern to match one SQL token at a time (multi-char ops checked first)
TOKEN_PATTERN = re.compile(
    r"(<>|>=|<=|!=|[=><*,;()]|'[^']*'|-?\d+(?:\.\d+)?|[A-Za-z_][A-Za-z0-9_]*)"
)


def sample_tokenize(query):
    """Turn a SQL string into a list of (type, value, position) tuples ending in EOF."""
    tokens = []
    pos = 0

    while pos < len(query):
        # Skip spaces, tabs, and newlines
        if query[pos].isspace():
            pos += 1
            continue

        match = TOKEN_PATTERN.match(query, pos)
        if not match:
            raise QuerySyntaxError(
                f"Unexpected character {query[pos]!r} at position {pos}"
            )

        lexeme = match.group(1)
        start = match.start(1)
        upper = lexeme.upper()

        if upper in KEYWORDS:
            tok_type = upper          # e.g. "SELECT", "COUNT", "TRUE"
        elif lexeme in OPERATORS:
            tok_type = "OP"           # comparison operators
        elif lexeme in SYMBOLS:
            tok_type = lexeme         # '*', ',', ';', '(', ')'
        elif lexeme.startswith("'"):
            tok_type = "STRING"       # text inside single quotes
        elif lexeme[0].isdigit() or (lexeme[0] == "-" and len(lexeme) > 1):
            tok_type = "NUMBER"       # integers, decimals, or negative numbers
        else:
            tok_type = "ID"           # table names, column names, aliases

        tokens.append((tok_type, lexeme, start))
        pos = match.end(1)

    tokens.append(("EOF", "", len(query)))
    return tokens


def check_query(sql):
    """Run tokenizer + QueryParser on one SQL string and return (status, message)."""
    try:
        tokens = sample_tokenize(sql)
        parser = QueryParser(tokens)
        parser.parse_query()
        return "VALID", "Valid SQL syntax."
    except QuerySyntaxError as exc:
        return "INVALID", str(exc)
    except NotImplementedError as exc:
        return "TODO", str(exc)


# ---------------------------------------------------------------------------
# SAMPLE TEST CASES: (sql_string, expected_result)
# Feel free to add your own SQL queries to this list!
# ---------------------------------------------------------------------------
TEST_CASES = [
    # --- VALID QUERIES (should return VALID) ---
    ("SELECT * FROM users;", "VALID"),
    ("select name, age from students;", "VALID"),
    ("SELECT DISTINCT dept, COUNT(*) AS total FROM students AS s GROUP BY dept;", "VALID"),
    ("SELECT name, SUM(DISTINCT score) AS total_score FROM grades GROUP BY name, term;", "VALID"),
    ("SELECT name FROM students WHERE age >= 15;", "VALID"),
    ("SELECT name FROM students WHERE (term = 'fall' AND year >= 2024) OR NOT status <> 'dropped';", "VALID"),
    ("SELECT name FROM students WHERE email IS NOT NULL AND active = TRUE;", "VALID"),
    ("SELECT name FROM students WHERE price > cost AND discount = -5;", "VALID"),

    # --- INVALID QUERIES (should return INVALID) ---
    ("SELECT FROM students;", "INVALID"),                          # missing select list
    ("SELECT SUM(*) FROM students;", "INVALID"),                   # '*' only allowed in COUNT(*)
    ("SELECT name FROM students WHERE COUNT(*) > 2;", "INVALID"),  # no aggregates in WHERE
    ("SELECT name FROM students GROUP BY dept ASC;", "INVALID"),   # no ASC/DESC in GROUP BY
    ("SELECT name FROM students GROUP dept;", "INVALID"),          # missing BY after GROUP
    ("SELECT name FROM students", "INVALID"),                      # missing compulsory ';'
    ("SELECT * FROM users; extra", "INVALID"),                     # leftover text after ';'
    ("SELECT name FROM students WHERE age > ;", "INVALID"),        # missing value after '>'

    # --- VALID QUERIES (HAVING and ORDER BY now implemented!) ---
    ("SELECT dept, COUNT(*) FROM students GROUP BY dept HAVING COUNT(*) > 10;", "VALID"),
    ("SELECT dept, COUNT(*) FROM students WHERE cgpa >= 3.0 GROUP BY dept HAVING NOT COUNT(*) < 5 AND AVG(cgpa) >= 3.2 ORDER BY dept ASC, COUNT(*) DESC;", "VALID"),
    ("SELECT name FROM students ORDER BY age DESC;", "VALID"),
    ("SELECT name, AVG(score) FROM grades WHERE (term = 'fall' AND year >= 2024) OR status <> 'dropped' GROUP BY name ORDER BY AVG(score) DESC;", "VALID"),

    # --- INVALID QUERIES IN HAVING / ORDER BY ---
    ("SELECT dept, COUNT(*) FROM students GROUP BY dept HAVING ;", "INVALID"),       # missing condition
    ("SELECT name FROM students ORDER BY 123;", "INVALID"),                          # NUMBER not allowed in ORDER BY
    ("SELECT name FROM students ORDER BY age ASCENDING;", "INVALID"),                # invalid direction keyword
]


if __name__ == "__main__":
    # If the user passed a SQL query in the command line, test just that query:
    if len(sys.argv) > 1:
        custom_sql = " ".join(sys.argv[1:])
        status, message = check_query(custom_sql)
        print(f"[{status}] {custom_sql}\n -> {message}")
        sys.exit(0)

    # Otherwise, run every test case in TEST_CASES:
    passed = 0
    for sql, expected in TEST_CASES:
        actual, message = check_query(sql)
        ok = actual == expected
        if ok:
            passed += 1
        tag = "PASS" if ok else "FAIL"
        print(f"[{tag}] (expected {expected}, got {actual}) {sql}")
        if actual != "VALID":
            print(f"       -> {message}")

    print(f"\nSummary: {passed}/{len(TEST_CASES)} tests matched expected status.")
