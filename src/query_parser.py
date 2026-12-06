import os
import sys

# make sure imports work even if someone runs python src query_parser directly
ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

# commented out for now because we dont have the tokenizer file yet
# from src.tokenizer import tokenize

from src.clause_parser import ClauseParserMixin
from src.condition_parser import ConditionParserMixin
from src.parser_base import ParserBase, QuerySyntaxError
from src.select_parser import SelectParserMixin


# combines all the smaller parser parts into one QueryParser class
class QueryParser(SelectParserMixin, ConditionParserMixin, ClauseParserMixin, ParserBase):
    """Recursive-descent parser for the revised 6-clause SQL subset grammar."""

    def parse_query(self):
        """R1: Query -> SELECT OptDistinct SelectList FROM ID OptAlias OptWhere OptGroupBy OptHaving OptOrderBy ;"""
        # check every piece of a query from left to right in order
        self.expect("SELECT")          # must start with select
        self.parse_opt_distinct()      # maybe distinct
        self.parse_select_list()       # star or list of columns and aggregates
        self.expect("FROM")            # must have from
        self.expect("ID")              # table name
        self.parse_opt_alias()         # maybe an alias like as s
        self.parse_opt_where()         # maybe where
        self.parse_opt_group_by()      # maybe group by
        self.parse_opt_having()        # maybe having
        self.parse_opt_order_by()      # maybe order by
        self.expect(";")               # has to end with a semicolon
        self.expect("EOF")             # nothing should be left after the semicolon


def parse_tokens(tokens):
    """Validate a token list against the grammar.

    Returns (True, "Valid SQL syntax.") or (False, error_message).
    """
    parser = QueryParser(tokens)
    try:
        parser.parse_query()
        return True, "Valid SQL syntax."
    except QuerySyntaxError as exc:
        return False, str(exc)


if __name__ == "__main__":
    sample_queries = [
        # valid
        "SELECT * FROM users;",
        "SELECT DISTINCT dept, COUNT(*) AS total FROM students AS s GROUP BY dept;",
        "SELECT name FROM students WHERE age > 15;",
        "SELECT dept, COUNT(*) FROM students WHERE cgpa >= 3.0 GROUP BY dept HAVING COUNT(*) > 10 ORDER BY dept ASC;",
        "SELECT name, AVG(score) FROM grades WHERE (term = 'fall' AND year >= 2024) OR status <> 'dropped' GROUP BY name ORDER BY AVG(score) DESC;",
        # invalid
        "SELECT FROM students;",
        "SELECT SUM(*) FROM students;",                  # star only works inside count
        "SELECT name FROM students WHERE COUNT(*) > 2;", # no aggregates in where
        "SELECT name FROM students GROUP BY dept ASC;",  # no asc or desc in group by
        "SELECT name FROM students GROUP dept;",         # forgot by after group
        "SELECT name FROM students",                     # forgot semicolon at the end
    ]

    for sql in sample_queries:
        try:
            # uncomment these two lines once tokenizer is ready
            # tokens = tokenize(sql)
            # is_valid, message = parse_tokens(tokens)
            is_valid, message = False, "Waiting for tokenizer.py (run python test_parser.py to test now)."
        except QuerySyntaxError as exc:
            # if there is a syntax error catch it and grab the message
            is_valid, message = False, str(exc)

        if is_valid:
            status = "VALID"
        else:
            status = "INVALID"

        print(f"[{status}] {sql}\n -> {message}")
