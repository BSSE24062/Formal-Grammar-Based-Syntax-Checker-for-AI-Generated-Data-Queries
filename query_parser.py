# from tokenizer import tokenize

class QuerySyntaxError(Exception):
    """Raised when the token stream does not match the SQL grammar."""


AGG_FUNC_TOKENS = {"AGG_FUNC", "COUNT", "SUM", "AVG", "MIN", "MAX"}
OP_TOKENS = {"OP", "=", ">", "<", ">=", "<=", "!="}
VALUE_TOKENS = {"NUMBER", "STRING"}


class QueryParser:

    # 'self' always refers to the current parser object itself so it can remember its own data
    def __init__(self, tokens):
        self.tokens = tokens  
        self.pos = 0          

    # Methods starting with '_' (like _current_token) are internal helpers used inside this class
    def _current_token(self):
        if self.pos < len(self.tokens):
            return self.tokens[self.pos]  
       

    def _token_pos(self, token):
        # Each token is expected to be (type, value, position) 3 items
        # This one-line if/else returns token[2] (position) if it exists, otherwise self.pos
        return token[2] if len(token) > 2 else self.pos

    def peek(self):
        """Return the type of the current token without consuming it."""
        return self._current_token()[0]

    def advance(self):
        """Consume and return the current token."""
        token = self._current_token()  # Grab the current token.
        self.pos += 1                  # move bookmark to the next token
        return token                   # Hand back the token we just consumed

    def expect(self, expected_type):
        """Consume the current token if it matches expected_type, else fail."""
        token = self._current_token()
        token_type = token[0]          # Item 0 is the type (like "FROM")
        # '!=' means "is not equal to".
        if token_type != expected_type:
            # 'raise' stops the parser and throws our QuerySyntaxError with a helpful message
            # f"..." is an "f-string": anything inside { } gets replaced with its value
            # {token[1]!r} prints the token's text value with quotes around it
            raise QuerySyntaxError(
                f"Expected '{expected_type}', got '{token_type}' "
                f"({token[1]!r}) at position {self._token_pos(token)}"
            )
        # If it matched, consume it and move to the next token
        return self.advance()

    def _expect_one_of(self, allowed_types, description):
        """Consume the current token if its type is in allowed_types."""
        token = self._current_token()
        # 'not in' checks if the token's type is missing from the allowed_types set
        if token[0] not in allowed_types:
            raise QuerySyntaxError(
                f"Expected {description}, got '{token[0]}' "
                f"({token[1]!r}) at position {self._token_pos(token)}"
            )
        return self.advance()

    # --- 1. CORE QUERY STRUCTURE ---

    def parse_query(self):
        """R1: Query -> SELECT SelectList FROM ID OptWhere OptGroupBy OptHaving OptOrderBy ;"""
        # We check each part of Rule R1 from left to right in exact order:
        self.expect("SELECT")          # Must start with the keyword SELECT
        self.parse_select_list()       # Followed by columns or '*' (defined in SelectList rule)
        self.expect("FROM")            # Must have the keyword FROM
        self.expect("ID")              # Followed by a table name (an ID token)
        self.parse_opt_where()         # Optional WHERE clause
        self.parse_opt_group_by()      # Optional GROUP BY clause
        self.parse_opt_having()        # Optional HAVING clause
        self.parse_opt_order_by()      # Optional ORDER BY clause
        self.expect(";")               # Must end with a semicolon ';'
        self.expect("EOF")             # Must be the end of input (rejects extra junk after ';')

   


if __name__ == "__main__":
    sample_queries = [
        # Valid 
        "SELECT name FROM students GROUP BY dept ASC;",
        "SELECT name FROM students WHERE age > 15;",
        "SELECT dept, COUNT(*) FROM students WHERE cgpa >= 3.0 GROUP BY dept HAVING COUNT(*) > 10 ORDER BY dept ASC;",
        "SELECT * FROM users;",
        "SELECT name, AVG(score) FROM grades WHERE (term = 'fall' AND year >= 2024) OR status != 'dropped' GROUP BY name ORDER BY AVG(score) DESC;",
        # Invalid
        "SELECT FROM students;",
        "SELECT name FROM students WHERE age > ;",
        "SELECT name FROM students GROUP dept;",
        "SELECT name FROM students",
    ]

    # A 'for' loop repeats the code below once for each 'sql' string in sample_queries
    for sql in sample_queries:
        # 'try / except' lets us attempt code that might raise an error without crashing the whole program
        try:
            # Uncomment these two lines once tokenizer.py and the rest of the parser methods are ready:
            # tokens = tokenize(sql)
            # is_valid, message = parse_tokens(tokens)
            is_valid, message = False, "Tokenizer and remaining parse_* rules not connected yet."
        except QuerySyntaxError as exc:
            # If QuerySyntaxError was raised inside 'try', we catch it here and save its message
            is_valid, message = False, str(exc)

        if is_valid:
            status = "VALID"
        else:
            status = "INVALID"

        print(f"[{status}] {sql}\n -> {message}")
