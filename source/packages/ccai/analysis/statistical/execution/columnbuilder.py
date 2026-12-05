"""
    .. module:: columnbuilder
        :synopsis: The :class:`ColumnBuilder` -- turns a list of row dicts
                   into a ``{name: ndarray}`` column dictionary.

    .. moduleauthor:: Code Craft AI LLC
"""

__author__ = "Code Craft AI LLC"
__copyright__ = "Copyright 2026, Code Craft AI LLC"


import numpy as np
from typing import Any

from ccai.analysis.statistical.missing.missingfactory import MISSING


class ColumnBuilder:
    """
        Build a column-oriented view of a list of row dicts.
    """

    @classmethod
    def build(cls, rows: list[dict]) -> dict:
        """
            Build the ``{name: ndarray}`` view.

            :param rows: A list of row dictionaries. Columns are the union of
                         every row's keys in first-seen order; a row that lacks
                         a column holds :data:`MISSING` in it.

            :returns: A dictionary of column arrays.
        """
        cols: dict = {}
        for column_name in cls.column_names(rows=rows):
            values = [row.get(column_name, MISSING) for row in rows]
            cols[column_name] = np.array(values)
        rtnval = cols
        return rtnval

    @classmethod
    def column_names(cls, rows: list[dict]) -> list[str]:
        """
            The union of the rows' keys in first-seen order.

            :param rows: A list of row dictionaries.

            :returns: The column names.
        """
        seen: dict = {}
        for row in rows:
            for column_name in row:
                seen.setdefault(column_name, None)
        rtnval = list(seen)
        return rtnval

    @classmethod
    def to_scalar(cls, value: Any) -> Any:
        """
            Convert a numpy scalar back to a native Python value.

            :param value: A numpy or native value.

            :returns: A native Python value if applicable; otherwise the
                      original input.
        """
        if hasattr(value, "item"):
            rtnval = value.item()
        else:
            rtnval = value
        return rtnval
