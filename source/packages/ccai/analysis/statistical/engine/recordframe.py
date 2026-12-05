"""
    .. module:: recordframe
        :synopsis: The :class:`RecordFrame` -- the engine's Program Data
                   Vector. A typed register file for the current observation
                   that owns declaration, coercion, the retain/reset rule, and
                   output projection.

    .. moduleauthor:: Code Craft AI LLC
"""

__author__ = "Code Craft AI LLC"
__copyright__ = "Copyright 2026, Code Craft AI LLC"


import math
from typing import Any

from ccai.analysis.statistical.engine.caseinsensitivedict import CaseInsensitiveDict
from ccai.analysis.statistical.engine.slot import Slot
from ccai.analysis.statistical.formats.formatregistry import FormatRegistry
from ccai.analysis.statistical.missing.missing import Missing
from ccai.analysis.statistical.missing.missingfactory import MISSING
from ccai.analysis.statistical.types.constants import CHAR, NUM
from ccai.analysis.statistical.types.typeregistry import TypeRegistry


class RecordFrame:
    """
        The Program Data Vector. Holds one :class:`Slot` per declared variable
        in declaration order and owns the load-bearing top-of-step reset rule:
        non-retained slots reset to missing; retained slots survive.

        Variable names are case-insensitive, as in SAS: ``pdv["ID"]`` and
        ``pdv["id"]`` are the same slot, and the spelling of the first
        reference is kept for output.
    """

    def __init__(self) -> None:
        """
            Initialize an empty :class:`RecordFrame`.

            :returns: ``None``
        """
        self._slots: CaseInsensitiveDict = CaseInsensitiveDict()
        self._untyped: set = set()
        return

    def declare(self, name: str, stype: str = NUM,
                length: int | None = None, fmt: str | None = None,
                informat: str | None = None, retain: bool = False,
                init: Any = None) -> Slot:
        """
            Declare a variable in the PDV.

            :param name: The variable name.
            :param stype: The storage-type name.
            :param length: The fixed storage length; ``None`` uses the
                           registered default for the storage type.
            :param fmt: Default output format spec.
            :param informat: Default input informat spec.
            :param retain: ``True`` to retain across the top-of-step reset.
            :param init: Optional initial value; coerced through the storage
                         type's handler.

            :returns: The newly created :class:`Slot`.
        """
        handler = TypeRegistry.get(name=stype)
        if length is None:
            effective_length = handler.default_length
        else:
            effective_length = length

        slot = Slot(stype=stype, length=effective_length, fmt=fmt,
                    informat=informat, retain=retain)
        if init is not None:
            slot.value = handler.coerce(init, effective_length)
        self._slots[name] = slot
        self._untyped.discard(name.casefold())
        return slot

    def get(self, name: str) -> Any:
        """
            Read a variable's current value.

            :param name: The variable name.

            :returns: The stored value, or :data:`MISSING` when undeclared.
        """
        slot = self._slots.get(name)
        if slot is None:
            rtnval = MISSING
        else:
            rtnval = slot.value
        return rtnval

    def set(self, name: str, value: Any) -> None:
        """
            Assign a value to a variable, auto-declaring it when first used.

            :param name: The variable name.
            :param value: The value to assign; coerced through the type
                          handler's ``coerce`` callable.

            :returns: ``None``
        """
        slot = self._slots.get(name)
        if slot is None:
            if isinstance(value, Missing):
                inferred_type = NUM
            else:
                inferred_type = TypeRegistry.infer(value=value)

            if inferred_type == CHAR and isinstance(value, str):
                effective_length = len(value)
            else:
                effective_length = TypeRegistry.get(name=inferred_type).default_length

            slot = self.declare(name=name, stype=inferred_type,
                                length=effective_length)
        elif name.casefold() in self._untyped and self._is_null(value) is False:
            self._assign_source_type(slot=slot, value=value)
            self._untyped.discard(name.casefold())
        handler = TypeRegistry.get(name=slot.stype)
        slot.value = handler.coerce(value, slot.length)
        return

    @staticmethod
    def _is_null(value: Any) -> bool:
        """
            Indicate whether ``value`` carries no type information.

            :param value: A value read from a source or assigned by logic.

            :returns: ``True`` for ``None`` (SQL ``NULL``), NaN (the pandas
                      null) and missing values.
        """
        if value is None or isinstance(value, Missing):
            rtnval = True
        elif isinstance(value, float) and math.isnan(value):
            rtnval = True
        else:
            rtnval = False
        return rtnval

    @staticmethod
    def _assign_source_type(slot: Slot, value: Any) -> None:
        """
            Type a source-read slot from a non-null value. A ``char`` source
            column gets no fixed length: SAS takes the length of a variable
            read by SET/MERGE from the input data set's descriptor, never from
            the first observation, and a row dictionary carries no descriptor
            (declare the column, or use a dialect, to fix its length).

            :param slot: The slot to (re)type.
            :param value: The first non-null value read for the slot.

            :returns: ``None``
        """
        inferred_type = TypeRegistry.infer(value=value)
        slot.stype = inferred_type
        if inferred_type == CHAR:
            slot.length = None
        else:
            slot.length = TypeRegistry.get(name=inferred_type).default_length
        return

    def mark_retained(self, name: str) -> None:
        """
            Mark an already-declared slot as retained.

            :param name: The variable name.

            :returns: ``None``
        """
        slot = self._slots.get(name)
        if slot is not None:
            slot.retain = True
        return

    def reset_non_retained(self) -> None:
        """
            Apply the top-of-step reset: every non-retained slot returns to
            its storage-type missing sentinel.

            :returns: ``None``
        """
        for slot in self._slots.values():
            if slot.retain is False:
                handler = TypeRegistry.get(name=slot.stype)
                slot.value = handler.missing
        return

    def load(self, row: dict) -> None:
        """
            Load a source-read row: assign values and mark every loaded slot
            as retained (source variables retain across the reset; the next
            read overwrites them).

            A column that is not declared is typed from its first non-null
            value: until one arrives (a leading ``NULL``), the slot holds
            :data:`MISSING` and stays untyped, so a nullable text column is not
            typed ``num`` by a ``NULL`` in its first row. An undeclared ``char``
            column is stored without a fixed length (see
            :meth:`_assign_source_type`).

            :param row: A ``{var: value}`` row from a reader.

            :returns: ``None``
        """
        for name, value in row.items():
            slot = self._slots.get(name)
            if slot is None:
                slot = self.declare(name=name, stype=NUM)
                if self._is_null(value) is True:
                    self._untyped.add(name.casefold())
                else:
                    self._assign_source_type(slot=slot, value=value)
            self.set(name=name, value=value)
            slot.retain = True
        return

    def formatted(self, name: str, spec: str | None = None) -> str:
        """
            Apply a format spec to the slot's value (the PUT operation).

            :param name: The variable name.
            :param spec: An explicit format spec; ``None`` uses the slot's
                         default format.

            :returns: The formatted text.
        """
        slot = self._slots.get(name)
        if slot is None:
            rtnval = repr(MISSING)
        else:
            if spec is None:
                effective_spec = slot.fmt
            else:
                effective_spec = spec
            rtnval = FormatRegistry.apply(value=slot.value, spec=effective_spec)
        return rtnval

    def snapshot(self, keep: list | None = None,
                 drop: list | None = None,
                 rename: dict | None = None) -> dict:
        """
            Produce an output projection of the current PDV.

            :param keep: Optional whitelist of variable names to include.
            :param drop: Optional blacklist of variable names to exclude.
            :param rename: Optional mapping ``{old_name: new_name}``.

            :returns: A dictionary of the selected variables in declaration
                      order, renamed as requested.
        """
        renaming = CaseInsensitiveDict()
        if rename is not None:
            renaming.update(rename)
        if keep is None:
            keeping = None
        else:
            keeping = {kname.casefold() for kname in keep}
        if drop is None:
            dropping = set()
        else:
            dropping = {dname.casefold() for dname in drop}

        out: dict = {}
        for name, slot in self._slots.items():
            folded = name.casefold()
            if keeping is not None and folded not in keeping:
                continue
            if folded in dropping:
                continue
            out_name = renaming.get(name, name)
            out[out_name] = slot.value
        return out

    @property
    def slots(self) -> dict:
        """
            Direct access to the underlying slot mapping for inspection.

            :returns: The internal slot mapping (case-insensitive names).
        """
        rtnval = self._slots
        return rtnval
