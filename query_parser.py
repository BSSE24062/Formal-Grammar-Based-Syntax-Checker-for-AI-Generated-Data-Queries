# from tokenizer import tokenize

class QuerySyntaxError(Exception):
    """Raised when the token stream does not match the SQL grammar."""


# Sets of token types from our revised real-SQL grammar.
# COUNT is checked separately because COUNT(*) is valid, while SUM(*), AVG(*), MIN(*), MAX(*) are NOT.
MATH_AGG_TOKENS = {"SUM", "AVG", "MIN", "MAX"}
AGG_FUNC_TOKENS = {"AGG_FUNC", "COUNT"} | MATH_AGG_TOKENS  # '|' combines two sets together
OP_TOKENS = {"OP", "=", ">", "<", ">=", "<=", "!=", "<>"}   # Added '<>' (standard SQL not-equal)
VALUE_TOKENS = {"NUMBER", "STRING", "TRUE", "FALSE"}        # Added TRUE and FALSE boolean values


class QueryParser:

    def __init__(self, tokens):
        self.tokens = tokens  # The list of tokens we are checking
        self.pos = 0          

    def _current_token(self):
        # Make sure we haven't walked past the end of the token list.
        if self.pos < len(self.tokens):
            return self.tokens[self.pos]
        # If we are at the end, return a fake "EOF" (End Of File) token so the parser doesn't crash.
        return ("EOF", "", self.pos)

    def _token_pos(self, token):
        # Each token is expected to be (type, value, position) 3 items
        return token[2] if len(token) > 2 else self.pos

    def peek(self):
        """Return the type of the current token without consuming it."""
        return self._current_token()[0]

    def peek_value(self):
        """Return the text value of the current token without consuming it."""
        return self._current_token()[1]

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

    def _is_count(self):
        """Check if the next token is COUNT (works for both 'COUNT' and 'AGG_FUNC' token styles)."""
        if self.peek() == "COUNT":
            return True
        return self.peek() == "AGG_FUNC" and str(self.peek_value()).upper() == "COUNT"

    # --- 1. CORE QUERY STRUCTURE (DONE) ---

    def parse_query(self):
        """R1: Query -> SELECT OptDistinct SelectList FROM ID OptAlias OptWhere OptGroupBy OptHaving OptOrderBy OptSemicolon"""
        # Check each part of Rule R1 from left to right in exact order:
        self.expect("SELECT")          # Must start with SELECT
        self.parse_opt_distinct()      # Optional DISTINCT keyword (R2-R3)
        self.parse_select_list()       # '*' or list of columns/aggregates (R6-R7)
        self.expect("FROM")            # Must have FROM
        self.expect("ID")              # Table name
        self.parse_opt_alias()         # Optional table alias like "AS s" (R12-R13)
        self.parse_opt_where()         # Optional WHERE clause (TODO below)
        self.parse_opt_group_by()      # Optional GROUP BY clause (TODO below)
        self.parse_opt_having()        # Optional HAVING clause (TODO below)
        self.parse_opt_order_by()      # Optional ORDER BY clause (TODO below)
        self.parse_opt_semicolon()     # Optional trailing ';' (R4-R5)
        self.expect("EOF")             # Must be at the end of input (no leftover junk)

    def parse_opt_distinct(self):
        """R2-R3: OptDistinct -> DISTINCT | epsilon"""
        # If the next token is DISTINCT, consume it; otherwise do nothing (epsilon).
        if self.peek() == "DISTINCT":
            self.expect("DISTINCT")

    def parse_opt_semicolon(self):
        """R4-R5: OptSemicolon -> ; | epsilon"""
        # In real SQL, a trailing ';' is optional for single queries.
        if self.peek() == ";":
            self.expect(";")

    # --- 2. SELECT CLAUSE (DONE) ---

    def parse_select_list(self):
        """R6-R7: SelectList -> * | SelectItem MoreSelectItems"""
        # If we see '*', consume it and finish SelectList (R6).
        if self.peek() == "*":
            self.expect("*")
            return  
        # Otherwise, parse at least one SelectItem, then check for more after commas (R7).
        self.parse_select_item()
        self.parse_more_select_items()

    def parse_more_select_items(self):
        """R8-R9: MoreSelectItems -> , SelectItem MoreSelectItems | epsilon"""
        # If there is a comma, consume it, parse the next item, and repeat recursively.
        if self.peek() == ",":
            self.expect(",")
            self.parse_select_item()
            self.parse_more_select_items()

    def parse_select_item(self):
        """R10-R11: SelectItem -> ID OptAlias | AggCall OptAlias"""
        # If the next token is an aggregate function (COUNT, SUM, etc.), parse AggCall.
        if self.peek() in AGG_FUNC_TOKENS:
            self.parse_agg_call()
        else:
            # Otherwise it must be a plain column name (ID).
            self.expect("ID")
        # Both plain columns and aggregates can have an optional "AS alias_name".
        self.parse_opt_alias()

    def parse_opt_alias(self):
        """R12-R13: OptAlias -> AS ID | epsilon"""
        if self.peek() == "AS":
            self.expect("AS")
            self.expect("ID")

    def parse_agg_call(self):
        """R14-R15: AggCall -> COUNT ( CountArg ) | MathAggFunc ( OptDistinct ID )"""
        # Real SQL only allows '*' inside COUNT(*), NOT inside SUM/AVG/MIN/MAX.
        if self._is_count():
            self.advance()             # Consume COUNT
            self.expect("(")
            self.parse_count_arg()     # Allows '*', 'ID', or 'DISTINCT ID'
            self.expect(")")
        else:
            self.parse_math_agg_func() # SUM, AVG, MIN, or MAX
            self.expect("(")
            self.parse_opt_distinct()  # Optional DISTINCT, e.g., SUM(DISTINCT price)
            self.expect("ID")          # Must be a column name (no '*' allowed here!)
            self.expect(")")

    def parse_count_arg(self):
        """R16-R17: CountArg -> * | OptDistinct ID"""
        if self.peek() == "*":
            self.expect("*")
        else:
            self.parse_opt_distinct()
            self.expect("ID")

    def parse_math_agg_func(self):
        """R18: MathAggFunc -> SUM | AVG | MIN | MAX"""
        # Supports either individual token types ("SUM") or a generic "AGG_FUNC" token.
        self._expect_one_of(MATH_AGG_TOKENS | {"AGG_FUNC"}, "SUM, AVG, MIN, or MAX")

    # --- 3. WHERE CLAUSE (TODO: IN PROGRESS) ---

    def parse_opt_where(self):
        """R19-R20: OptWhere -> WHERE WhereCondition | epsilon"""
        # TODO: Implement WhereCondition, WhereAndGroup, WhereNotGroup, WhereSimple, WhereTail, WhereOperand.
        # Remember: real SQL does NOT allow aggregates like COUNT(*) inside WHERE!
        if self.peek() == "WHERE":
            raise NotImplementedError("WHERE clause parsing is not implemented yet.")

    # --- 4. GROUP BY CLAUSE (TODO: IN PROGRESS) ---

    def parse_opt_group_by(self):
        """R32-R33: OptGroupBy -> GROUP BY ColumnChain | epsilon"""
        # TODO: Expect 'GROUP', 'BY', then parse ColumnChain (ID MoreCols).
        if self.peek() == "GROUP":
            raise NotImplementedError("GROUP BY clause parsing is not implemented yet.")

    # --- 5. HAVING CLAUSE (TODO: IN PROGRESS) ---

    def parse_opt_having(self):
        """R37-R38: OptHaving -> HAVING HavingCondition | epsilon"""
        # TODO: Implement HavingCondition (similar to WHERE, but allows AggCall like COUNT(*)).
        if self.peek() == "HAVING":
            raise NotImplementedError("HAVING clause parsing is not implemented yet.")

    # --- 6. ORDER BY CLAUSE (TODO: IN PROGRESS) ---

    def parse_opt_order_by(self):
        """R50-R51: OptOrderBy -> ORDER BY OrderItem MoreOrderItems | epsilon"""
        # TODO: Expect 'ORDER', 'BY', then parse OrderItem (ID or AggCall + optional ASC/DESC).
        if self.peek() == "ORDER":
            raise NotImplementedError("ORDER BY clause parsing is not implemented yet.")


if __name__ == "__main__":
    sample_queries = [
        # Valid 
        "SELECT * FROM users;",
        "SELECT DISTINCT dept, COUNT(*) AS total FROM students AS s;",
        "SELECT name FROM students WHERE age > 15;",
        "SELECT dept, COUNT(*) FROM students WHERE cgpa >= 3.0 GROUP BY dept HAVING COUNT(*) > 10 ORDER BY dept ASC;",
        "SELECT name, AVG(score) FROM grades WHERE (term = 'fall' AND year >= 2024) OR status <> 'dropped' GROUP BY name ORDER BY AVG(score) DESC;",
        # Invalid 
        "SELECT FROM students;",
        "SELECT SUM(*) FROM students;",                  # '*' only allowed in COUNT(*)
        "SELECT name FROM students WHERE COUNT(*) > 2;", # aggregates not allowed in WHERE
        "SELECT name FROM students GROUP BY dept ASC;",  # ASC/DESC not allowed in GROUP BY
        "SELECT name FROM students GROUP dept;",         # missing BY
    ]

    for sql in sample_queries:
        try:
            # Uncomment these two lines once tokenizer.py and the rest of the parser methods are ready:
            # tokens = tokenize(sql)
            # parser = QueryParser(tokens)
            # parser.parse_query()
            # is_valid, message = True, "Valid SQL syntax."
            is_valid, message = False, "Waiting for tokenizer.py and remaining TODO clauses."
        except (QuerySyntaxError, NotImplementedError) as exc:
            # If QuerySyntaxError or NotImplementedError happens, catch it here and save its message.
            is_valid, message = False, str(exc)

        if is_valid:
            status = "VALID"
        else:
            status = "INVALID"

        print(f"[{status}] {sql}\n -> {message}")
