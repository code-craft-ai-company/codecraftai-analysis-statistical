"""
    Regression tests for the reference engine, readers, type coercion and
    database dialects following SAS DATA-step semantics (Mythos findings,
    decision D28). Expected values follow SAS; each test cites the SAS
    behaviour it pins.
"""

__author__ = "Code Craft AI LLC"
__copyright__ = "Copyright 2026, Code Craft AI LLC"


import datetime
import logging
from decimal import Decimal

from ccai.errors.exceptions import SemanticError

from ccai.analysis.statistical.database.databasereader import DatabaseReader
from ccai.analysis.statistical.database.dialectdeclaration import dialect_declare
from ccai.analysis.statistical.database.oracledialect import OracleDialect
from ccai.analysis.statistical.database.postgresqldialect import PostgreSqlDialect
from ccai.analysis.statistical.engine.observationengine import ObservationEngine
from ccai.analysis.statistical.engine.recordframe import RecordFrame
from ccai.analysis.statistical.missing.missing import Missing
from ccai.analysis.statistical.missing.missingfactory import MISSING, missing
from ccai.analysis.statistical.readers.mergereader import MergeReader
from ccai.analysis.statistical.readers.setreader import SetReader
from ccai.analysis.statistical.types.numcoercer import NumCoercer


class _FakeCursor:
    """
        Minimal PEP 249 cursor stand-in.
    """

    def __init__(self, description, rows):
        self.description = description
        self._rows = list(rows)
        return

    def fetchmany(self, size=100):
        out = self._rows[:size]
        self._rows = self._rows[size:]
        return out

    def fetchone(self):
        if len(self._rows) == 0:
            rtnval = None
        else:
            rtnval = self._rows.pop(0)
        return rtnval


class _DbTypeLike:
    """
        Behaves like ``oracledb.DbType``: identity equality, a ``.name``.
    """

    def __init__(self, name):
        self.name = name
        return


class _ListHandler(logging.Handler):
    """
        Collects formatted log messages.
    """

    def __init__(self):
        super().__init__(level=logging.DEBUG)
        self.messages = []
        return

    def emit(self, record):
        self.messages.append(record.getMessage())
        return


def _noop(pdv):
    return


def _run(rows, logic, **kwargs):
    rtnval = list(ObservationEngine(reader=SetReader(source=list(rows)),
                                    logic=logic, **kwargs))
    return rtnval


def test_myt033_postgres_date_and_timestamp_become_sas_day_and_second_counts():
    """
        MYT-033: DATE -> days since 01JAN1960 (SAS date value), TIMESTAMP ->
        seconds since 01JAN1960:00:00:00 (SAS datetime value).
    """
    desc = [("hired", 1082, None, 4, None, None, None),
            ("ts", 1114, None, 8, None, None, None)]
    rows = [(datetime.date(2020, 1, 2), datetime.datetime(1960, 1, 2, 0, 0, 1))]
    reader = DatabaseReader(cursor=_FakeCursor(desc, rows),
                            dialect=PostgreSqlDialect.TYPE_MAP)
    out = list(ObservationEngine(reader=reader, logic=_noop))
    hired_ok = out[0]["hired"] == 21916
    ts_ok = out[0]["ts"] == 86401
    assert hired_ok is True
    assert ts_ok is True
    return


def test_myt033_time_value_is_seconds_since_midnight():
    """
        MYT-033: a driver ``time`` becomes a SAS time value.
    """
    value = NumCoercer()(datetime.time(1, 2, 3), 8)
    same = value == 3723
    assert same is True
    return


def test_myt033_unconvertible_numeric_is_missing_with_note():
    """
        MYT-033: invalid numeric data stays missing (SAS) and a NOTE is
        logged; a NULL is missing without a NOTE.
    """
    handler = _ListHandler()
    coercer_logger = logging.getLogger("ccai.analysis.statistical.types.numcoercer")
    previous_level = coercer_logger.level
    coercer_logger.addHandler(handler)
    coercer_logger.setLevel(logging.INFO)
    try:
        bad = NumCoercer()("abc", 8)
        null = NumCoercer()(None, 8)
    finally:
        coercer_logger.removeHandler(handler)
        coercer_logger.setLevel(previous_level)
    bad_missing = bad is MISSING
    null_missing = null is MISSING
    one_note = len(handler.messages) == 1 and handler.messages[0].startswith("NOTE: Invalid numeric data")
    assert bad_missing is True
    assert null_missing is True
    assert one_note is True
    return


def test_myt034_source_char_column_length_not_taken_from_first_row():
    """
        MYT-034: a later, longer value read from the source is not truncated
        (SAS takes a SET variable's length from the data set, not row 1).
    """
    out = _run([{"name": "Al"}, {"name": "Barbara"}, {"name": ""}], _noop)
    same = [r["name"] for r in out] == ["Al", "Barbara", ""]
    assert same is True

    out = _run([{"name": ""}, {"name": "Barbara"}], _noop)
    same = out[1]["name"] == "Barbara"
    assert same is True
    return


def test_myt146_conditional_output_suppresses_implicit_output_for_whole_step():
    """
        MYT-146: README example -- one row per customer (SAS OUTPUT rule).
    """
    sales = [{"customer": "A", "amount": 10}, {"customer": "A", "amount": 15},
             {"customer": "B", "amount": 7}]

    def accumulate(pdv):
        if pdv.first["customer"] is True:
            pdv["total"] = 0
        pdv["total"] = pdv["total"] + pdv["amount"]
        if pdv.last["customer"] is True:
            pdv.output()
        return

    out = list(ObservationEngine(reader=SetReader(source=sales, by=["customer"]),
                                 logic=accumulate, by=["customer"],
                                 retain={"total": 0}))
    same = [(r["customer"], r["total"]) for r in out] == [("A", 25), ("B", 7)]
    assert same is True
    return


def test_myt146_output_from_undetected_helper_raises_semantic_error():
    """
        MYT-146: an ``output()`` the engine could not see before the step ran
        fails loudly; ``explicit_output=True`` makes it work.
    """
    def emit(pdv):
        pdv.output()
        return

    def logic(pdv):
        emit(pdv)
        return

    raised = False
    try:
        _run([{"x": 1}], logic)
    except SemanticError:
        raised = True
    assert raised is True

    out = _run([{"x": 1}, {"x": 2}], logic, explicit_output=True)
    same = [r["x"] for r in out] == [1, 2]
    assert same is True
    return


def test_myt317_unbounded_char_dialect_type_is_not_one_character():
    """
        MYT-317: TEXT / CLOB / bare VARCHAR without (n) must not become
        CHAR(1); a bare CHAR still means CHAR(1).
    """
    decl = dialect_declare(name="notes", type_string="TEXT", dialect="postgresql")
    out = list(ObservationEngine(reader=SetReader(source=[{"notes": "hello world"}]),
                                 logic=_noop, declare=[decl]))
    same = out[0]["notes"] == "hello world"
    assert same is True

    bare_char = dialect_declare(name="flag", type_string="CHAR", dialect="postgresql")
    same = bare_char["length"] == 1
    assert same is True
    return


def test_myt318_null_first_value_does_not_type_char_column_as_num():
    """
        MYT-318: a nullable text column that starts with NULL keeps its
        strings; a NULL in a char column is a blank.
    """
    out = _run([{"name": None}, {"name": "Bob"}, {"name": "Carol"}, {"name": None}], _noop)
    same = [r["name"] for r in out][1:] == ["Bob", "Carol", ""]
    assert same is True
    return


def test_myt326_by_variable_absent_from_rows_raises():
    """
        MYT-326: SAS stops with 'BY variable ID is not on input data set'.
    """
    raised = False
    try:
        list(ObservationEngine(reader=MergeReader(sources={"A": [{"id": 1}], "B": [{"id": 1}]},
                                                  by=["ID2"]),
                               logic=_noop, by=["ID2"]))
    except KeyError:
        raised = True
    assert raised is True
    return


def test_myt326_by_and_variable_names_are_case_insensitive():
    """
        MYT-326: SAS variable names are not case sensitive -- ``by=["ID"]``
        matches column ``id``, and ``pdv["ID"]`` is the slot ``id`` (the
        first spelling is kept for output).
    """
    a_rows = [{"id": 1, "a": "a1"}, {"id": 2, "a": "a2"}]
    b_rows = [{"id": 1, "b": "b1"}, {"id": 3, "b": "b3"}]

    def logic(pdv):
        pdv["ID"] = pdv["Id"] * 10
        pdv["is_first"] = int(pdv.first["id"])
        return

    out = list(ObservationEngine(reader=MergeReader(sources={"A": a_rows, "B": b_rows},
                                                    by=["ID"]),
                                 logic=logic, by=["ID"]))
    ids = [r["id"] for r in out] == [10, 20, 30]
    keys_ok = list(out[0].keys()) == ["id", "a", "b", "is_first"]
    assert ids is True
    assert keys_ok is True
    return


def test_myt326_engine_by_without_reader_by_raises_semantic_error():
    """
        MYT-326: BY variables given to the engine but not to the reader would
        make the whole input one BY group; the engine refuses.
    """
    raised = False
    try:
        list(ObservationEngine(reader=SetReader(source=[{"id": 1}, {"id": 2}]),
                               logic=_noop, by=["id"]))
    except SemanticError:
        raised = True
    assert raised is True
    return


def test_myt547_oracle_type_map_resolves_dbtype_objects():
    """
        MYT-547: oracledb reports DbType objects (identity equality, .name).
    """
    desc = [("ID", _DbTypeLike("DB_TYPE_NUMBER"), None, 22, 38, 0, False),
            ("NAME", _DbTypeLike("DB_TYPE_VARCHAR"), None, 30, None, None, True)]
    reader = DatabaseReader(cursor=_FakeCursor(desc, []),
                            dialect=OracleDialect.TYPE_MAP)
    names = [d["name"] for d in reader.declarations()]
    same = names == ["ID", "NAME"]
    assert same is True
    return


def test_myt548_missing_propagates_in_arithmetic_and_is_false():
    """
        MYT-548: SAS propagates missing through arithmetic; missing is false
        in a condition.
    """
    rows = [{"amount": 1}, {"amount": None}, {"amount": 4}]

    def add(pdv):
        pdv["total"] = pdv["total"] + pdv["amount"]
        return

    out = _run(rows, add, retain={"total": 0})
    second_missing = isinstance(out[1]["total"], Missing)
    assert second_missing is True
    falsy = bool(MISSING) is False and bool(missing("A")) is False
    assert falsy is True
    special = (missing("A") * 2) is MISSING and (3 - missing("_")) is MISSING
    assert special is True
    return


def test_myt549_in_flag_stays_set_for_whole_by_group():
    """
        MYT-549: one-to-many merge keeps inA = 1 on every row of the group.
    """
    a_rows = [{"id": 1, "a": "a1"}]
    b_rows = [{"id": 1, "b": "b1"}, {"id": 1, "b": "b2"}, {"id": 1, "b": "b3"}]

    def flags(pdv):
        pdv["inA"] = pdv.in_["inA"]
        pdv["inB"] = pdv.in_["inB"]
        return

    reader = MergeReader(sources={"A": a_rows, "B": b_rows}, by=["id"],
                         in_flags={"A": "inA", "B": "inB"})
    out = list(ObservationEngine(reader=reader, logic=flags, by=["id"]))
    same = [(r["inA"], r["inB"]) for r in out] == [(1, 1), (1, 1), (1, 1)]
    assert same is True
    return


def test_myt698_decimal_slot_missing_is_handler_missing():
    """
        MYT-698: a declared, unassigned decimal slot holds MISSING, not ''.
    """
    import ccai.analysis.statistical.database  # noqa: F401  (registers decimal)

    frame = RecordFrame()
    frame.declare(name="amt", stype="decimal")
    initial_ok = isinstance(frame.get("amt"), Missing)
    frame.set("amt", Decimal("1.5"))
    frame.reset_non_retained()
    reset_ok = isinstance(frame.get("amt"), Missing)
    assert initial_ok is True
    assert reset_ok is True
    return


def test_myt701_merge_with_null_by_value_sorts_missing_first():
    """
        MYT-701: a NULL BY value sorts lowest instead of raising TypeError.
    """
    reader = MergeReader(sources={"A": [{"id": None, "a": 1}],
                                  "B": [{"id": 1, "b": 2}]}, by=["id"])
    out = list(ObservationEngine(reader=reader, logic=_noop))
    same = [r["a"] for r in out][0] == 1 and len(out) == 2
    assert same is True
    return


def test_myt702_nan_is_stored_as_missing():
    """
        MYT-702: float NaN and the text 'nan' become MISSING in a num slot
        (SAS has no NaN), so a missing compares below every number.
    """
    def lt(pdv):
        pdv["lt"] = int(pdv["x"] < 0)
        return

    out = _run([{"x": 1}, {"x": float("nan")}, {"x": "nan"}], lt)
    nan_missing = isinstance(out[1]["x"], Missing) and isinstance(out[2]["x"], Missing)
    lt_ok = out[1]["lt"] == 1
    assert nan_missing is True
    assert lt_ok is True
    return
