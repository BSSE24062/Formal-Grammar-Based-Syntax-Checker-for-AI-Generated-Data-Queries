"""
10 invalid SQL test cases that must be rejected with QuerySyntaxError.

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


class TestInvalidQueries(unittest.TestCase):
    """Tests that syntax errors and unsupported SQL commands are rejected."""

    def assert_invalid_sql(self, sql):
        """Helper method: fails the test if QuerySyntaxError is NOT raised."""
        with self.assertRaises(QuerySyntaxError):
            tokens = tokenize(sql)
            parser = QueryParser(tokens)
            parser.parse_query()

    def test_01_missing_select_list(self):
        self.assert_invalid_sql("SELECT FROM students;")

    def test_02_missing_from_keyword(self):
        self.assert_invalid_sql("SELECT name students;")

    def test_03_missing_table_name(self):
        self.assert_invalid_sql("SELECT name FROM ;")

    def test_04_missing_compulsory_semicolon(self):
        self.assert_invalid_sql("SELECT * FROM users")

    def test_05_unsupported_join(self):
        self.assert_invalid_sql("SELECT * FROM students JOIN grades;")

    def test_06_unsupported_insert(self):
        self.assert_invalid_sql("INSERT INTO students VALUES ('Ali', 20);")

    def test_07_group_without_by(self):
        self.assert_invalid_sql("SELECT dept, COUNT(*) FROM students GROUP dept;")

    def test_08_order_without_by(self):
        self.assert_invalid_sql("SELECT name FROM students ORDER age DESC;")

    def test_09_group_by_with_asc(self):
        # ASC/DESC is only valid in ORDER BY, never in GROUP BY.
        self.assert_invalid_sql("SELECT dept FROM students GROUP BY dept ASC;")

    def test_10_where_incomplete_comparison(self):
        self.assert_invalid_sql("SELECT name FROM students WHERE age > ;")


if __name__ == "__main__":
    unittest.main()
