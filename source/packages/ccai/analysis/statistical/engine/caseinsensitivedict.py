"""
    .. module:: caseinsensitivedict
        :synopsis: The :class:`CaseInsensitiveDict` -- an insertion-ordered
                   mapping whose string keys match without regard to case,
                   the way SAS variable names do.

    .. moduleauthor:: Code Craft AI LLC
"""

__author__ = "Code Craft AI LLC"
__copyright__ = "Copyright 2026, Code Craft AI LLC"


from collections.abc import Iterator, MutableMapping
from typing import Any


class CaseInsensitiveDict(MutableMapping):
    """
        An insertion-ordered mapping keyed by variable name, where names that
        differ only in case are the same key. The spelling used when a key is
        first inserted is kept for iteration and output, matching the SAS
        rules for variable names (SAS 9.4 Language Reference: Concepts, "Rules
        for SAS Variable Names"): SAS stores and writes a variable name in the
        case of its first reference, and you cannot use the same name with a
        different combination of upper and lower case to mean a different
        variable.
    """

    def __init__(self, initial: Any = None) -> None:
        """
            Initialize the :class:`CaseInsensitiveDict`.

            :param initial: Optional mapping or iterable of ``(key, value)``
                            pairs to load in order.

            :returns: ``None``
        """
        self._data: dict = {}
        self._index: dict = {}
        if initial is not None:
            self.update(initial)
        return

    @staticmethod
    def _fold(key: Any) -> Any:
        """
            Compute the lookup form of ``key``.

            :param key: A mapping key.

            :returns: The case-folded key for strings; the key itself otherwise.
        """
        if isinstance(key, str):
            rtnval = key.casefold()
        else:
            rtnval = key
        return rtnval

    def spelling(self, key: Any) -> Any:
        """
            Return the stored spelling of ``key``.

            :param key: A key in any case.

            :returns: The spelling used when the key was first inserted.
            :raises KeyError: When the key is not present.
        """
        rtnval = self._index[self._fold(key)]
        return rtnval

    def __getitem__(self, key: Any) -> Any:
        rtnval = self._data[self._index[self._fold(key)]]
        return rtnval

    def __setitem__(self, key: Any, value: Any) -> None:
        folded = self._fold(key)
        stored = self._index.get(folded)
        if stored is None:
            self._index[folded] = key
            stored = key
        self._data[stored] = value
        return

    def __delitem__(self, key: Any) -> None:
        folded = self._fold(key)
        stored = self._index.pop(folded)
        del self._data[stored]
        return

    def __contains__(self, key: Any) -> bool:
        rtnval = self._fold(key) in self._index
        return rtnval

    def __iter__(self) -> Iterator:
        rtnval = iter(self._data)
        return rtnval

    def __len__(self) -> int:
        rtnval = len(self._data)
        return rtnval

    def __repr__(self) -> str:
        rtnval = "{}({!r})".format(type(self).__name__, self._data)
        return rtnval
