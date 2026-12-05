"""
    Regression tests for the IR / compiled / columnar fast paths (Mythos
    findings). The fast path must match the reference engine row for row and
    fall back on anything outside the sublanguage; arithmetic follows SAS
    (division by zero is missing, numbers do not wrap).
"""

__author__ = "Code Craft AI LLC"
__copyright__ = "Copyright 2026, Code Craft AI LLC"


import functools

from ccai.analysis.statistical.columnar.columnarstep import ColumnarStep
from ccai.analysis.statistical.engine.observationengine import ObservationEngine
from ccai.analysis.statistical.execution.compiledstep import CompiledStep
from ccai.analysis.statistical.ir.logiccompiler import compile_logic
from ccai.analysis.statistical.missing.missing import Missing
from ccai.analysis.statistical.readers.setreader import SetReader


def _engine(rows, logic, **kwargs):
    rtnval = list(ObservationEngine(reader=SetReader(source=list(rows)),
                                    logic=logic, **kwargs))
    return rtnval


def _outcome(fn):
    """
        Run ``fn`` and return its rows, or the exception type name.
    """
    try:
        rtnval = fn()
    except Exception as err:  # noqa: BLE001 -- outcome comparison only
        rtnval = type(err).__name__
    return rtnval


def _hoist(pdv):
    pdv["y"] = pdv.lag(pdv["x"])
    pdv["x"] = pdv["x"] * 2
    return


def _hoist_if(pdv):
    if pdv["x"] > 5:
        pdv["flag"] = 1
    pdv["x"] = pdv["x"] + 100
    return


def _reassign_after_lag(pdv):
    pdv["t"] = pdv.lag(pdv["x"])
    pdv["t"] = 0
    return


def _output_then_assign(pdv):
    if pdv["x"] > 1:
        pdv.output()
    pdv["y"] = pdv["x"] * 2
    return


def _guard(pdv):
    if pdv["x"] < 0:
        return
    pdv["prev"] = pdv.lag(pdv["x"])
    return


def _flag(pdv):
    if pdv["x"] > 5:
        pdv["flag"] = 1
    return


def _square(pdv):
    pdv["y"] = pdv["x"] * pdv["x"]
    return


def _divide(pdv):
    pdv["y"] = pdv["a"] / pdv["b"]
    return


def _modulo(pdv):
    pdv["y"] = pdv["a"] % pdv["b"]
    return


def _lag2(pdv):
    pdv["l2"] = pdv.lag(pdv["x"], n=2)
    return


def _lag_value_kw(pdv):
    pdv["l"] = pdv.lag(value=pdv["x"])
    return


def _or_value(pdv):
    pdv["z"] = pdv["a"] or pdv["b"]
    return


def _and_value(pdv):
    pdv["z"] = pdv["a"] and pdv["b"]
    return


def _guarded_divide(pdv):
    if pdv["x"] != 0 and pdv["y"] / pdv["x"] > 2:
        pdv["f"] = 1
    return


def _compare(pdv):
    pdv["hi"] = pdv["x"] > 1
    return


def _double(pdv):
    pdv["y"] = pdv["x"] * 2
    return


def _mixed_case(pdv):
    pdv["Y"] = pdv["x"] * 2
    pdv["y"] = pdv["Y"] + 1
    return


def test_myt035_scheduler_does_not_hoist_past_sequential_statements():
    """
        MYT-035: hybrid plan equals the reference engine when a vectorizable
        statement follows a sequential one that reads or assigns its target,
        or that can call ``output()``.
    """
    rows = [{"x": 1}, {"x": 2}, {"x": 3}]
    same = CompiledStep(_hoist).run(list(rows)) == _engine(rows, _hoist)
    assert same is True
    rows = [{"x": 1}, {"x": 9}]
    same = CompiledStep(_hoist_if).run(list(rows)) == _engine(rows, _hoist_if)
    assert same is True
    same = (CompiledStep(_reassign_after_lag).run(list(rows))
            == _engine(rows, _reassign_after_lag))
    assert same is True
    same = (CompiledStep(_output_then_assign).run(list(rows))
            == _engine(rows, _output_then_assign))
    assert same is True
    return


def test_myt036_early_return_is_not_dropped():
    """
        MYT-036: a guard ``return`` must be honoured (or force fallback).
    """
    rows = [{"x": 1}, {"x": -5}, {"x": 3}]
    expected = _engine(rows, _guard)
    runnable, _ = compile_logic(_guard)
    same_ir = _engine(rows, runnable) == expected
    same_compiled = CompiledStep(_guard).run(list(rows)) == expected
    assert same_ir is True
    assert same_compiled is True
    return


def test_myt319_columnar_keeps_columns_first_seen_after_row_one():
    """
        MYT-319: a conditionally assigned column survives the columnar path;
        a source column first seen after row one survives the vector path.
    """
    rows = [{"x": 1}, {"x": 9}]
    columns = ColumnarStep(_flag).run_columnar(list(rows)).columns
    has_flag = "flag" in columns
    assert has_flag is True
    out = CompiledStep(_double).run([{"x": 1}, {"x": 2, "z": 5}])
    keeps_z = out[1].get("z") == 5
    assert keeps_z is True
    return


def test_myt320_vector_path_does_not_wrap_integers():
    """
        MYT-320: no silent int64 wrap; the vector path matches the engine.
    """
    rows = [{"x": 10 ** 10}, {"x": 3}]
    same = CompiledStep(_square).run(list(rows)) == _engine(rows, _square)
    assert same is True
    return


def test_myt320_division_by_zero_is_missing_in_compiled_paths():
    """
        MYT-320: SAS assigns a missing value (with a NOTE) to a division by
        zero (SAS 9.4 Language Reference: Concepts, "Missing Values"). The IR
        interpreter and the vector path both do; native Python logic run by
        the engine keeps Python's ``ZeroDivisionError``.
    """
    rows = [{"a": 1, "b": 0}, {"a": 6, "b": 3}]
    vector_rows = CompiledStep(_divide).run(list(rows))
    runnable, mode = compile_logic(_divide)
    ir_rows = _engine(rows, runnable)
    for out in (vector_rows, ir_rows):
        first_missing = isinstance(out[0]["y"], Missing)
        second_ok = out[1]["y"] == 2
        assert first_missing is True
        assert second_ok is True
    modulo_rows = CompiledStep(_modulo).run(list(rows))
    modulo_ok = isinstance(modulo_rows[0]["y"], Missing) and modulo_rows[1]["y"] == 0
    assert modulo_ok is True
    native = _outcome(lambda: _engine(rows, _divide))
    same = native == "ZeroDivisionError" and mode == "ir"
    assert same is True
    return


def test_myt322_lag_keyword_depth_is_honoured_and_bad_shapes_fall_back():
    """
        MYT-322: ``n=2`` keyword; ``value=`` keyword must not crash lowering.
    """
    rows = [{"x": v} for v in (1, 2, 3, 4)]
    same = CompiledStep(_lag2).run(list(rows)) == _engine(rows, _lag2)
    assert same is True
    outcome = _outcome(lambda: compile_logic(_lag_value_kw))
    no_crash = not isinstance(outcome, str)
    assert no_crash is True
    same = _engine(rows, outcome[0]) == _engine(rows, _lag_value_kw)
    assert same is True
    return


def test_myt323_non_function_logic_falls_back():
    """
        MYT-323: partial objects and source-less callables fall back.
    """
    partial_logic = functools.partial(_double)
    outcome = _outcome(lambda: compile_logic(partial_logic))
    falls_back = not isinstance(outcome, str) and outcome[1] == "fallback"
    assert falls_back is True
    namespace: dict = {}
    exec("def ex(pdv):\n    pdv['y'] = 1\n", namespace)  # noqa: S102
    outcome = _outcome(lambda: compile_logic(namespace["ex"]))
    falls_back = not isinstance(outcome, str) and outcome[1] == "fallback"
    assert falls_back is True
    return


def test_myt324_boolop_short_circuits_and_returns_operand():
    """
        MYT-324: ``a or b`` / ``a and b`` yield the deciding operand; ``and``
        guards short-circuit.
    """
    rows = [{"a": 0, "b": 7}, {"a": 3, "b": 9}]
    for logic in (_or_value, _and_value):
        expected = _engine(rows, logic)
        runnable, _ = compile_logic(logic)
        same_ir = _engine(rows, runnable) == expected
        same_compiled = CompiledStep(logic).run(list(rows)) == expected
        assert same_ir is True
        assert same_compiled is True
    rows = [{"x": 0, "y": 5}, {"x": 1, "y": 5}]
    same = (_outcome(lambda: CompiledStep(_guarded_divide).run(list(rows)))
            == _outcome(lambda: _engine(rows, _guarded_divide)))
    assert same is True
    return


def test_myt699_vector_path_normalises_like_the_pdv():
    """
        MYT-699: bool results become 1/0 and retain variables are output.
    """
    rows = [{"x": 1}, {"x": 2}]
    out = CompiledStep(_compare).run(list(rows))
    ints = [type(r["hi"]) for r in out] == [int, int]
    assert ints is True
    same = (CompiledStep(_double, retain={"k": 5}).run([{"x": 1}])
            == _engine([{"x": 1}], _double, retain={"k": 5}))
    assert same is True
    return


def test_names_differing_only_in_case_fall_back_to_the_engine():
    """
        SAS variable names are case-insensitive: ``Y`` and ``y`` are one
        variable, so a step that mixes the spellings runs on the engine.
    """
    rows = [{"x": 1}, {"x": 2}]
    step = CompiledStep(_mixed_case)
    path, _, _ = step.plan(source_cols=["x"])
    same = path == "fallback" and step.run(list(rows)) == _engine(rows, _mixed_case)
    assert same is True
    return
