"""Explicit Deterministic Finite Automaton (DFA) SQL Tokenizer.

Implements a finite-state lexical analyzer for the 6-clause SQL SELECT subset.
Produces (token_type, lexeme, start_position) tuples ending with EOF, matching
the token contract expected by src.query_parser.QueryParser.
"""

from enum import Enum, auto
import os
import sys

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from src.parser_base import QuerySyntaxError


class DFAState(Enum):
    """Finite set of states Q for the SQL lexical DFA."""

    START = auto()
    IN_IDENT = auto()
    IN_MINUS = auto()
    IN_INT = auto()
    IN_DOT = auto()
    IN_FLOAT = auto()
    IN_STRING = auto()
    IN_LT = auto()
    IN_GT = auto()
    IN_BANG = auto()
    IN_EQ = auto()
    IN_SYMBOL = auto()


# Reserved SQL keywords supported by the grammar (case-insensitive).
KEYWORDS = frozenset({
    "SELECT", "DISTINCT", "FROM", "AS", "WHERE", "GROUP", "BY",
    "HAVING", "ORDER", "ASC", "DESC", "AND", "OR", "NOT",
    "IS", "NULL", "TRUE", "FALSE",
    "COUNT", "SUM", "AVG", "MIN", "MAX",
})

SINGLE_CHAR_SYMBOLS = frozenset({"*", ",", ";", "(", ")"})

# Accepting states: maps a DFA state to whether lookahead should be re-consumed
# or whether the token finishes on the transition into that state.
LOOKAHEAD_ACCEPT_STATES = {
    DFAState.IN_IDENT: "ID_OR_KEYWORD",
    DFAState.IN_INT: "NUMBER",
    DFAState.IN_FLOAT: "NUMBER",
    DFAState.IN_LT: "OP",
    DFAState.IN_GT: "OP",
}

IMMEDIATE_ACCEPT_STATES = {
    DFAState.IN_EQ: "OP",
    DFAState.IN_SYMBOL: "SYMBOL",
}


def classify_char(ch):
    """Map an input character to its DFA alphabet class."""
    if ch is None:
        return "EOF"
    if ch.isspace():
        return "SPACE"
    if ch.isalpha() or ch == "_":
        return "ALPHA"
    if ch.isdigit():
        return "DIGIT"
    if ch == ".":
        return "DOT"
    if ch == "-":
        return "MINUS"
    if ch == "'":
        return "QUOTE"
    if ch == "<":
        return "LT"
    if ch == ">":
        return "GT"
    if ch == "!":
        return "BANG"
    if ch == "=":
        return "EQ"
    if ch in SINGLE_CHAR_SYMBOLS:
        return "SYMBOL"
    return "OTHER"


# Explicit DFA transition table: delta(state, char_class) -> next_state.
# Missing (state, char_class) pairs indicate either lookahead token acceptance
# (when state is in LOOKAHEAD_ACCEPT_STATES) or a lexical error.
TRANSITIONS = {
    # From START state
    (DFAState.START, "SPACE"): DFAState.START,
    (DFAState.START, "ALPHA"): DFAState.IN_IDENT,
    (DFAState.START, "MINUS"): DFAState.IN_MINUS,
    (DFAState.START, "DIGIT"): DFAState.IN_INT,
    (DFAState.START, "QUOTE"): DFAState.IN_STRING,
    (DFAState.START, "LT"): DFAState.IN_LT,
    (DFAState.START, "GT"): DFAState.IN_GT,
    (DFAState.START, "BANG"): DFAState.IN_BANG,
    (DFAState.START, "EQ"): DFAState.IN_EQ,
    (DFAState.START, "SYMBOL"): DFAState.IN_SYMBOL,

    # Identifiers and keywords: [A-Za-z_][A-Za-z0-9_]*
    (DFAState.IN_IDENT, "ALPHA"): DFAState.IN_IDENT,
    (DFAState.IN_IDENT, "DIGIT"): DFAState.IN_IDENT,

    # Numbers: -?[0-9]+(.[0-9]+)?
    (DFAState.IN_MINUS, "DIGIT"): DFAState.IN_INT,
    (DFAState.IN_INT, "DIGIT"): DFAState.IN_INT,
    (DFAState.IN_INT, "DOT"): DFAState.IN_DOT,
    (DFAState.IN_DOT, "DIGIT"): DFAState.IN_FLOAT,
    (DFAState.IN_FLOAT, "DIGIT"): DFAState.IN_FLOAT,
}


class DFATokenizer:
    """Deterministic Finite Automaton lexer for SQL SELECT queries."""

    def tokenize(self, query, record_trace=False):
        """Tokenize a SQL string using explicit DFA state transitions.

        Args:
            query: Raw SQL query string.
            record_trace: When True, also record DFA state transition steps.

        Returns:
            If record_trace is False: list of (token_type, lexeme, start_pos).
            If record_trace is True: (tokens, trace_steps).

        Raises:
            QuerySyntaxError: On non-string input, invalid characters, malformed
                numbers (e.g. trailing dot), or unterminated string literals.
        """
        if not isinstance(query, str):
            raise QuerySyntaxError("Query input must be a string.")

        tokens = []
        trace = []
        state = DFAState.START
        token_start = 0
        pos = 0
        length = len(query)

        while pos <= length:
            ch = query[pos] if pos < length else None
            char_class = classify_char(ch)

            # String literals accept any non-quote character until closing quote.
            if state == DFAState.IN_STRING:
                if char_class == "EOF":
                    raise QuerySyntaxError(
                        f"Unterminated string literal starting at position {token_start}"
                    )
                if char_class == "QUOTE":
                    lexeme = query[token_start:pos + 1]
                    tokens.append(("STRING", lexeme, token_start))
                    if record_trace:
                        trace.append((token_start, lexeme, "STRING", "IN_STRING -> ACCEPT"))
                    state = DFAState.START
                pos += 1
                continue

            # Two-character operator completions from <, >, !
            if state == DFAState.IN_LT and char_class in ("EQ", "GT"):
                lexeme = query[token_start:pos + 1]
                tokens.append(("OP", lexeme, token_start))
                if record_trace:
                    trace.append((token_start, lexeme, "OP", f"IN_LT --({char_class})--> ACCEPT"))
                state = DFAState.START
                pos += 1
                continue

            if state == DFAState.IN_GT and char_class == "EQ":
                lexeme = query[token_start:pos + 1]
                tokens.append(("OP", lexeme, token_start))
                if record_trace:
                    trace.append((token_start, lexeme, "OP", "IN_GT --(EQ)--> ACCEPT"))
                state = DFAState.START
                pos += 1
                continue

            if state == DFAState.IN_BANG:
                if char_class == "EQ":
                    lexeme = query[token_start:pos + 1]
                    tokens.append(("OP", lexeme, token_start))
                    if record_trace:
                        trace.append((token_start, lexeme, "OP", "IN_BANG --(EQ)--> ACCEPT"))
                    state = DFAState.START
                    pos += 1
                    continue
                raise QuerySyntaxError(
                    f"Unexpected character '!' at position {token_start}"
                )

            next_state = TRANSITIONS.get((state, char_class))

            if next_state is not None:
                if state == DFAState.START and next_state != DFAState.START:
                    token_start = pos

                if next_state in IMMEDIATE_ACCEPT_STATES:
                    lexeme = query[token_start:pos + 1]
                    kind = IMMEDIATE_ACCEPT_STATES[next_state]
                    tok_type = lexeme if kind == "SYMBOL" else kind
                    tokens.append((tok_type, lexeme, token_start))
                    if record_trace:
                        trace.append((token_start, lexeme, tok_type, f"START --({char_class})--> {next_state.name}"))
                    state = DFAState.START
                else:
                    state = next_state

                pos += 1
                continue

            # No transition from current state on char_class:
            if state == DFAState.START:
                if char_class == "EOF":
                    break
                raise QuerySyntaxError(
                    f"Unexpected character {ch!r} at position {pos}"
                )

            if state in LOOKAHEAD_ACCEPT_STATES:
                lexeme = query[token_start:pos]
                kind = LOOKAHEAD_ACCEPT_STATES[state]
                if kind == "ID_OR_KEYWORD":
                    upper = lexeme.upper()
                    tok_type = upper if upper in KEYWORDS else "ID"
                else:
                    tok_type = kind

                tokens.append((tok_type, lexeme, token_start))
                if record_trace:
                    trace.append((token_start, lexeme, tok_type, f"{state.name} --(lookahead {char_class})--> ACCEPT"))
                state = DFAState.START
                # Do not advance pos; re-evaluate current char from START.
                continue

            if state == DFAState.IN_MINUS:
                raise QuerySyntaxError(
                    f"Unexpected character '-' at position {token_start}"
                )

            if state == DFAState.IN_DOT:
                raise QuerySyntaxError(
                    f"Malformed number literal starting at position {token_start}"
                )

            raise QuerySyntaxError(
                f"Unexpected character {ch!r} at position {pos}"
            )

        tokens.append(("EOF", "", length))
        if record_trace:
            return tokens, trace
        return tokens


_DEFAULT_TOKENIZER = DFATokenizer()


def tokenize(query):
    """Tokenize a SQL query into [(token_type, value, start_pos), ..., ('EOF', '', len)]."""
    return _DEFAULT_TOKENIZER.tokenize(query)


def tokenize_with_trace(query):
    """Tokenize a SQL query and return both tokens and DFA transition trace steps."""
    return _DEFAULT_TOKENIZER.tokenize(query, record_trace=True)
