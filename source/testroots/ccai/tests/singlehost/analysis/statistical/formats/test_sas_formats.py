"""
    Regression tests for formats, informats and the Missing singleton family
    following SAS behaviour (Mythos findings MYT-321, MYT-325, MYT-700).
"""

__author__ = "Code Craft AI LLC"
__copyright__ = "Copyright 2026, Code Craft AI LLC"


import copy
import pickle

from ccai.analysis.statistical.formats.dateinformat import DateInformat
from ccai.analysis.statistical.formats.formatregistry import format_value
from ccai.analysis.statistical.formats.informatregistry import input_value
from ccai.analysis.statistical.missing.missing import Missing
from ccai.analysis.statistical.missing.missingfactory import MISSING, missing


def _raises(fn, exc_type):
    try:
        fn()
        rtnval = False
    except exc_type:
        rtnval = True
    return rtnval


def test_myt321_plain_width_decimals_format_rounds_and_aligns():
    """
        MYT-321: the SAS ``w.d`` format rounds to d places and right-aligns
        in w columns: ``8.2`` writes 3.14159 as ``    3.14``.
    """
    same = format_value(3.14159, "8.2") == "    3.14"
    assert same is True
    same = format_value(-2, "5.") == "   -2"
    assert same is True
    return


def test_myt321_width_overflow_shifts_to_best_then_asterisks():
    """
        MYT-321: when the value does not fit ``w.d``, SAS shifts to
        ``BESTw.`` (fewer decimals, then E-notation) and writes asterisks when
        nothing fits.
    """
    same = format_value(12345678, "8.2") == "12345678"
    assert same is True
    same = format_value(123456789, "8.2") == "1.2346E8"
    assert same is True
    same = format_value(1e30, "3.") == "***"
    assert same is True
    return


def test_myt321_unparseable_format_spec_raises():
    """
        MYT-321: a spec the parser cannot read must not mean 'no format'.
    """
    raised = _raises(lambda: format_value(3.14159, "E8601DA10."), ValueError)
    assert raised is True
    return


def test_myt325_deepcopy_and_pickle_preserve_singletons():
    """
        MYT-325: copying ``.A`` must not retag the global MISSING.
    """
    try:
        copied = copy.deepcopy(missing("A"))
        shallow = copy.copy(missing("Z"))
        unpickled = pickle.loads(pickle.dumps(missing("B")))
        plain_ok = repr(MISSING) == "."
        copy_ok = copied is missing("A") and shallow is missing("Z")
        pickle_ok = unpickled is missing("B")
    finally:
        Missing._cache[""].tag = ""
        Missing._cache[""] = MISSING
    assert plain_ok is True
    assert copy_ok is True
    assert pickle_ok is True
    return


def test_myt700_date_informat_two_digit_year_uses_year_cutoff():
    """
        MYT-700: ``01JAN20`` with DATE7. is 01JAN2020 (YEARCUTOFF=1940)
        = SAS date 21915; ``01JAN40`` is 1940; an unknown informat raises.
    """
    same = input_value("01JAN20", "DATE7.") == 21915
    assert same is True
    same = input_value("01JAN40", "DATE7.") == -7305
    assert same is True
    raised = _raises(lambda: input_value("1,234", "COMMMA10."), KeyError)
    assert raised is True
    return


def test_myt700_date_informat_reads_one_digit_day_and_rejects_invalid_dates():
    """
        MYT-700: DATEw. reads ``1JAN2020``; an impossible date is invalid
        data (missing), as in SAS.
    """
    same = input_value("1JAN2020", "DATE9.") == 21915
    assert same is True
    invalid = input_value("31FEB2020", "DATE9.") is MISSING
    assert invalid is True
    return


def test_myt700_year_cutoff_is_configurable():
    """
        MYT-700: the YEARCUTOFF span can be changed per informat instance.
    """
    informat = DateInformat(yearcutoff=1926)
    same = informat("01JAN30", 7) == -10957
    assert same is True
    return
