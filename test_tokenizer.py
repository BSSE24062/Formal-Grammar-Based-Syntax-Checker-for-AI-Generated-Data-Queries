"""
Sample test runner for src/tokenizer.py (DFA Tokenizer).

Run all sample tests:
    python test_tokenizer.py

Inspect tokens and DFA transitions for a single SQL query:
    python test_tokenizer.py "SELECT name FROM students WHERE age >= 18;"
"""

import os
import sys

ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from src.parser_base import QuerySyntaxError
from src.query_parser import QueryParser
from src.tokenizer import tokenize, tokenize_with_trace


def check_tokenizer(sql, expected_types=None):
    """Run DFA tokenize() on one SQL string and return (status, detail)."""
    try:
        tokens = tokenize(sql)
        actual_types = [tok[0] for tok in tokens]
        if expected_types is not None and actual_types != expected_types:
            return (
                "MISMATCH",
                f"Expected token types {expected_types}, got {actual_types}",
            )
        return "VALID", f"{len(tokens) - 1} tokens (+EOF): {actual_types}"
    except QuerySyntaxError as exc:
        return "INVALID", str(exc)


def check_full_pipeline(sql):
    """Run DFA tokenizer + QueryParser together and return (status, message)."""
    try:
        tokens = tokenize(sql)
        QueryParser(tokens).parse_query()
        return "VALID", "Valid SQL syntax."
    except QuerySyntaxError as exc:
        return "INVALID", str(exc)


# ---------------------------------------------------------------------------
# TOKENIZER TEST CASES: (sql_string, expected_status, expected_token_types_or_None)
# ---------------------------------------------------------------------------
TOKENIZER_TEST_CASES = [
    # --- VALID TOKENIZATION (should return VALID) ---
    (
        "SELECT * FROM users;",
        "VALID",
        ["SELECT", "*", "FROM", "ID", ";", "EOF"],
    ),
    (
        "select Name, age_2, _dept from Students;",
        "VALID",
        ["SELECT", "ID", ",", "ID", ",", "ID", "FROM", "ID", ";", "EOF"],
    ),
    (
        "SELECT COUNT(*), SUM(DISTINCT price), AVG(score), MIN(a), MAX(b) FROM sales;",
        "VALID",
        [
            "SELECT",
            "COUNT", "(", "*", ")", ",",
            "SUM", "(", "DISTINCT", "ID", ")", ",",
            "AVG", "(", "ID", ")", ",",
            "MIN", "(", "ID", ")", ",",
            "MAX", "(", "ID", ")",
            "FROM", "ID", ";", "EOF",
        ],
    ),
    (
        "SELECT id FROM orders WHERE a=1 AND b>2 AND c<3 AND d>=4 AND e<=5 AND f!=6 AND g<>7;",
        "VALID",
        [
            "SELECT", "ID", "FROM", "ID", "WHERE",
            "ID", "OP", "NUMBER", "AND",
            "ID", "OP", "NUMBER", "AND",
            "ID", "OP", "NUMBER", "AND",
            "ID", "OP", "NUMBER", "AND",
            "ID", "OP", "NUMBER", "AND",
            "ID", "OP", "NUMBER", "AND",
            "ID", "OP", "NUMBER", ";", "EOF",
        ],
    ),
    (
        "SELECT item FROM sales WHERE discount = -5 AND tax <= 0.15 AND note = 'fall sale';",
        "VALID",
        [
            "SELECT", "ID", "FROM", "ID", "WHERE",
            "ID", "OP", "NUMBER", "AND",
            "ID", "OP", "NUMBER", "AND",
            "ID", "OP", "STRING", ";", "EOF",
        ],
    ),
    (
        "SELECT id FROM users WHERE email IS NOT NULL AND active = TRUE OR archived = FALSE;",
        "VALID",
        [
            "SELECT", "ID", "FROM", "ID", "WHERE",
            "ID", "IS", "NOT", "NULL", "AND",
            "ID", "OP", "TRUE", "OR",
            "ID", "OP", "FALSE", ";", "EOF",
        ],
    ),
    (
        "SELECT selected, order_id, count1, true_flag FROM group_table;",
        "VALID",
        ["SELECT", "ID", ",", "ID", ",", "ID", ",", "ID", "FROM", "ID", ";", "EOF"],
    ),
    (
        "SELECT name FROM students WHERE name = '';",
        "VALID",
        ["SELECT", "ID", "FROM", "ID", "WHERE", "ID", "OP", "STRING", ";", "EOF"],
    ),
    (
        "  \t\n  ",
        "VALID",
        ["EOF"],
    ),

    # --- INVALID / FAILED TOKENIZATION (lexical errors -> INVALID) ---
    ("SELECT 'unterminated FROM users;", "INVALID", None),     # unclosed string literal
    ("SELECT * FROM users WHERE a ! 1;", "INVALID", None),     # standalone '!' without '='
    ("SELECT * FROM users WHERE a = -;", "INVALID", None),     # standalone '-' without digits
    ("SELECT * FROM users WHERE a = 12.;", "INVALID", None),   # trailing dot in decimal
    ("SELECT * FROM users WHERE a = .5;", "INVALID", None),    # leading dot without integer part
    ("SELECT * FROM users WHERE a @ 1;", "INVALID", None),     # unsupported '@' character
    ("SELECT * FROM db.users;", "INVALID", None),              # unsupported '.' character
    ('SELECT * FROM users WHERE name = "Ali";', "INVALID", None),  # double-quoted string unsupported
    ("SELECT * FROM users WHERE a + b = 5;", "INVALID", None), # unsupported '+' operator
    ("SELECT * FROM users WHERE a / 2 = 5;", "INVALID", None), # unsupported '/' operator
]

# ---------------------------------------------------------------------------
# END-TO-END CASES (DFA Tokenizer + QueryParser)
# ---------------------------------------------------------------------------
PIPELINE_TEST_CASES = [
    ("SELECT DISTINCT dept, COUNT(*) AS total FROM students AS s GROUP BY dept;", "VALID"),
    ("SELECT dept, COUNT(*) FROM students GROUP BY dept HAVING COUNT(*) >= 5 ORDER BY dept ASC;", "VALID"),
    ("SELECT * FROM users WHERE (age >= 18 AND active = TRUE) OR NOT role <> 'guest';", "VALID"),
    ("SELECT * FROM students JOIN grades;", "INVALID"),         # parser rejects JOIN
    ("INSERT INTO students VALUES ('Ali', 20);", "INVALID"),   # parser rejects INSERT
    ("SELECT SUM(*) FROM students;", "INVALID"),               # parser rejects SUM(*)
    ("SELECT name FROM students WHERE 'abc;", "INVALID"),      # tokenizer rejects unclosed string
    ("SELECT name FROM students", "INVALID"),                  # parser rejects missing ';'
]


if __name__ == "__main__":
    if len(sys.argv) > 1:
        custom_sql = " ".join(sys.argv[1:])
        try:
            tokens, trace = tokenize_with_trace(custom_sql)
            print(f"[TOKENIZED] {custom_sql}")
            print("Tokens:")
            for tok in tokens:
                print(f"  {tok}")
            print("DFA Trace:")
            for pos, lexeme, tok_type, step in trace:
                print(f"  pos={pos}: {lexeme!r} -> {tok_type} [{step}]")
            status, message = check_full_pipeline(custom_sql)
            print(f"Parser Result: [{status}] {message}")
        except QuerySyntaxError as exc:
            print(f"[LEXICAL ERROR] {custom_sql}\n -> {exc}")
        sys.exit(0)

    print("=== DFA Tokenizer Tests ===")
    tok_passed = 0
    for sql, expected, expected_types in TOKENIZER_TEST_CASES:
        actual, detail = check_tokenizer(sql, expected_types)
        ok = actual == expected
        if ok:
            tok_passed += 1
        tag = "PASS" if ok else "FAIL"
        print(f"[{tag}] (expected {expected}, got {actual}) {sql!r}")
        if not ok or actual != "VALID":
            print(f"       -> {detail}")

    print("\n=== Full Pipeline Tests (Tokenizer + Parser) ===")
    pipe_passed = 0
    for sql, expected in PIPELINE_TEST_CASES:
        actual, message = check_full_pipeline(sql)
        ok = actual == expected
        if ok:
            pipe_passed += 1
        tag = "PASS" if ok else "FAIL"
        print(f"[{tag}] (expected {expected}, got {actual}) {sql}")
        if actual != "VALID":
            print(f"       -> {message}")

    total_passed = tok_passed + pipe_passed
    total_cases = len(TOKENIZER_TEST_CASES) + len(PIPELINE_TEST_CASES)
    print(f"\nSummary: {total_passed}/{total_cases} tests matched expected status.")
    sys.exit(0 if total_passed == total_cases else 1)
