"""
    .. module:: missing
        :synopsis: The :class:`Missing` value class. Represents SAS missing
                   values -- plain (.), underscore (._), and special (.A-.Z) --
                   with SAS ordering semantics.

    .. moduleauthor:: Code Craft AI LLC
"""

__author__ = "Code Craft AI LLC"
__copyright__ = "Copyright 2026, Code Craft AI LLC"


import numbers
from typing import Any


class Missing:
    """
        A SAS missing value. Three subfamilies exist:

        * underscore missing -- ``._``
        * plain missing      -- ``.``
        * special missing    -- ``.A`` through ``.Z``

        Ordering follows SAS rules: ``._ < . < .A < .B < ... < .Z < every real number``.

        Instances are cached by tag, so ``Missing("A") is Missing("A")``;
        copying and pickling preserve that identity.

        Arithmetic follows the DATA step: "If you use a missing value in an
        arithmetic calculation, SAS sets the result of that calculation to
        missing" (SAS 9.4 Language Reference: Concepts, "Missing Values",
        https://support.sas.com/documentation/cdl/en/lrcon/65287/HTML/default/p17j9efnrdlz0gn1d19ete4ik8sb.htm),
        so any numeric operator with a missing operand yields the plain
        :data:`MISSING`. A missing value is false in a condition, as in
        ``IF x THEN ...`` (SAS treats a zero or missing result as false,
        https://support.sas.com/documentation/cdl/en/lrcon/65287/HTML/default/p00iah2thp63bmn1lt20esag14lh.htm).
    """

    __slots__ = ("tag",)

    _cache: dict = {}

    def __new__(cls, tag: str = ""):
        cached = cls._cache.get(tag)
        if cached is not None:
            return cached
        obj = super().__new__(cls)
        obj.tag = tag
        cls._cache[tag] = obj
        return obj

    def __reduce__(self) -> tuple:
        """
            Reconstruct through the tag cache so a copy or an unpickled value
            is the cached instance for its own tag (and never retags another
            cached instance).

            :returns: A ``(callable, args)`` reduction tuple.
        """
        rtnval = (Missing, (self.tag,))
        return rtnval

    def __copy__(self) -> "Missing":
        rtnval = self
        return rtnval

    def __deepcopy__(self, memo: dict) -> "Missing":
        rtnval = self
        return rtnval

    def order(self) -> int:
        """
            Return the SAS ordering rank for this missing value.

            :returns: An integer rank: ``-2`` for ``._``, ``-1`` for the plain
                      missing, and ``0..25`` for ``.A..Z``.
        """
        if self.tag == "_":
            rtnval = -2
        elif self.tag == "":
            rtnval = -1
        else:
            rtnval = ord(self.tag) - ord("A")
        return rtnval

    def __repr__(self) -> str:
        rtnval = "._" if self.tag == "_" else ("." + self.tag)
        return rtnval

    def __eq__(self, other: Any) -> bool:
        rtnval = isinstance(other, Missing) and other.tag == self.tag
        return rtnval

    def __lt__(self, other: Any) -> bool:
        if isinstance(other, Missing):
            rtnval = self.order() < other.order()
        else:
            rtnval = True
        return rtnval

    def __le__(self, other: Any) -> bool:
        rtnval = self == other or self < other
        return rtnval

    def __gt__(self, other: Any) -> bool:
        rtnval = not self.__le__(other)
        return rtnval

    def __ge__(self, other: Any) -> bool:
        rtnval = not self.__lt__(other)
        return rtnval

    def __hash__(self) -> int:
        rtnval = hash(("__missing__", self.tag))
        return rtnval

    def __bool__(self) -> bool:
        rtnval = False
        return rtnval

    def _propagate(self, other: Any) -> Any:
        """
            Result of a binary numeric operator with a missing operand.

            :param other: The other operand.

            :returns: :data:`MISSING` for a numeric or missing operand;
                      ``NotImplemented`` otherwise, so Python raises the usual
                      :class:`TypeError` for non-numeric operands.
        """
        if isinstance(other, Missing | numbers.Number):
            rtnval = Missing("")
        else:
            rtnval = NotImplemented
        return rtnval

    def __add__(self, other: Any) -> Any:
        rtnval = self._propagate(other)
        return rtnval

    def __radd__(self, other: Any) -> Any:
        rtnval = self._propagate(other)
        return rtnval

    def __sub__(self, other: Any) -> Any:
        rtnval = self._propagate(other)
        return rtnval

    def __rsub__(self, other: Any) -> Any:
        rtnval = self._propagate(other)
        return rtnval

    def __mul__(self, other: Any) -> Any:
        rtnval = self._propagate(other)
        return rtnval

    def __rmul__(self, other: Any) -> Any:
        rtnval = self._propagate(other)
        return rtnval

    def __truediv__(self, other: Any) -> Any:
        rtnval = self._propagate(other)
        return rtnval

    def __rtruediv__(self, other: Any) -> Any:
        rtnval = self._propagate(other)
        return rtnval

    def __floordiv__(self, other: Any) -> Any:
        rtnval = self._propagate(other)
        return rtnval

    def __rfloordiv__(self, other: Any) -> Any:
        rtnval = self._propagate(other)
        return rtnval

    def __mod__(self, other: Any) -> Any:
        rtnval = self._propagate(other)
        return rtnval

    def __rmod__(self, other: Any) -> Any:
        rtnval = self._propagate(other)
        return rtnval

    def __pow__(self, other: Any) -> Any:
        rtnval = self._propagate(other)
        return rtnval

    def __rpow__(self, other: Any) -> Any:
        rtnval = self._propagate(other)
        return rtnval

    def __neg__(self) -> "Missing":
        rtnval = Missing("")
        return rtnval

    def __pos__(self) -> "Missing":
        rtnval = Missing("")
        return rtnval

    def __abs__(self) -> "Missing":
        rtnval = Missing("")
        return rtnval
