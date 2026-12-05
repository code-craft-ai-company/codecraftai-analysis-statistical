"""
    .. module:: outputdetector
        :synopsis: The :class:`OutputDetector` -- decides, before the first
                   observation is read, whether a logic callable contains an
                   explicit ``output()`` call. In SAS that is a compile-time
                   property of the DATA step: a step with an OUTPUT statement
                   has no implicit output at the bottom of any iteration.

    .. moduleauthor:: Code Craft AI LLC
"""

__author__ = "Code Craft AI LLC"
__copyright__ = "Copyright 2026, Code Craft AI LLC"


import functools
import inspect
import types
from typing import Any


EXPLICIT_OUTPUT_ATTRIBUTE: str = "explicit_output"


class OutputDetector:
    """
        Static detection of ``pdv.output()`` in a logic callable.

        A callable may declare the answer itself with a boolean
        ``explicit_output`` attribute (the IR runner does). Otherwise the
        callable's bytecode, including nested functions and lambdas defined in
        it, is searched for the attribute name ``output``. The search is
        conservative: any ``.output`` reference counts. It cannot see an
        ``output()`` call made from a separate helper function; pass
        ``explicit_output=True`` to :class:`ObservationEngine` for such logic.
    """

    @classmethod
    def calls_output(cls, logic: Any) -> bool:
        """
            Indicate whether ``logic`` contains an explicit ``output()`` call.

            :param logic: The user logic callable.

            :returns: ``True`` when an ``output()`` call was found or declared.
        """
        declared = getattr(logic, EXPLICIT_OUTPUT_ATTRIBUTE, None)
        if isinstance(declared, bool):
            rtnval = declared
        else:
            code = cls._code_of(logic=logic)
            if code is None:
                rtnval = False
            else:
                rtnval = cls._code_mentions_output(code=code)
        return rtnval

    @classmethod
    def _code_of(cls, logic: Any) -> types.CodeType | None:
        """
            Find the code object that runs when ``logic`` is called.

            :param logic: The user logic callable.

            :returns: The code object, or ``None`` when it has none (a builtin).
        """
        target = logic
        while isinstance(target, functools.partial):
            target = target.func
        if inspect.ismethod(target):
            target = target.__func__

        code = getattr(target, "__code__", None)
        if code is None and callable(target) is True:
            code = getattr(type(target).__call__, "__code__", None)
        rtnval = code
        return rtnval

    @classmethod
    def _code_mentions_output(cls, code: types.CodeType) -> bool:
        """
            Search a code object and its nested code objects for ``output``.

            :param code: The code object to search.

            :returns: ``True`` when the name ``output`` is referenced.
        """
        rtnval = "output" in code.co_names
        if rtnval is False:
            for const in code.co_consts:
                if isinstance(const, types.CodeType) and cls._code_mentions_output(code=const) is True:
                    rtnval = True
                    break
        return rtnval
