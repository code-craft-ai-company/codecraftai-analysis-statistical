"""
    .. module:: bykey
        :synopsis: The :class:`ByKey` helper -- builds the BY-key tuple of a
                   source row the way SAS reads BY variables: names match
                   without regard to case, a BY variable absent from the row
                   is an error, and a null value is a missing value.

    .. moduleauthor:: Code Craft AI LLC
"""

__author__ = "Code Craft AI LLC"
__copyright__ = "Copyright 2026, Code Craft AI LLC"


import math
import os
from typing import Any

from ccai.analysis.statistical.missing.missingfactory import MISSING


class ByKey:
    """
        BY-key extraction shared by :class:`SetReader` and
        :class:`MergeReader`.
    """

    @classmethod
    def extract(cls, row: dict, by: list, source: str | None = None) -> tuple:
        """
            Build the BY-key tuple for ``row``.

            Names match case-insensitively (SAS variable names are not case
            sensitive). A BY variable that is not a column of the row raises,
            as SAS stops with "ERROR: BY variable ... is not on input data
            set" (https://support.sas.com/kb/66/181.html) instead of treating
            every row as one group. ``None`` and NaN become :data:`MISSING`,
            which sorts lowest, the SAS order for missing BY values.

            :param row: A row dictionary.
            :param by: The BY variable names.
            :param source: Optional source name, for the error message.

            :returns: The BY-key tuple.
            :raises KeyError: When a BY variable is not a column of ``row``.
        """
        folded_row = None
        components = []
        for name in by:
            if name in row:
                value = row[name]
            else:
                if folded_row is None:
                    folded_row = {key.casefold(): key for key in row if isinstance(key, str)}
                stored = folded_row.get(name.casefold())
                if stored is None:
                    err_msg_lines = [
                        "BY variable {} is not on input data set.".format(name),
                        "    source:  {}".format(source),
                        "    by:      {}".format(list(by)),
                        "    columns: {}".format(list(row.keys())),
                    ]
                    err_msg = os.linesep.join(err_msg_lines)
                    raise KeyError(err_msg)
                value = row[stored]
            components.append(cls._normalize(value=value))
        rtnval = tuple(components)
        return rtnval

    @classmethod
    def _normalize(cls, value: Any) -> Any:
        """
            Map a null BY value to :data:`MISSING`.

            :param value: A raw BY value.

            :returns: :data:`MISSING` for ``None`` / NaN; ``value`` otherwise.
        """
        if value is None:
            rtnval = MISSING
        elif isinstance(value, float) and math.isnan(value):
            rtnval = MISSING
        else:
            rtnval = value
        return rtnval
