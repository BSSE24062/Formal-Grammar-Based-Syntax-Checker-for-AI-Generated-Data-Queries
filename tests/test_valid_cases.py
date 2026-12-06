"""
10 valid SQL test cases covering all 6 core clauses (SELECT, FROM, WHERE, GROUP BY, HAVING, ORDER BY).

Run with:
    python -m unittest discover tests
"""

import os
import sys
import unittest

# Add the main project folder to Python's import path so this file can find query_parser.py
# whether you run it from the root folder or directly inside tests/.
ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from src.query_parser import QueryParser

# Use the real tokenizer once tokenizer.py is merged; until then use test_parser.sample_tokenize.
try:
    from src.tokenizer import tokenize
except ImportError:
    from test_parser import sample_tokenize as tokenize


class TestValidQueries(unittest.TestCase):
    """Tests that valid 6-clause SQL SELECT queries are accepted without raising QuerySyntaxError."""

    def assert_valid_sql(self, sql):
        """Helper method: tokenize and parse 'sql'. Passes if no exception is raised."""
        tokens = tokenize(sql)
        parser = QueryParser(tokens)
        parser.parse_query()

    def test_01_select_star(self):
        self.assert_valid_sql("SELECT * FROM users;")

    def test_02_select_multiple_columns(self):
        self.assert_valid_sql("SELECT name, age, dept FROM students;")

    def test_03_select_distinct_and_aliases(self):
        self.assert_valid_sql("SELECT DISTINCT dept AS department FROM students AS s;")

    def test_04_all_aggregate_functions(self):
        self.assert_valid_sql(
            "SELECT COUNT(*), COUNT(DISTINCT dept), SUM(credits), AVG(cgpa), MIN(age), MAX(score) FROM students;"
        )

    def test_05_where_comparisons_and_null(self):
        self.assert_valid_sql(
            "SELECT name FROM students WHERE cgpa >= 3.0 AND email IS NOT NULL AND active = TRUE;"
        )

    def test_06_where_or_and_not_precedence(self):
        self.assert_valid_sql(
            "SELECT name FROM orders WHERE status = 'paid' OR NOT cancelled = TRUE AND amount > 100;"
        )

    def test_07_group_by_multiple_columns(self):
        self.assert_valid_sql("SELECT dept, year, COUNT(*) AS total FROM students GROUP BY dept, year;")

    def test_08_having_with_aggregates(self):
        self.assert_valid_sql(
            "SELECT dept, AVG(cgpa) FROM students GROUP BY dept HAVING COUNT(*) >= 5 AND AVG(cgpa) > 3.0;"
        )

    def test_09_order_by_multiple_items(self):
        self.assert_valid_sql(
            "SELECT dept, COUNT(*) AS total FROM students GROUP BY dept ORDER BY COUNT(*) DESC, dept ASC;"
        )

    def test_10_all_six_clauses_combined(self):
        self.assert_valid_sql(
            "SELECT DISTINCT dept, COUNT(*) AS total FROM students AS s "
            "WHERE cgpa >= 2.5 AND status <> 'dropped' "
            "GROUP BY dept HAVING COUNT(*) > 10 ORDER BY total DESC;"
        )


if __name__ == "__main__":
    unittest.main()
