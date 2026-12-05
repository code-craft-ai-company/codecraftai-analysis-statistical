"""
    .. module:: scheduler
        :synopsis: The :class:`Scheduler` -- forward dataflow pass that
                   splits IR statements into ``(batch, loop)``. A statement
                   is BATCH iff it is classified vector AND all its inputs
                   are batch-available at that point in the program.

    .. moduleauthor:: Code Craft AI LLC
"""

__author__ = "Code Craft AI LLC"
__copyright__ = "Copyright 2026, Code Craft AI LLC"


from typing import Any

from ccai.analysis.statistical.ir.classifier import Classifier
from ccai.analysis.statistical.ir.nodes.assignnode import AssignNode
from ccai.analysis.statistical.ir.nodes.binopnode import BinOpNode
from ccai.analysis.statistical.ir.nodes.boolopnode import BoolOpNode
from ccai.analysis.statistical.ir.nodes.colnode import ColNode
from ccai.analysis.statistical.ir.nodes.comparenode import CompareNode
from ccai.analysis.statistical.ir.nodes.constnode import ConstNode
from ccai.analysis.statistical.ir.nodes.difnode import DifNode
from ccai.analysis.statistical.ir.nodes.ifnode import IfNode
from ccai.analysis.statistical.ir.nodes.lagnode import LagNode
from ccai.analysis.statistical.ir.nodes.outputnode import OutputNode


class Scheduler:
    """
        Forward dataflow pass over a classified IR. Locally-vectorizable
        statements that read a value produced by a sequential statement are
        demoted into the loop (the value isn't batch-available before the
        loop runs). Because the batch runs before the row loop, a statement
        is also kept in the loop when an earlier loop statement reads or
        assigns its target, or when an earlier loop statement can call
        ``output()`` (the snapshot would otherwise see a value assigned later
        in the step).
    """

    @classmethod
    def reads(cls, node: Any) -> set[str]:
        """
            Collect the column names an IR expression reads.

            :param node: An IR expression node.

            :returns: A set of column names.
        """
        if isinstance(node, ColNode):
            rtnval = {node.name}
        elif isinstance(node, ConstNode):
            rtnval = set()
        elif isinstance(node, BinOpNode):
            rtnval = cls.reads(node=node.left) | cls.reads(node=node.right)
        elif isinstance(node, CompareNode):
            rtnval = cls.reads(node=node.left) | cls.reads(node=node.right)
        elif isinstance(node, BoolOpNode):
            collected: set[str] = set()
            for value in node.values:
                collected = collected | cls.reads(node=value)
            rtnval = collected
        elif isinstance(node, LagNode | DifNode):
            rtnval = cls.reads(node=node.arg)
        else:
            rtnval = set()
        return rtnval

    @classmethod
    def stmt_reads(cls, stmt: Any) -> set[str]:
        """
            Collect the column names an IR statement reads, including nested
            statements.

            :param stmt: An IR statement node.

            :returns: A set of column names.
        """
        if isinstance(stmt, AssignNode):
            rtnval = cls.reads(node=stmt.expr)
        elif isinstance(stmt, IfNode):
            collected = cls.reads(node=stmt.test)
            for nested in stmt.body + stmt.orelse:
                collected = collected | cls.stmt_reads(stmt=nested)
            rtnval = collected
        else:
            rtnval = set()
        return rtnval

    @classmethod
    def may_output(cls, stmt: Any) -> bool:
        """
            Indicate whether an IR statement can call ``output()``.

            :param stmt: An IR statement node.

            :returns: ``True`` for an :class:`OutputNode` at any depth.
        """
        if isinstance(stmt, OutputNode):
            rtnval = True
        elif isinstance(stmt, IfNode):
            rtnval = False
            for nested in stmt.body + stmt.orelse:
                if cls.may_output(stmt=nested) is True:
                    rtnval = True
                    break
        else:
            rtnval = False
        return rtnval

    @classmethod
    def assigned(cls, stmt: Any) -> set[str]:
        """
            Collect the column names an IR statement assigns.

            :param stmt: An IR statement node.

            :returns: A set of column names.
        """
        if isinstance(stmt, AssignNode):
            rtnval = {stmt.target}
        elif isinstance(stmt, IfNode):
            collected: set[str] = set()
            for nested in stmt.body + stmt.orelse:
                collected = collected | cls.assigned(stmt=nested)
            rtnval = collected
        else:
            rtnval = set()
        return rtnval

    @classmethod
    def schedule(cls, stmts: list, source_cols: list[str]) -> tuple[list, list]:
        """
            Split ``stmts`` into ``(batch, loop)``.

            :param stmts: A list of IR statement nodes.
            :param source_cols: The names of columns available before the
                                first statement runs.

            :returns: A tuple ``(batch, loop)`` of IR statement lists.
        """
        available = set(source_cols)
        loop_touched: set[str] = set()
        output_seen = False
        batch: list = []
        loop: list = []
        for stmt in stmts:
            if (isinstance(stmt, AssignNode)
                    and Classifier.expr_is_sequential(node=stmt.expr) is False
                    and cls.reads(node=stmt.expr).issubset(available)
                    and stmt.target not in loop_touched
                    and output_seen is False):
                batch.append(stmt)
                available.add(stmt.target)
            else:
                loop.append(stmt)
                assigned_names = cls.assigned(stmt=stmt)
                available = available - assigned_names
                loop_touched = loop_touched | assigned_names | cls.stmt_reads(stmt=stmt)
                if cls.may_output(stmt=stmt) is True:
                    output_seen = True
        rtnval = (batch, loop)
        return rtnval
