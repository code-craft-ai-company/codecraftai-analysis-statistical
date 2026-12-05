"""
    .. module:: compiledstep
        :synopsis: The :class:`CompiledStep` -- top-level execution
                   coordinator. Plans an execution path (``vector`` |
                   ``hybrid`` | ``fallback``) and runs rows through it.

    .. moduleauthor:: Code Craft AI LLC
"""

__author__ = "Code Craft AI LLC"
__copyright__ = "Copyright 2026, Code Craft AI LLC"


import numpy as np
from typing import Any
from collections.abc import Callable

from ccai.analysis.statistical.engine.observationengine import ObservationEngine
from ccai.analysis.statistical.execution.columnbuilder import ColumnBuilder
from ccai.analysis.statistical.execution.scheduler import Scheduler
from ccai.analysis.statistical.execution.vectorevaluator import VectorEvaluator
from ccai.analysis.statistical.ir.astlowerer import lower
from ccai.analysis.statistical.ir.irinterpreter import ir_logic
from ccai.analysis.statistical.ir.unsupportederror import UnsupportedError
from ccai.analysis.statistical.missing.missing import Missing
from ccai.analysis.statistical.readers.setreader import SetReader
from ccai.analysis.statistical.types.numcoercer import NumCoercer


class CompiledStep:
    """
        Coordinates execution of a user logic function. On construction it
        attempts to lower the function to IR. At ``run`` time it decides
        among three execution paths:

        * ``"vector"``   -- no row loop; every column computed as an array.
        * ``"hybrid"``   -- batch-compute what can be batched, then run the
                            sequential residual through the reference engine.
        * ``"fallback"`` -- lowering failed, so run the original callable
                            through the reference engine.

        Steps with ``retain`` variables always take the hybrid path (the
        retained slots live in the engine's PDV), and steps whose variable
        names differ only in case fall back (the PDV treats them as one
        variable, as SAS does).
    """

    def __init__(self, logic: Callable[[Any], None],
                 by: list | None = None,
                 retain: dict | None = None) -> None:
        """
            Initialize the :class:`CompiledStep`.

            :param logic: The user logic callable.
            :param by: Optional BY-key column names.
            :param retain: Optional RETAIN map for the reference engine.

            :returns: ``None``
        """
        self._logic = logic
        if by is None:
            self._by = []
        else:
            self._by = list(by)
        if retain is None:
            self._retain = {}
        else:
            self._retain = dict(retain)
        try:
            self.stmts = lower(logic=logic)
            self.mode = "ir"
        except UnsupportedError:
            self.stmts = None
            self.mode = "fallback"
        return

    def plan(self, source_cols: list[str]) -> tuple[str, list | None, list | None]:
        """
            Pick an execution path for the given source columns.

            :param source_cols: The names of the source columns.

            :returns: A tuple ``(path, batch, loop)``. ``path`` is one of
                      ``"vector"``, ``"hybrid"``, ``"fallback"``. ``batch``
                      and ``loop`` are ``None`` on the fallback path.
        """
        if self.mode == "fallback" or self._names_differ_in_case(source_cols=source_cols) is True:
            rtnval = ("fallback", None, None)
        else:
            batch, loop = Scheduler.schedule(stmts=self.stmts,
                                             source_cols=source_cols)
            if len(loop) == 0 and len(self._retain) == 0:
                rtnval = ("vector", batch, loop)
            else:
                rtnval = ("hybrid", batch, loop)
        return rtnval

    def _names_differ_in_case(self, source_cols: list[str]) -> bool:
        """
            Indicate whether two of the step's variable names differ only in
            case (the column arrays are keyed case-sensitively).

            :param source_cols: The names of the source columns.

            :returns: ``True`` when such a pair exists.
        """
        names = set(source_cols)
        for stmt in self.stmts:
            names = names | Scheduler.stmt_reads(stmt=stmt) | Scheduler.assigned(stmt=stmt)
        folded = {name.casefold() for name in names}
        rtnval = len(folded) != len(names)
        return rtnval

    @classmethod
    def _batch_column(cls, evaluated: object, row_count: int) -> np.ndarray:
        """
            Turn a batch statement's result into a column array, storing
            booleans as ``1`` / ``0`` the way the PDV's ``num`` type does.

            :param evaluated: The evaluated expression (array or scalar).
            :param row_count: The number of rows.

            :returns: The column array.
        """
        if np.ndim(evaluated) == 0:
            broadcast = np.full(row_count, evaluated)
        else:
            broadcast = evaluated
        if broadcast.dtype.kind == "b":
            rtnval = broadcast.astype(np.int64)
        else:
            rtnval = broadcast
        return rtnval

    @classmethod
    def _pdv_value(cls, value: object) -> object:
        """
            Normalize a materialized vector-path cell like the PDV stores it:
            booleans become ``1`` / ``0`` and NaN / infinite numbers become
            :data:`MISSING`.

            :param value: A native Python cell value.

            :returns: The normalized value.
        """
        if isinstance(value, bool | int | float | Missing) or value is None:
            rtnval = NumCoercer()(value, 8)
        else:
            rtnval = value
        return rtnval

    def run(self, rows: list[dict]) -> list[dict]:
        """
            Run the step over ``rows`` and return the output rows.

            :param rows: The input row list.

            :returns: The output row list.
        """
        if len(rows) == 0:
            rtnval: list[dict] = []
        else:
            source_cols = ColumnBuilder.column_names(rows=rows)
            path, batch, loop = self.plan(source_cols=source_cols)

            if path == "fallback":
                reader = SetReader(source=rows, by=self._by)
                engine = ObservationEngine(reader=reader, logic=self._logic,
                                           by=self._by, retain=self._retain)
                rtnval = list(engine)
            else:
                cols = ColumnBuilder.build(rows=rows)
                row_count = len(rows)
                for stmt in batch:
                    evaluated = VectorEvaluator.evaluate(node=stmt.expr,
                                                         cols=cols)
                    cols[stmt.target] = self._batch_column(evaluated=evaluated,
                                                           row_count=row_count)

                if path == "vector":
                    column_order = list(cols.keys())
                    out_rows: list[dict] = []
                    for index in range(row_count):
                        materialized = {name: self._pdv_value(
                                            value=ColumnBuilder.to_scalar(value=cols[name][index]))
                                        for name in column_order}
                        out_rows.append(materialized)
                    rtnval = out_rows
                else:
                    column_order = list(cols.keys())

                    def augmented_rows():
                        for index in range(row_count):
                            row = {name: ColumnBuilder.to_scalar(value=cols[name][index])
                                   for name in column_order}
                            yield row

                    reader = SetReader(source=augmented_rows(), by=self._by)
                    engine = ObservationEngine(reader=reader,
                                               logic=ir_logic(stmts=loop),
                                               by=self._by,
                                               retain=self._retain)
                    rtnval = list(engine)
        return rtnval
