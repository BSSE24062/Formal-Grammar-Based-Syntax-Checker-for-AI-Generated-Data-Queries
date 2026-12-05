from src.parser_base import AGG_FUNC_TOKENS, MATH_AGG_TOKENS


class SelectParserMixin:
    """Parsing methods for SELECT, DISTINCT, aliases, and aggregate calls (R2-R16)."""

    def parse_opt_distinct(self):
        """R2-R3: OptDistinct -> DISTINCT | epsilon"""
        # if distinct is there eat it otherwise just skip
        if self.peek() == "DISTINCT":
            self.expect("DISTINCT")

    def parse_select_list(self):
        """R4-R5: SelectList -> * | SelectItem MoreSelectItems"""
        # if we see a star eat it and we are done with select list
        if self.peek() == "*":
            self.expect("*")
            return
        # otherwise get at least one item and check if theres more after commas
        self.parse_select_item()
        self.parse_more_select_items()

    def parse_more_select_items(self):
        """R6-R7: MoreSelectItems -> , SelectItem MoreSelectItems | epsilon"""
        # if theres a comma eat it parse the next item and keep going
        if self.peek() == ",":
            self.expect(",")
            self.parse_select_item()
            self.parse_more_select_items()

    def parse_select_item(self):
        """R8-R9: SelectItem -> ID OptAlias | AggCall OptAlias"""
        # if the next thing is an aggregate function handle that
        if self.peek() in AGG_FUNC_TOKENS:
            self.parse_agg_call()
        else:
            # otherwise it has to be a normal column name
            self.expect("ID")
        # either way it can have an optional alias at the end
        self.parse_opt_alias()

    def parse_opt_alias(self):
        """R10-R11: OptAlias -> AS ID | epsilon"""
        if self.peek() == "AS":
            self.expect("AS")
            self.expect("ID")

    def parse_agg_call(self):
        """R12-R13: AggCall -> COUNT ( CountArg ) | MathAggFunc ( OptDistinct ID )"""
        # real sql only lets you put star inside count not inside sum avg min or max
        if self._is_count():
            self.advance()             # eat count
            self.expect("(")
            self.parse_count_arg()     # can be star or column or distinct column
            self.expect(")")
        else:
            self.parse_math_agg_func() # sum avg min or max
            self.expect("(")
            self.parse_opt_distinct()  # maybe distinct like sum distinct price
            self.expect("ID")          # must be a column name no star allowed here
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
        # works whether tokenizer gives SUM or generic AGG_FUNC
        self._expect_one_of(MATH_AGG_TOKENS | {"AGG_FUNC"}, "SUM, AVG, MIN, or MAX")
