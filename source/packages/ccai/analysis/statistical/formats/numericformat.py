"""
    .. module:: numericformat
        :synopsis: The :class:`NumericFormat` -- the SAS ``w.d`` format (a
                   format spec with a width and/or decimals but no name, for
                   example ``8.2``).

    .. moduleauthor:: Code Craft AI LLC
"""

__author__ = "Code Craft AI LLC"
__copyright__ = "Copyright 2026, Code Craft AI LLC"


import numbers
from typing import Any


class NumericFormat:
    """
        Renders a number with the SAS ``w.d`` format (SAS 9.4 Formats and
        Informats: Reference, "w.d Format",
        https://support.sas.com/documentation/cdl/en/leforinforref/64790/HTML/default/n1n7bmvs1brl23n1dj9cbzau39df.htm):
        the value is rounded to ``d`` decimal places, written with a leading
        minus sign when negative, and right-aligned in ``w`` columns. When the
        value does not fit in ``w`` columns, SAS shifts to the ``BESTw.``
        format: fewer decimal places, then E-notation, and asterisks when even
        that does not fit.

        Rounding of exact binary ties uses Python's formatting (round half to
        even on the binary value), the same as the ``COMMA`` and ``DOLLAR``
        formats.
    """

    def __call__(self, value: Any, width: int | None,
                 decimals: int | None) -> str:
        """
            Render ``value`` with the ``w.d`` format.

            :param value: The numeric value.
            :param width: The field width ``w``; ``None`` for no alignment.
            :param decimals: The decimal places ``d``; ``None`` means ``0``.

            :returns: The formatted text.
        """
        if decimals is None:
            places = 0
        else:
            places = decimals

        if isinstance(value, numbers.Number) is False:
            rtnval = str(value)
        else:
            text = "{:.{}f}".format(value, places)
            if width is None or len(text) <= width:
                rtnval = text if width is None else text.rjust(width)
            else:
                rtnval = self._best(value=value, width=width, places=places)
        return rtnval

    def _best(self, value: Any, width: int, places: int) -> str:
        """
            The ``BESTw.`` fallback for a value that does not fit ``w.d``.

            :param value: The numeric value.
            :param width: The field width.
            :param places: The requested decimal places.

            :returns: The widest-precision text that fits, right-aligned, or
                      ``width`` asterisks.
        """
        rtnval = None
        for fewer_places in range(places - 1, -1, -1):
            text = "{:.{}f}".format(value, fewer_places)
            if len(text) <= width:
                rtnval = text.rjust(width)
                break

        if rtnval is None:
            for digits in range(max(width - 1, 0), -1, -1):
                text = self._e_notation(value=value, digits=digits)
                if len(text) <= width:
                    rtnval = text.rjust(width)
                    break

        if rtnval is None:
            rtnval = "*" * width
        return rtnval

    def _e_notation(self, value: Any, digits: int) -> str:
        """
            Render ``value`` in SAS E-notation (``1.23E6``, ``-4E-7``).

            :param value: The numeric value.
            :param digits: Digits after the mantissa's decimal point.

            :returns: The E-notation text.
        """
        mantissa, exponent = "{:.{}E}".format(value, digits).split("E")
        exponent_value = int(exponent)
        rtnval = "{}E{}".format(mantissa, exponent_value)
        return rtnval
