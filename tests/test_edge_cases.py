"""
10 edge-case SQL tests (boundary valid cases and tricky real-SQL rejections).

Run with:
    python -m unittest discover tests
"""

import os
import sys
import unittest

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from src.query_parser import QueryParser, QuerySyntaxError

try:
    from src.tokenizer import tokenize
except ImportError:
    from test_parser import sample_tokenize as tokenize


class TestEdgeCases(unittest.TestCase):
    """Tests tricky boundary cases from the real-SQL grammar."""

    def assert_valid_sql(self, sql):
        tokens = tokenize(sql)
        QueryParser(tokens).parse_query()

    def assert_invalid_sql(self, sql):
        with self.assertRaises(QuerySyntaxError):
            tokens = tokenize(sql)
            QueryParser(tokens).parse_query()

    def test_01_lowercase_and_mixed_case_keywords(self):
        # SQL keywords are case-insensitive in real SQL.
        self.assert_valid_sql("select Name, Count(*) from Students where Age >= 18 order by Name asc;")

    def test_02_negative_and_decimal_numbers(self):
        self.assert_valid_sql("SELECT item FROM sales WHERE discount = -5 AND tax <= 0.15;")

    def test_03_column_to_column_and_value_on_left(self):
        self.assert_valid_sql("SELECT id FROM products WHERE price > cost AND 100 <= stock;")

    def test_04_nested_parentheses_and_repeated_not(self):
        self.assert_valid_sql(
            "SELECT id FROM users WHERE ((NOT NOT active = TRUE) AND (role = 'admin' OR role = 'mod'));"
        )

    def test_05_having_without_group_by(self):
        # Valid in real SQL (treats the entire table as a single group).
        self.assert_valid_sql("SELECT COUNT(*) FROM students HAVING COUNT(*) > 0;")

    def test_06_sum_star_rejected(self):
        # '*' is only valid inside COUNT(*), never SUM/AVG/MIN/MAX.
        self.assert_invalid_sql("SELECT SUM(*) FROM students;")

    def test_07_aggregate_inside_where_rejected(self):
        # Real SQL forbids aggregate functions inside WHERE.
        self.assert_invalid_sql("SELECT name FROM students WHERE COUNT(*) > 2;")

    def test_08_trailing_tokens_after_semicolon_rejected(self):
        self.assert_invalid_sql("SELECT * FROM users; SELECT * FROM orders;")

    def test_09_empty_query_rejected(self):
        self.assert_invalid_sql("")

    def test_10_unclosed_parenthesis_rejected(self):
        self.assert_invalid_sql("SELECT name FROM students WHERE (age > 18;")


if __name__ == "__main__":
    unittest.main()
