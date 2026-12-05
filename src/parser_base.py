class QuerySyntaxError(Exception):
    """Raised when the token stream does not match the SQL grammar."""


# token groups from sql grammar
# count is separate because count star works but sum avg min max with star are not allowed
MATH_AGG_TOKENS = {"SUM", "AVG", "MIN", "MAX"}
AGG_FUNC_TOKENS = {"AGG_FUNC", "COUNT"} | MATH_AGG_TOKENS  # combines both sets into one
OP_TOKENS = {"OP", "=", ">", "<", ">=", "<=", "!=", "<>"}   # includes <> which is standard sql not equal
VALUE_TOKENS = {"NUMBER", "STRING", "TRUE", "FALSE"}        # numbers strings and true false


class ParserBase:
    """Base token-reading helpers shared by all clause parsers."""

    def __init__(self, tokens):
        self.tokens = tokens  # the list of tokens we are checking
        self.pos = 0          # our current spot in the list starting from 0

    def _current_token(self):
        if self.pos < len(self.tokens):
            return self.tokens[self.pos]
        # if we hit the end return a fake eof token so it doesnt crash
        return ("EOF", "", self.pos)

    def _token_pos(self, token):
        # each token has 3 things type value and position
        # grab the position if its there otherwise just use self pos
        return token[2] if len(token) > 2 else self.pos

    def peek(self):
        """Return the type of the current token without consuming it."""
        return self._current_token()[0]

    def peek_value(self):
        """Return the text value of the current token without consuming it."""
        return self._current_token()[1]

    def advance(self):
        """Consume and return the current token."""
        token = self._current_token()  # grab the current token
        self.pos += 1                  # move to the next token
        return token                   # give back the token we just took

    def expect(self, expected_type):
        """Consume the current token if it matches expected_type, else fail."""
        token = self._current_token()
        token_type = token[0]          # item 0 is the token type like FROM
        # check if it doesnt match what we wanted
        if token_type != expected_type:
            # stop and throw our error showing what we wanted vs what we actually got
            # the f before the quotes lets us plug variables right inside the text
            raise QuerySyntaxError(
                f"Expected '{expected_type}', got '{token_type}' "
                f"({token[1]!r}) at position {self._token_pos(token)}"
            )
        # if it matched consume it and move on
        return self.advance()

    def _expect_one_of(self, allowed_types, description):
        """Consume the current token if its type is in allowed_types."""
        token = self._current_token()
        # check if the token type is missing from our allowed set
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
