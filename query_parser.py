# Right now this line is commented out because tokenizer.py is not merged yet:
# from tokenizer import tokenize


class QuerySyntaxError(Exception):
    """Raised when the token stream does not match the SQL grammar."""


# Sets of token types from our finalized real-SQL grammar (diagrams/grammar.txt).
# COUNT is checked separately because COUNT(*) is valid, while SUM(*), AVG(*), MIN(*), MAX(*) are NOT.
MATH_AGG_TOKENS = {"SUM", "AVG", "MIN", "MAX"}
AGG_FUNC_TOKENS = {"AGG_FUNC", "COUNT"} | MATH_AGG_TOKENS  # '|' combines two sets together
OP_TOKENS = {"OP", "=", ">", "<", ">=", "<=", "!=", "<>"}   # '<>' is standard SQL not-equal
VALUE_TOKENS = {"NUMBER", "STRING", "TRUE", "FALSE"}        # Numbers, strings, and boolean literals


class QueryParser:
    """Recursive-descent parser for the revised 6-clause SQL subset grammar."""

    # 'self' always refers to the current parser object itself so it can remember its own data.
    def __init__(self, tokens):
        self.tokens = tokens  # The list of tokens we are checking
        self.pos = 0          # Our current bookmark/index in the list, starting at 0

    def _current_token(self):
        # Make sure we haven't walked past the end of the token list.
        if self.pos < len(self.tokens):
            return self.tokens[self.pos]
        # If we are at the end, return a fake "EOF" (End Of File) token so the parser doesn't crash.
        return ("EOF", "", self.pos)

    def _token_pos(self, token):
        # Each token is expected to be (type, value, position) -> 3 items.
        # Return token[2] (position) if it exists, otherwise fall back to self.pos.
        return token[2] if len(token) > 2 else self.pos

    def peek(self):
        """Return the type of the current token without consuming it."""
        return self._current_token()[0]

    def peek_value(self):
        """Return the text value of the current token without consuming it."""
        return self._current_token()[1]

    def advance(self):
        """Consume and return the current token."""
        token = self._current_token()  # Grab the current token
        self.pos += 1                  # Move bookmark to the next token
        return token                   # Hand back the token we just consumed

    def expect(self, expected_type):
        """Consume the current token if it matches expected_type, else fail."""
        token = self._current_token()
        token_type = token[0]          # Item 0 is the type (like "FROM")
        # '!=' means "is not equal to".
        if token_type != expected_type:
            # 'raise' stops the parser and throws our QuerySyntaxError with a helpful message.
            # f"..." is an "f-string": anything inside { } gets replaced with its value.
            # {token[1]!r} prints the token's text value with quotes around it.
            raise QuerySyntaxError(
                f"Expected '{expected_type}', got '{token_type}' "
                f"({token[1]!r}) at position {self._token_pos(token)}"
            )
        # If it matched, consume it and move to the next token.
        return self.advance()

    def _expect_one_of(self, allowed_types, description):
        """Consume the current token if its type is in allowed_types."""
        token = self._current_token()
        # 'not in' checks if the token's type is missing from the allowed_types set.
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
        """R1: Query -> SELECT OptDistinct SelectList FROM ID OptAlias OptWhere OptGroupBy OptHaving OptOrderBy ;"""
        # Check each part of Rule R1 from left to right in exact order:
        self.expect("SELECT")          # Must start with SELECT
        self.parse_opt_distinct()      # Optional DISTINCT keyword (R2-R3)
        self.parse_select_list()       # '*' or list of columns/aggregates (R4-R5)
        self.expect("FROM")            # Must have FROM
        self.expect("ID")              # Table name
        self.parse_opt_alias()         # Optional table alias like "AS s" (R10-R11)
        self.parse_opt_where()         # Optional WHERE clause (DONE below)
        self.parse_opt_group_by()      # Optional GROUP BY clause (DONE below)
        self.parse_opt_having()        # Optional HAVING clause (TODO below)
        self.parse_opt_order_by()      # Optional ORDER BY clause (TODO below)
        self.expect(";")               # Compulsory trailing ';' at the end of the SQL query
        self.expect("EOF")             # Must be at the end of input (no leftover junk after ';')

    def parse_opt_distinct(self):
        """R2-R3: OptDistinct -> DISTINCT | epsilon"""
        # If the next token is DISTINCT, consume it; otherwise do nothing (epsilon).
        if self.peek() == "DISTINCT":
            self.expect("DISTINCT")

    # --- 2. SELECT CLAUSE (DONE) ---

    def parse_select_list(self):
        """R4-R5: SelectList -> * | SelectItem MoreSelectItems"""
        # If we see '*', consume it and finish SelectList (R4).
        if self.peek() == "*":
            self.expect("*")
            return
        # Otherwise, parse at least one SelectItem, then check for more after commas (R5).
        self.parse_select_item()
        self.parse_more_select_items()

    def parse_more_select_items(self):
        """R6-R7: MoreSelectItems -> , SelectItem MoreSelectItems | epsilon"""
        # If there is a comma, consume it, parse the next item, and repeat recursively.
        if self.peek() == ",":
            self.expect(",")
            self.parse_select_item()
            self.parse_more_select_items()

    def parse_select_item(self):
        """R8-R9: SelectItem -> ID OptAlias | AggCall OptAlias"""
        # If the next token is an aggregate function (COUNT, SUM, etc.), parse AggCall.
        if self.peek() in AGG_FUNC_TOKENS:
            self.parse_agg_call()
        else:
            # Otherwise it must be a plain column name (ID).
            self.expect("ID")
        # Both plain columns and aggregates can have an optional "AS alias_name".
        self.parse_opt_alias()

    def parse_opt_alias(self):
        """R10-R11: OptAlias -> AS ID | epsilon"""
        if self.peek() == "AS":
            self.expect("AS")
            self.expect("ID")

    def parse_agg_call(self):
        """R12-R13: AggCall -> COUNT ( CountArg ) | MathAggFunc ( OptDistinct ID )"""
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
        """R14-R15: CountArg -> * | OptDistinct ID"""
        if self.peek() == "*":
            self.expect("*")
        else:
            self.parse_opt_distinct()
            self.expect("ID")

    def parse_math_agg_func(self):
        """R16: MathAggFunc -> SUM | AVG | MIN | MAX"""
        # Supports either individual token types ("SUM") or a generic "AGG_FUNC" token.
        self._expect_one_of(MATH_AGG_TOKENS | {"AGG_FUNC"}, "SUM, AVG, MIN, or MAX")

    # --- 3. WHERE CLAUSE (DONE - No Aggregates Allowed) ---

    def parse_opt_where(self):
        """R17-R18: OptWhere -> WHERE WhereCondition | epsilon"""
        # WHERE is optional: only parse a condition if the next token is 'WHERE'.
        if self.peek() == "WHERE":
            self.expect("WHERE")
            self.parse_where_condition()

    def parse_where_condition(self):
        """R19-R20: WhereCondition -> WhereAndGroup OR WhereCondition | WhereAndGroup"""
        # OR has the lowest precedence, so we parse tighter AND groups on both sides of OR.
        self.parse_where_and_group()
        if self.peek() == "OR":
            self.expect("OR")
            # Call this function again (recursion) to handle chained ORs like: a = 1 OR b = 2 OR c = 3.
            self.parse_where_condition()

    def parse_where_and_group(self):
        """R21-R22: WhereAndGroup -> WhereNotGroup AND WhereAndGroup | WhereNotGroup"""
        # AND binds tighter than OR, and NOT binds tighter than AND.
        self.parse_where_not_group()
        if self.peek() == "AND":
            self.expect("AND")
            # Call this function again (recursion) to handle chained ANDs.
            self.parse_where_and_group()

    def parse_where_not_group(self):
        """R23-R24: WhereNotGroup -> NOT WhereNotGroup | WhereSimple"""
        # NOT can appear before a condition (even repeated, like NOT NOT a = 1).
        if self.peek() == "NOT":
            self.expect("NOT")
            self.parse_where_not_group()
        else:
            # Otherwise, parse a single comparison or a parenthesized '( ... )' condition.
            self.parse_where_simple()

    def parse_where_simple(self):
        """R25-R26: WhereSimple -> WhereOperand WhereTail | ( WhereCondition )"""
        # Parentheses '(' ... ')' have the highest precedence and can wrap any full condition.
        if self.peek() == "(":
            self.expect("(")
            self.parse_where_condition()
            self.expect(")")
            return
        # Otherwise, it's a comparison like 'age >= 15' or a null check like 'email IS NOT NULL'.
        self.parse_where_operand()
        self.parse_where_tail()

    def parse_where_tail(self):
        """R27-R28: WhereTail -> Op WhereOperand | IS OptNot NULL"""
        # If we see 'IS', it must be 'IS NULL' or 'IS NOT NULL'.
        if self.peek() == "IS":
            self.expect("IS")
            self.parse_opt_not()
            self.expect("NULL")
        else:
            # Otherwise, it must be an operator (=, >, <, >=, <=, !=, <>) followed by another operand.
            self.parse_op()
            self.parse_where_operand()

    def parse_where_operand(self):
        """R29: WhereOperand -> ID | Value"""
        # Notice we only allow column names (ID) or literal values here—NO aggregates like COUNT(*)!
        if self.peek() == "ID":
            self.expect("ID")
        else:
            self.parse_value()

    # --- 4. GROUP BY CLAUSE (DONE) ---

    def parse_opt_group_by(self):
        """R30-R31: OptGroupBy -> GROUP BY ColumnChain | epsilon"""
        # GROUP BY is optional: only run it if the next token is 'GROUP'.
        if self.peek() == "GROUP":
            self.expect("GROUP")       # First keyword must be GROUP
            self.expect("BY")          # Immediately followed by BY
            self.parse_column_chain()  # Then one or more column names (like dept, year)

    def parse_column_chain(self):
        """R32: ColumnChain -> ID MoreCols"""
        # Every GROUP BY must have at least one column name (ID).
        self.expect("ID")
        # Then check if there are more columns separated by commas.
        self.parse_more_cols()

    def parse_more_cols(self):
        """R33-R34: MoreCols -> , ID MoreCols | epsilon"""
        # If the next token is a comma ',', consume it and expect another column name.
        if self.peek() == ",":
            self.expect(",")
            self.expect("ID")
            # Call this function again (recursion) to handle more cols
            self.parse_more_cols()
        # If there is no comma, do nothing and return to parse_query.

    # --- 5. HAVING CLAUSE (TODO: IN PROGRESS) ---

    def parse_opt_having(self):
        """R35-R36: OptHaving -> HAVING HavingCondition | epsilon"""
        # TODO: Implement HavingCondition (R37-R47): similar to WHERE, but allows AggCall like COUNT(*).
        if self.peek() == "HAVING":
            raise NotImplementedError("HAVING clause parsing is not implemented yet.")

    # --- 6. ORDER BY CLAUSE (TODO: IN PROGRESS) ---

    def parse_opt_order_by(self):
        """R48-R49: OptOrderBy -> ORDER BY OrderItem MoreOrderItems | epsilon"""
        # TODO: Implement OrderItem (R50-R56): ID or AggCall followed by optional ASC/DESC.
        if self.peek() == "ORDER":
            raise NotImplementedError("ORDER BY clause parsing is not implemented yet.")

    # --- SHARED HELPERS (DONE) ---

    def parse_opt_not(self):
        """R57-R58: OptNot -> NOT | epsilon"""
        # Used by 'IS NULL' vs 'IS NOT NULL': consume NOT if present, otherwise do nothing.
        if self.peek() == "NOT":
            self.expect("NOT")

    def parse_op(self):
        """R59: Op -> = | > | < | >= | <= | != | <>"""
        self._expect_one_of(OP_TOKENS, "a comparison operator (=, >, <, >=, <=, !=, <>)")

    def parse_value(self):
        """R60: Value -> NUMBER | STRING | TRUE | FALSE"""
        self._expect_one_of(VALUE_TOKENS, "a value (NUMBER, STRING, TRUE, or FALSE)")


if __name__ == "__main__":
    sample_queries = [
        # Valid 
        "SELECT * FROM users;",
        "SELECT DISTINCT dept, COUNT(*) AS total FROM students AS s GROUP BY dept;",
        "SELECT name FROM students WHERE age > 15;",
        "SELECT dept, COUNT(*) FROM students WHERE cgpa >= 3.0 GROUP BY dept HAVING COUNT(*) > 10 ORDER BY dept ASC;",
        "SELECT name, AVG(score) FROM grades WHERE (term = 'fall' AND year >= 2024) OR status <> 'dropped' GROUP BY name ORDER BY AVG(score) DESC;",
        # Invalid 
        "SELECT FROM students;",
        "SELECT SUM(*) FROM students;",                  # '*' only allowed in COUNT(*)
        "SELECT name FROM students WHERE COUNT(*) > 2;", # aggregates not allowed in WHERE
        "SELECT name FROM students GROUP BY dept ASC;",  # ASC/DESC not allowed in GROUP BY
        "SELECT name FROM students GROUP dept;",         # missing BY
        "SELECT name FROM students",                     # missing compulsory ';'
    ]

    for sql in sample_queries:
        try:
            # Uncomment these lines once tokenizer.py and the remaining TODO clauses are ready:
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
