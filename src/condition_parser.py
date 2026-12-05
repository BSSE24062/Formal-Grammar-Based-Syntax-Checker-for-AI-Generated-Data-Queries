from src.parser_base import AGG_FUNC_TOKENS, OP_TOKENS, VALUE_TOKENS


class ConditionParserMixin:
    """Parsing methods for WHERE, HAVING, condition precedence, Op, and Value."""

    # where clause no aggregates allowed here

    def parse_opt_where(self):
        """R17-R18: OptWhere -> WHERE WhereCondition | epsilon"""
        # where is optional so only run if the next word is where
        if self.peek() == "WHERE":
            self.expect("WHERE")
            self.parse_where_condition()

    def parse_where_condition(self):
        """R19-R20: WhereCondition -> WhereAndGroup OR WhereCondition | WhereAndGroup"""
        # uses our shared helper with where operand so no aggregates are allowed
        self._parse_or_condition(self.parse_where_operand)

    def parse_where_and_group(self):
        """R21-R22: WhereAndGroup -> WhereNotGroup AND WhereAndGroup | WhereNotGroup"""
        self._parse_and_group(self.parse_where_operand)

    def parse_where_not_group(self):
        """R23-R24: WhereNotGroup -> NOT WhereNotGroup | WhereSimple"""
        self._parse_not_group(self.parse_where_operand)

    def parse_where_simple(self):
        """R25-R26: WhereSimple -> WhereOperand WhereTail | ( WhereCondition )"""
        self._parse_simple_condition(self.parse_where_operand)

    def parse_where_tail(self):
        """R27-R28: WhereTail -> Op WhereOperand | IS OptNot NULL"""
        self._parse_condition_tail(self.parse_where_operand)

    def parse_where_operand(self):
        """R29: WhereOperand -> ID | Value"""
        # only column names or values allowed in where no count or sum stuff
        if self.peek() == "ID":
            self.expect("ID")
        else:
            self.parse_value()

    # having clause aggregates allowed here

    def parse_opt_having(self):
        """R35-R36: OptHaving -> HAVING HavingCondition | epsilon"""
        # having is optional so only run if we see having
        if self.peek() == "HAVING":
            self.expect("HAVING")
            self.parse_having_condition()

    def parse_having_condition(self):
        """R37-R38: HavingCondition -> HavingAndGroup OR HavingCondition | HavingAndGroup"""
        # same logic as where except we pass having operand so aggregates work
        self._parse_or_condition(self.parse_having_operand)

    def parse_having_and_group(self):
        """R39-R40: HavingAndGroup -> HavingNotGroup AND HavingAndGroup | HavingNotGroup"""
        self._parse_and_group(self.parse_having_operand)

    def parse_having_not_group(self):
        """R41-R42: HavingNotGroup -> NOT HavingNotGroup | HavingSimple"""
        self._parse_not_group(self.parse_having_operand)

    def parse_having_simple(self):
        """R43-R44: HavingSimple -> HavingOperand HavingTail | ( HavingCondition )"""
        self._parse_simple_condition(self.parse_having_operand)

    def parse_having_tail(self):
        """R45-R46: HavingTail -> Op HavingOperand | IS OptNot NULL"""
        self._parse_condition_tail(self.parse_having_operand)

    def parse_having_operand(self):
        """R47: HavingOperand -> ID | AggCall | Value"""
        # unlike where having lets you use aggregate functions like count
        if self.peek() in AGG_FUNC_TOKENS:
            self.parse_agg_call()
        elif self.peek() == "ID":
            self.expect("ID")
        else:
            self.parse_value()

    # shared helpers

    def _parse_or_condition(self, operand_fn):
        """Shared OR precedence layer used by both WHERE and HAVING."""
        # or is the weakest so we check tighter and groups on both sides
        self._parse_and_group(operand_fn)
        if self.peek() == "OR":
            self.expect("OR")
            self._parse_or_condition(operand_fn)

    def _parse_and_group(self, operand_fn):
        """Shared AND precedence layer (binds tighter than OR)."""
        self._parse_not_group(operand_fn)
        if self.peek() == "AND":
            self.expect("AND")
            self._parse_and_group(operand_fn)

    def _parse_not_group(self, operand_fn):
        """Shared NOT precedence layer (binds tighter than AND)."""
        if self.peek() == "NOT":
            self.expect("NOT")
            self._parse_not_group(operand_fn)
        else:
            self._parse_simple_condition(operand_fn)

    def _parse_simple_condition(self, operand_fn):
        """Shared comparison / parenthesized condition layer (highest precedence)."""
        # brackets wrap a whole condition and beat every other rule
        if self.peek() == "(":
            self.expect("(")
            self._parse_or_condition(operand_fn)
            self.expect(")")
            return
        # otherwise get the left side then the operator or is null part
        operand_fn()
        self._parse_condition_tail(operand_fn)

    def _parse_condition_tail(self, operand_fn):
        """Shared tail: 'IS [NOT] NULL' or 'Op Operand'."""
        if self.peek() == "IS":
            self.expect("IS")
            self.parse_opt_not()
            self.expect("NULL")
        else:
            self.parse_op()
            operand_fn()

    def parse_opt_not(self):
        """R57-R58: OptNot -> NOT | epsilon"""
        # used for is null vs is not null eat not if its there
        if self.peek() == "NOT":
            self.expect("NOT")

    def parse_op(self):
        """R59: Op -> = | > | < | >= | <= | != | <>"""
        self._expect_one_of(OP_TOKENS, "a comparison operator (=, >, <, >=, <=, !=, <>)")

    def parse_value(self):
        """R60: Value -> NUMBER | STRING | TRUE | FALSE"""
        self._expect_one_of(VALUE_TOKENS, "a value (NUMBER, STRING, TRUE, or FALSE)")
