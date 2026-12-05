"""
    .. module:: vectorevaluator
        :synopsis: The :class:`VectorEvaluator` -- evaluates IR expressions
                   over whole-column ``numpy`` arrays for the vectorized
                   execution path.

    .. moduleauthor:: Code Craft AI LLC
"""

__author__ = "Code Craft AI LLC"
__copyright__ = "Copyright 2026, Code Craft AI LLC"


import logging
import numbers

import numpy as np
from typing import Any

from ccai.analysis.statistical.execution.arithmeticops import ArithmeticOps
from ccai.analysis.statistical.execution.compareops import CompareOps
from ccai.analysis.statistical.ir.irinterpreter import DIVISION_OPERATORS, is_zero_divisor
from ccai.analysis.statistical.ir.nodes.binopnode import BinOpNode
from ccai.analysis.statistical.ir.nodes.boolopnode import BoolOpNode
from ccai.analysis.statistical.ir.nodes.colnode import ColNode
from ccai.analysis.statistical.ir.nodes.comparenode import CompareNode
from ccai.analysis.statistical.ir.nodes.constnode import ConstNode
from ccai.analysis.statistical.ir.unsupportederror import UnsupportedError
from ccai.analysis.statistical.missing.missingfactory import MISSING


logger = logging.getLogger(__name__)


INTEGER_SAFE_LIMIT: float = 2.0 ** 62

OVERFLOW_OPERATORS: tuple = ("+", "-", "*", "**")


class VectorEvaluator:
    """
        Evaluate IR expressions over column arrays. Used only for the
        vectorizable subset of the IR -- cross-row nodes (Lag/Dif/FirstLast/
        Auto) are never seen here.

        Results match the row-at-a-time interpreter: integer arithmetic that
        would overflow ``int64`` is computed on Python integers instead of
        wrapping, division (``/``, ``//``, ``%``) by zero yields
        :data:`MISSING` with a NOTE (the SAS rule, see
        :meth:`IrInterpreter.eval_expr`), and ``and`` / ``or`` short-circuit
        row by row and yield the deciding operand.
    """

    @classmethod
    def evaluate(cls, node: Any, cols: dict) -> Any:
        """
            Evaluate ``node`` against ``cols``.

            :param node: An IR expression node.
            :param cols: A mapping of ``{name: ndarray}``.

            :returns: A numpy array (or scalar for pure ``Const`` nodes).
            :raises UnsupportedError: When ``node`` cannot be vectorized.
        """
        if isinstance(node, ConstNode):
            rtnval = node.value
        elif isinstance(node, ColNode):
            rtnval = cols[node.name]
        elif isinstance(node, BinOpNode):
            left_val = cls.evaluate(node=node.left, cols=cols)
            right_val = cls.evaluate(node=node.right, cols=cols)
            rtnval = cls._arithmetic(op=node.op, left=left_val, right=right_val)
        elif isinstance(node, CompareNode):
            left_val = cls.evaluate(node=node.left, cols=cols)
            right_val = cls.evaluate(node=node.right, cols=cols)
            ufunc = CompareOps.lookup(op=node.op)
            rtnval = ufunc(left_val, right_val)
        elif isinstance(node, BoolOpNode):
            rtnval = cls._boolean(node=node, cols=cols)
        else:
            err_msg = "Unsupported expression for vectorization: " + repr(node)
            raise UnsupportedError(err_msg)
        return rtnval

    @classmethod
    def _arithmetic(cls, op: str, left: Any, right: Any) -> Any:
        """
            Apply an arithmetic operator with the interpreter's semantics.

            :param op: The IR operator string.
            :param left: The left operand (array or scalar).
            :param right: The right operand (array or scalar).

            :returns: The result array (or scalar).
        """
        ufunc = ArithmeticOps.lookup(op=op)
        if op in DIVISION_OPERATORS:
            zero_mask = cls._zero_mask(values=right)
        else:
            zero_mask = None

        if zero_mask is not None and bool(np.any(zero_mask)) is True:
            logger.info("NOTE: Division by zero detected; the result has been set to missing.")
            safe_right = np.where(zero_mask, 1, np.asarray(right, dtype=object))
            computed = cls._checked(ufunc=ufunc, op=op, left=left, right=safe_right)
            result = np.array(computed, dtype=object)
            result[np.broadcast_to(zero_mask, result.shape)] = MISSING
            if result.ndim == 0:
                rtnval = result[()]
            else:
                rtnval = result
        else:
            rtnval = cls._checked(ufunc=ufunc, op=op, left=left, right=right)
        return rtnval

    @classmethod
    def _checked(cls, ufunc: Any, op: str, left: Any, right: Any) -> Any:
        """
            Apply ``ufunc`` without silent ``int64`` wrap-around: when both
            operands are integers and the result could leave the ``int64``
            range, the operation runs on Python integers (exact, like the
            reference engine).

            :param ufunc: The numpy ufunc.
            :param op: The IR operator string.
            :param left: The left operand.
            :param right: The right operand.

            :returns: The result.
        """
        if (op in OVERFLOW_OPERATORS
                and cls._is_integer(values=left) is True
                and cls._is_integer(values=right) is True):
            with np.errstate(all="ignore"):
                estimate = ufunc(np.asarray(left, dtype=float), np.asarray(right, dtype=float))
            negative_power = op == "**" and bool(np.any(np.asarray(right) < 0))
            in_range = bool(np.all(np.abs(estimate) < INTEGER_SAFE_LIMIT))
            if negative_power is True or in_range is False:
                rtnval = ufunc(np.asarray(left, dtype=object), np.asarray(right, dtype=object))
            else:
                rtnval = ufunc(left, right)
        else:
            with np.errstate(all="ignore"):
                rtnval = ufunc(left, right)
        return rtnval

    @classmethod
    def _is_integer(cls, values: Any) -> bool:
        """
            Indicate whether ``values`` is an integer array or scalar.

            :param values: An operand.

            :returns: ``True`` for integer (not bool) dtypes.
        """
        rtnval = np.asarray(values).dtype.kind in "iu"
        return rtnval

    @classmethod
    def _zero_mask(cls, values: Any) -> Any:
        """
            Mark the zero divisors in ``values``.

            :param values: The right operand of a division.

            :returns: A boolean array (0-d for a scalar).
        """
        array = np.asarray(values)
        if array.dtype.kind in "biuf":
            rtnval = array == 0
        elif array.dtype.kind == "O":
            flat = [is_zero_divisor(value=v) for v in array.ravel()]
            rtnval = np.array(flat, dtype=bool).reshape(array.shape)
        else:
            rtnval = np.zeros(array.shape, dtype=bool)
        return rtnval

    @classmethod
    def _row_count(cls, cols: dict) -> int | None:
        """
            Number of rows in the column mapping.

            :param cols: A mapping of ``{name: ndarray}``.

            :returns: The row count, or ``None`` when there are no columns.
        """
        rtnval = None
        for column in cols.values():
            rtnval = len(column)
            break
        return rtnval

    @classmethod
    def _truth(cls, values: np.ndarray) -> np.ndarray:
        """
            Python truthiness of each element.

            :param values: A 1-d array.

            :returns: A boolean array.
        """
        if values.dtype.kind in "biuf":
            rtnval = values != 0
        else:
            rtnval = np.array([bool(v) for v in values], dtype=bool)
        return rtnval

    @classmethod
    def _boolean(cls, node: BoolOpNode, cols: dict) -> Any:
        """
            Evaluate ``and`` / ``or`` with Python semantics, row by row: later
            operands are evaluated only on the rows the earlier operands did
            not decide, and each row gets its deciding operand's value.

            :param node: The :class:`BoolOpNode`.
            :param cols: A mapping of ``{name: ndarray}``.

            :returns: The result array (or scalar when there are no columns).
        """
        row_count = cls._row_count(cols=cols)
        last_position = len(node.values) - 1
        if row_count is None:
            rtnval = None
            for operand in node.values:
                rtnval = cls.evaluate(node=operand, cols=cols)
                if node.op == "and" and bool(rtnval) is False:
                    break
                if node.op == "or" and bool(rtnval) is True:
                    break
        else:
            result = np.empty(row_count, dtype=object)
            pending = np.arange(row_count)
            for position, operand in enumerate(node.values):
                sub_cols = {name: np.asarray(column)[pending] for name, column in cols.items()}
                evaluated = cls.evaluate(node=operand, cols=sub_cols)
                values = np.broadcast_to(np.asarray(evaluated), (len(pending),))
                if position == last_position:
                    result[pending] = list(values)
                else:
                    truth = cls._truth(values=values)
                    if node.op == "and":
                        decided = ~truth
                    else:
                        decided = truth
                    result[pending[decided]] = list(values[decided])
                    pending = pending[~decided]
                    if len(pending) == 0:
                        break
            rtnval = cls._pack(values=list(result))
        return rtnval

    @classmethod
    def _pack(cls, values: list) -> np.ndarray:
        """
            Build a column array from per-row Python values, keeping a native
            dtype when the values allow it.

            :param values: The per-row values.

            :returns: A bool, numeric or object array.
        """
        if all(isinstance(v, bool | np.bool_) for v in values):
            rtnval = np.array(values, dtype=bool)
        elif all(isinstance(v, numbers.Number) and not isinstance(v, bool | np.bool_) for v in values):
            rtnval = np.array(values)
        else:
            rtnval = np.empty(len(values), dtype=object)
            rtnval[:] = values
        return rtnval
