"""
    .. module:: dateinformat
        :synopsis: The :class:`DateInformat` -- parses ``DDMONYYYY`` style
                   text into a SAS date (integer day-offset from 1960-01-01).

    .. moduleauthor:: Code Craft AI LLC
"""

__author__ = "Code Craft AI LLC"
__copyright__ = "Copyright 2026, Code Craft AI LLC"


import calendar
import logging
import re
from datetime import date
from typing import Any

from ccai.analysis.statistical.formats.dateformat import DateFormat
from ccai.analysis.statistical.missing.missingfactory import MISSING


logger = logging.getLogger(__name__)


DEFAULT_YEARCUTOFF: int = 1940


class DateInformat:
    """
        Parses ``ddmmmyy`` / ``ddmmmyyyy`` text into an integer SAS date, the
        SAS ``DATEw.`` informat (SAS 9.4 Formats and Informats: Reference,
        "DATEw. Informat",
        https://support.sas.com/documentation/cdl/en/leforinforref/63324/HTML/default/p106m1k307c61in1hyfymetc7uh3.htm):
        the day has one or two digits, the month is a three-letter
        abbreviation, the parts may be separated by a blank or a special
        character, and the field is the first ``w`` characters of the text.

        "SAS interprets a two-digit year as belonging to the 100-year span
        that is defined by the YEARCUTOFF= system option"; the default cutoff
        is 1940 (years ``40``-``99`` are 1940-1999, ``00``-``39`` are
        2000-2039). Text that is not a valid date is invalid data: the result
        is :data:`MISSING` and a NOTE is logged, as SAS does.
    """

    _PATTERN = re.compile(r"^\s*(\d{1,2})[\s\-/.:,]?([A-Za-z]{3})[\s\-/.:,]?(\d{4}|\d{2})\s*$")

    def __init__(self, yearcutoff: int = DEFAULT_YEARCUTOFF) -> None:
        """
            Initialize the :class:`DateInformat`.

            :param yearcutoff: The first year of the 100-year span used for
                               two-digit years (the SAS ``YEARCUTOFF=`` option).

            :returns: ``None``
        """
        self.yearcutoff = yearcutoff
        return

    def __call__(self, text: str, width: int | None) -> Any:
        """
            Parse ``text`` into a SAS date.

            :param text: A date such as ``01JAN1960``, ``1JAN60`` or
                         ``01-JAN-1960``.
            :param width: The informat width ``w``; only the first ``w``
                          characters are read. ``None`` reads the whole text.

            :returns: The integer day-offset from the SAS epoch, or
                      :data:`MISSING` for invalid data.
        """
        if width is None:
            field = text
        else:
            field = text[:width]

        rtnval = MISSING
        match = self._PATTERN.match(field)
        if match is not None:
            day = int(match.group(1))
            month_label = match.group(2).upper()
            year_text = match.group(3)
            if len(year_text) == 2:
                year = self._expand_year(two_digit=int(year_text))
            else:
                year = int(year_text)

            if month_label in DateFormat.MONTHS and 1 <= year <= 9999:
                month = DateFormat.MONTHS.index(month_label) + 1
                days_in_month = calendar.monthrange(year, month)[1]
                if 1 <= day <= days_in_month:
                    when = date(year, month, day)
                    rtnval = (when - DateFormat.SAS_EPOCH).days

        if rtnval is MISSING:
            logger.info("NOTE: Invalid argument to DATE informat, %r, has been set to missing.", text)
        return rtnval

    def _expand_year(self, two_digit: int) -> int:
        """
            Place a two-digit year in the ``YEARCUTOFF`` 100-year span.

            :param two_digit: The year ``0``-``99``.

            :returns: The four-digit year.
        """
        century = self.yearcutoff - self.yearcutoff % 100
        candidate = century + two_digit
        if candidate < self.yearcutoff:
            candidate += 100
        rtnval = candidate
        return rtnval
