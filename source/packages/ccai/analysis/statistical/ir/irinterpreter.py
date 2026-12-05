"""
    .. module:: irinterpreter
        :synopsis: The :class:`IrInterpreter` -- a faithful row-loop
                   interpreter over an IR statement list. Used to validate
                   the classifier and lowerer against the reference engine
                   without building a fast path.

    .. moduleauthor:: Code Craft AI LLC
"""

__author__ = "Code Craft AI LLC"
__copyright__ = "Copyright 2026, Code Craft AI LLC"


import logging
import numbers
from typing import Any
from collections.abc import Callable

from ccai.analysis.statistical.engine.outputdetector import EXPLICIT_OUTPUT_ATTRIBUTE
from ccai.analysis.statistical.ir.nodes.assignnode import AssignNode
from ccai.analysis.statistical.ir.nodes.autonode import AutoNode
from ccai.analysis.statistical.ir.nodes.binopnode import BinOpNode
from ccai.analysis.statistical.ir.nodes.boolopnode import BoolOpNode
from ccai.analysis.statistical.ir.nodes.colnode import ColNode
from ccai.analysis.statistical.ir.nodes.comparenode import CompareNode
from ccai.analysis.statistical.ir.nodes.constnode import ConstNode
from ccai.analysis.statistical.ir.nodes.deletenode import DeleteNode
from ccai.analysis.statistical.ir.nodes.difnode import DifNode
from ccai.analysis.statistical.ir.nodes.firstlastnode import FirstLastNode
from ccai.analysis.statistical.ir.nodes.ifnode import IfNode
from ccai.analysis.statistical.ir.nodes.lagnode import LagNode
from ccai.analysis.statistical.ir.nodes.outputnode import OutputNode
from ccai.analysis.statistical.ir.unsupportederror import UnsupportedError
from ccai.analysis.statistical.missing.missing import Missing
from ccai.analysis.statistical.missing.missingfactory import MISSING


logger = logging.getLogger(__name__)


DIVISION_OPERATORS: tuple = ("/", "//", "%")


_ARITH = {
    "+": lambda a, b: a + b,
    "-": lambda a, b: a - b,
    "*": lambda a, b: a * b,
    "/": lambda a, b: a / b,
    "%": lambda a, b: a % b,
    "//": lambda a, b: a // b,
    "**": lambda a, b: a ** b,
}


def is_zero_divisor(value: Any) -> bool:
    """
        Indicate whether ``value`` is a zero divisor (a missing value is not).

        :param value: The right operand of a division.

        :returns: ``True`` for a numeric zero.
    """
    rtnval = isinstance(value, numbers.Number) and value == 0
    return rtnval

_CMP = {
    "==": lambda a, b: a == b,
    "!=": lambda a, b: a != b,
    "<":  lambda a, b: a < b,
    "<=": lambda a, b: a <= b,
    ">":  lambda a, b: a > b,
    ">=": lambda a, b: a >= b,
}


class IrInterpreter:
    """
        Faithful row-level interpreter over IR. Used by :class:`LogicCompiler`
        to produce a callable that the reference engine can drive in place of
        the original Python function.
    """

    @classmethod
    def eval_expr(cls, node: Any, pdv: Any) -> Any:
        """
            Evaluate an IR expression against an engine PDV.

            :param node: An IR expression node.
            :param pdv: The :class:`ObservationEngine` instance.

            :returns: The evaluated value. ``and`` / ``or`` short-circuit and
                      return the deciding operand, as in Python. Division
                      (``/``, ``//``, ``%``) by zero returns :data:`MISSING`
                      with a NOTE, as SAS does: "SAS prints a note in the log
                      and assigns a missing value to the result if you try to
                      perform an illegal operation, such as dividing by zero"
                      (SAS 9.4 Language Reference: Concepts, "Missing Values",
                      https://support.sas.com/documentation/cdl/en/lrcon/65287/HTML/default/p17j9efnrdlz0gn1d19ete4ik8sb.htm).
            :raises UnsupportedError: For unrecognised expression nodes.
        """
        if isinstance(node, ConstNode):
            rtnval = node.value
        elif isinstance(node, ColNode):
            rtnval = pdv[node.name]
        elif isinstance(node, AutoNode):
            rtnval = getattr(pdv, node.name)
        elif isinstance(node, FirstLastNode):
            if node.which == "first":
                rtnval = pdv.first[node.by]
            else:
                rtnval = pdv.last[node.by]
        elif isinstance(node, LagNode):
            current = cls.eval_expr(node=node.arg, pdv=pdv)
            rtnval = pdv.lag(value=current, n=node.n, site=node.site)
        elif isinstance(node, DifNode):
            site_key = ("DIF", node.site)
            current = cls.eval_expr(node=node.arg, pdv=pdv)
            previous = pdv.lag(value=current, n=node.n, site=site_key)
            if isinstance(previous, Missing) or isinstance(current, Missing):
                rtnval = MISSING
            else:
                rtnval = current - previous
        elif isinstance(node, BinOpNode):
            left_val = cls.eval_expr(node=node.left, pdv=pdv)
            right_val = cls.eval_expr(node=node.right, pdv=pdv)
            if node.op in DIVISION_OPERATORS and is_zero_divisor(value=right_val) is True:
                logger.info("NOTE: Division by zero detected; the result has been set to missing.")
                rtnval = MISSING
            else:
                rtnval = _ARITH[node.op](left_val, right_val)
        elif isinstance(node, CompareNode):
            left_val = cls.eval_expr(node=node.left, pdv=pdv)
            right_val = cls.eval_expr(node=node.right, pdv=pdv)
            rtnval = _CMP[node.op](left_val, right_val)
        elif isinstance(node, BoolOpNode):
            rtnval = None
            for operand in node.values:
                rtnval = cls.eval_expr(node=operand, pdv=pdv)
                if node.op == "and" and bool(rtnval) is False:
                    break
                if node.op == "or" and bool(rtnval) is True:
                    break
        else:
            err_msg = "Unsupported IR expression: " + repr(node)
            raise UnsupportedError(err_msg)
        return rtnval

    @classmethod
    def run_stmts(cls, stmts: list, pdv: Any) -> None:
        """
            Execute IR statements against an engine PDV.

            :param stmts: A list of IR statement nodes.
            :param pdv: The :class:`ObservationEngine` instance.

            :returns: ``None``
        """
        for stmt in stmts:
            if isinstance(stmt, AssignNode):
                value = cls.eval_expr(node=stmt.expr, pdv=pdv)
                pdv[stmt.target] = value
            elif isinstance(stmt, IfNode):
                truth = cls.eval_expr(node=stmt.test, pdv=pdv)
                if bool(truth) is True:
                    cls.run_stmts(stmts=stmt.body, pdv=pdv)
                else:
                    cls.run_stmts(stmts=stmt.orelse, pdv=pdv)
            elif isinstance(stmt, OutputNode):
                pdv.output()
            elif isinstance(stmt, DeleteNode):
                pdv.delete()
        return


def ir_logic(stmts: list) -> Callable[[Any], None]:
    """
        Turn a list of IR statements into a ``logic(pdv)`` callable.

        :param stmts: The IR statements.

        :returns: A callable suitable for :class:`ObservationEngine`. Its
                  ``explicit_output`` attribute tells the engine whether the
                  statements contain an :class:`OutputNode`.
    """
    def runner(pdv: Any) -> None:
        IrInterpreter.run_stmts(stmts=stmts, pdv=pdv)
        return
    setattr(runner, EXPLICIT_OUTPUT_ATTRIBUTE, contains_output(stmts=stmts))
    rtnval = runner
    return rtnval


def contains_output(stmts: list) -> bool:
    """
        Indicate whether IR statements contain an :class:`OutputNode`.

        :param stmts: A list of IR statement nodes.

        :returns: ``True`` when an output statement is present at any depth.
    """
    rtnval = False
    for stmt in stmts:
        if isinstance(stmt, OutputNode):
            rtnval = True
        elif isinstance(stmt, IfNode):
            rtnval = contains_output(stmts=stmt.body) or contains_output(stmts=stmt.orelse)
        if rtnval is True:
            break
    return rtnval
