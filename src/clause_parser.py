from src.parser_base import AGG_FUNC_TOKENS


class ClauseParserMixin:
    """Parsing methods for GROUP BY (R30-R34) and ORDER BY (R48-R56)."""

    # group by clause

    def parse_opt_group_by(self):
        """R30-R31: OptGroupBy -> GROUP BY ColumnChain | epsilon"""
        # group by is optional so only check it if we see group
        if self.peek() == "GROUP":
            self.expect("GROUP")       # first word must be group
            self.expect("BY")          # right after must be by
            self.parse_column_chain()  # then one or more column names

    def parse_column_chain(self):
        """R32: ColumnChain -> ID MoreCols"""
        # group by needs at least one column name
        self.expect("ID")
        # check if there are more columns after commas
        self.parse_more_cols()

    def parse_more_cols(self):
        """R33-R34: MoreCols -> , ID MoreCols | epsilon"""
        # if we see a comma eat it and get the next column name
        if self.peek() == ",":
            self.expect(",")
            self.expect("ID")
            # call itself again to handle more columns
            self.parse_more_cols()
        # if no comma just stop and go back

    # order by clause

    def parse_opt_order_by(self):
        """R48-R49: OptOrderBy -> ORDER BY OrderItem MoreOrderItems | epsilon"""
        # order by is optional so only run if we see order
        if self.peek() == "ORDER":
            self.expect("ORDER")
            self.expect("BY")
            self.parse_order_item()
            self.parse_more_order_items()

    def parse_order_item(self):
        """R50: OrderItem -> OrderOperand OptDirection"""
        # each sort item is a column or aggregate and maybe asc or desc
        self.parse_order_operand()
        self.parse_opt_direction()

    def parse_more_order_items(self):
        """R51-R52: MoreOrderItems -> , OrderItem MoreOrderItems | epsilon"""
        # if theres a comma get the next sort item and keep looping recursively
        if self.peek() == ",":
            self.expect(",")
            self.parse_order_item()
            self.parse_more_order_items()

    def parse_order_operand(self):
        """R53: OrderOperand -> ID | AggCall"""
        # you can sort by a column name or an aggregate like avg score
        if self.peek() in AGG_FUNC_TOKENS:
            self.parse_agg_call()
        else:
            self.expect("ID")

    def parse_opt_direction(self):
        """R54-R56: OptDirection -> ASC | DESC | epsilon"""
        # asc or desc is optional if neither is there just skip
        if self.peek() == "ASC":
            self.expect("ASC")
        elif self.peek() == "DESC":
            self.expect("DESC")
