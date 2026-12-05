"""
    .. module:: numcoercer
        :synopsis: The :class:`NumCoercer` callable that coerces arbitrary
                   values into the engine's ``num`` storage type.

    .. moduleauthor:: Code Craft AI LLC
"""

__author__ = "Code Craft AI LLC"
__copyright__ = "Copyright 2026, Code Craft AI LLC"


import datetime
import logging
import math
from typing import Any

from ccai.analysis.statistical.missing.missing import Missing
from ccai.analysis.statistical.missing.missingfactory import MISSING


logger = logging.getLogger(__name__)


SAS_DATE_EPOCH: datetime.date = datetime.date(1960, 1, 1)
SAS_DATETIME_EPOCH: datetime.datetime = datetime.datetime(1960, 1, 1)


class NumCoercer:
    """
        Coerce values into the engine's ``num`` storage type. Permissive: a
        value that fails numeric coercion becomes :data:`MISSING` rather than
        raising, matching SAS DATA-step behavior ("Invalid numeric data" is a
        NOTE and the variable is set to missing), and the conversion is logged
        as a ``NOTE`` on this module's logger. ``None`` (SQL ``NULL``) and NaN
        become :data:`MISSING` silently: SAS has no NaN and a ``NULL`` is a
        missing value. Native Python numeric types are kept (SAS itself uses
        float64; the engine documents this divergence).

        Temporal values follow SAS/ACCESS: a :class:`datetime.date` becomes a
        SAS date value (days since 01JAN1960), a :class:`datetime.datetime` a
        SAS datetime value (seconds since 01JAN1960:00:00:00) and a
        :class:`datetime.time` a SAS time value (seconds since midnight)
        (SAS 9.4 Language Reference: Concepts, "About SAS Date, Time, and
        Datetime Values"). A time-zone-aware value is converted on its wall
        clock (the offset is dropped), because SAS datetime values carry no
        time zone.
    """

    def __call__(self, value: Any, length: int) -> Any:
        """
            Coerce ``value`` to ``num``.

            :param value: The value to coerce.
            :param length: Storage length (kept for parity with other coercers;
                           unused for numeric storage).

            :returns: The coerced numeric value, or :data:`MISSING`.
        """
        if isinstance(value, Missing):
            rtnval = value
        elif value is None:
            rtnval = MISSING
        elif isinstance(value, bool):
            rtnval = 1 if value else 0
        elif isinstance(value, int):
            rtnval = value
        elif isinstance(value, float):
            if math.isnan(value):
                rtnval = MISSING
            elif math.isinf(value):
                self._note_invalid(value=value)
                rtnval = MISSING
            else:
                rtnval = value
        elif isinstance(value, datetime.datetime):
            rtnval = self._datetime_value(value=value)
        elif isinstance(value, datetime.date):
            rtnval = (value - SAS_DATE_EPOCH).days
        elif isinstance(value, datetime.time):
            rtnval = self._time_value(value=value)
        else:
            try:
                converted = float(value)
            except (TypeError, ValueError):
                converted = None
            if converted is None or math.isfinite(converted) is False:
                self._note_invalid(value=value)
                rtnval = MISSING
            else:
                rtnval = converted
        return rtnval

    def _datetime_value(self, value: datetime.datetime) -> Any:
        """
            Convert a datetime to a SAS datetime value.

            :param value: The datetime to convert.

            :returns: Seconds since 01JAN1960:00:00:00 (an ``int`` when the
                      value has no fractional seconds).
        """
        delta = value.replace(tzinfo=None) - SAS_DATETIME_EPOCH
        whole_seconds = delta.days * 86400 + delta.seconds
        if delta.microseconds == 0:
            rtnval = whole_seconds
        else:
            rtnval = whole_seconds + delta.microseconds / 1_000_000
        return rtnval

    def _time_value(self, value: datetime.time) -> Any:
        """
            Convert a time of day to a SAS time value.

            :param value: The time to convert.

            :returns: Seconds since midnight (an ``int`` when the value has no
                      fractional seconds).
        """
        whole_seconds = value.hour * 3600 + value.minute * 60 + value.second
        if value.microsecond == 0:
            rtnval = whole_seconds
        else:
            rtnval = whole_seconds + value.microsecond / 1_000_000
        return rtnval

    def _note_invalid(self, value: Any) -> None:
        """
            Log the SAS-style NOTE for a value that cannot be stored as a
            number.

            :param value: The unconvertible value.

            :returns: ``None``
        """
        logger.info("NOTE: Invalid numeric data, %r, has been set to missing.", value)
        return
