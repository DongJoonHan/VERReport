import pytest

from verreport.aggregate import (
    GateConfig,
    ModuleResolver,
    Verdict,
    build_report,
    display_name,
    evaluate_gate,
)
from verreport.load import load_reports
from verreport.model import FunctionMetric, Metric, TestCase, TestStatus, Tool, VerificationResult


@pytest.fixture
def clean(clean_reports):
    return build_report(load_reports(clean_reports))


@pytest.fixture
def violations(violation_reports):
    return build_report(load_reports(violation_reports))


# ---------------------------------------------------------------- 모듈 분류


@pytest.mark.parametrize(
    "path,module",
    [
        ("src/ecl/controller.c", "ecl"),
        ("include/ecl/ecl_types.h", "ecl"),  # 헤더도 같은 모듈
        ("src/clamp.c", "src"),
        ("test/unit/clamp_test.cpp", "test"),
        ("tools/gen/x.py", "tools"),
        ("main.c", "(루트)"),
        ("/usr/include/stdio.h", "(외부)"),
        ("", "(위치 없음)"),
    ],
)
def test_default_modules(path, module):
    assert ModuleResolver()(path) == module


def test_module_rules_take_precedence():
    m = ModuleResolver([("src/ecl/rule_*", "rules"), ("test/integration/*", "it")])
    assert m("src/ecl/rule_engine.c") == "rules"
    assert m("src/ecl/controller.c") == "ecl"
    assert m("test/integration/a.cpp") == "it"


# ---------------------------------------------------------------- 게이트


def test_clean_gate_passes(clean):
    assert clean.gate.verdict is Verdict.PASS
    assert [c.verdict for c in clean.gate.checks] == [Verdict.PASS] * 5


def test_violation_gate(violations):
    g = violations.gate
    assert g.verdict is Verdict.FAIL
    verdicts = {c.label: c.verdict for c in g.checks}
    assert verdicts["unit MC/DC 커버리지 ≥ 100%"] is Verdict.FAIL
    assert verdicts["integration 함수 커버리지 ≥ 100%"] is Verdict.NO_DATA
    assert all(c.verdict is Verdict.FAIL for c in g.for_tool(Tool.CPPCHECK) + g.for_tool(Tool.LIZARD))


def _tests(*statuses):
    return [TestCase("unit", "Fx", f"t{i}", s) for i, s in enumerate(statuses)]


def test_skipped_fails_by_default_like_cc_tools():
    r = VerificationResult(tests=_tests(TestStatus.PASSED, TestStatus.SKIPPED))
    assert evaluate_gate(r, GateConfig()).for_tool(Tool.GTEST)[0].verdict is Verdict.FAIL
    assert evaluate_gate(r, GateConfig(allow_skipped_tests=True)).for_tool(Tool.GTEST)[0].verdict is Verdict.PASS


def test_zero_tests_fails():
    check = evaluate_gate(VerificationResult(tests=[]), GateConfig()).for_tool(Tool.GTEST)[0]
    assert check.verdict is Verdict.FAIL
    assert check.detail == "실행된 시험이 없음"


def test_no_data_when_nothing_failed():
    r = VerificationResult(tests=_tests(TestStatus.PASSED), cppcheck=[], lizard_functions=[], coverage=[])
    gate = evaluate_gate(r, GateConfig())
    assert gate.verdict is Verdict.NO_DATA  # 커버리지 결과 없음
    assert evaluate_gate(r, GateConfig(coverage={})).verdict is Verdict.PASS


def test_coverage_without_targets_passes(violation_reports):
    # controller.c만 보면 분기 count=0 → 해당 없음으로 통과 (cc_tools와 같음)
    result = load_reports(violation_reports)
    result.coverage[0].files = [f for f in result.coverage[0].files if f.path == "src/ctrl/controller.c"]
    check = evaluate_gate(result, GateConfig(coverage={"unit": {"branches": 100}})).checks[1]
    assert check.verdict is Verdict.PASS
    assert "해당 없음" in check.detail


def test_custom_thresholds_relax_gate(violation_reports):
    config = GateConfig(
        allow_skipped_tests=True, coverage={"unit": {"lines": 90}}, max_cppcheck=10, max_lizard=10
    )
    gate = build_report(load_reports(violation_reports), config).gate
    # 실패 시험 1건이 남아 있으므로 시험만 FAIL
    assert [c.tool for c in gate.checks if c.verdict is Verdict.FAIL] == [Tool.GTEST]


def test_lizard_thresholds_from_gate_config(violation_reports):
    rep = build_report(load_reports(violation_reports), GateConfig(max_ccn=20, max_length=200))
    assert rep.lizard.ccn_violations == rep.lizard.length_violations == 0
    assert rep.gate.for_tool(Tool.LIZARD)[0].verdict is Verdict.PASS


def test_lizard_xml_input_notes_length_not_judged():
    r = VerificationResult(lizard_functions=[FunctionMetric("f", "src/a.c", 1, ccn=1, nloc=500)])
    check = evaluate_gate(r, GateConfig()).for_tool(Tool.LIZARD)[0]
    assert check.verdict is Verdict.PASS
    assert "미판정" in check.detail


# ---------------------------------------------------------------- 시험 보기


def test_tests_view(violations):
    v = violations.tests
    assert v.totals == {"total": 5, "passed": 2, "failed": 1, "error": 0, "skipped": 2, "pass_rate": 40.0}
    unit = v.suites[0]
    assert unit.name == "unit"
    assert [(f.name, f.values["total"], f.values["failed"]) for f in unit.children] == [
        ("ClampTest", 3, 1), ("ControllerTest", 2, 0),
    ]
    assert [t.name for t in v.not_passed] == ["ReturnsUpperBound", "NotReadyYet", "DISABLED_Legacy"]


def test_tests_view_keeps_suite_order(clean):
    assert [s.name for s in clean.tests.suites] == ["tdd", "unit", "integration"]
    assert sum(s.values["total"] for s in clean.tests.suites) == 66


# ---------------------------------------------------------------- 커버리지 보기


def test_coverage_hierarchy(violations):
    cov = violations.coverage[0]
    assert [m.name for m in cov.modules] == ["clamp", "ctrl"]
    clamp = cov.modules[0]
    assert clamp.values["lines"] == Metric(8, 10)
    f = clamp.children[0]
    assert f.name == "src/clamp/clamp.c"
    assert f.values["uncovered_lines"] == [12, 13]
    assert [(fn.name, fn.values["covered"]) for fn in f.children] == [("clamp", True), ("clamp_unused", False)]
    assert cov.totals["lines"] == Metric(28, 30)


def test_module_totals_equal_suite_totals(clean):
    for cov in clean.coverage:
        for metric in ("lines", "functions", "branches", "mcdc"):
            total = Metric()
            for m in cov.modules:
                total = total + m.values[metric]
            assert total == cov.totals[metric]


# ---------------------------------------------------------------- Cppcheck 보기


def test_cppcheck_view(violations):
    v = violations.cppcheck
    assert v.total == 4
    assert list(v.by_severity) == ["error", "style", "performance", "information"]  # 심각도 순
    assert [m.name for m in v.modules] == ["clamp", "ctrl", "test", "(위치 없음)"]  # 특수 이름은 뒤로
    ctrl = v.modules[1]
    assert ctrl.values == {"count": 1, "by_severity": {"error": 1}}
    assert ctrl.children[0].items[0].rule_id == "nullPointer"


def test_cppcheck_clean(clean):
    assert clean.cppcheck.total == 0
    assert clean.cppcheck.modules == []


# ---------------------------------------------------------------- Lizard 보기


def test_lizard_view(violations):
    v = violations.lizard
    assert (v.function_count, v.ccn_violations, v.length_violations, v.violating_functions) == (6, 2, 2, 3)
    assert (v.worst_ccn, v.worst_length) == (14, 95)
    assert v.length_judged
    ctrl = next(m for m in v.modules if m.name == "ctrl")
    assert ctrl.values == {"functions": 4, "violations": 4, "max_ccn": 14, "max_length": 95}
    fns = {n.name: n.values for n in ctrl.children[0].children}
    assert fns["ctrl_both"]["violations"] == ["ccn", "length"]
    assert fns["edge"]["violations"] == []


def test_lizard_function_linked_to_coverage(violations):
    clamp = next(m for m in violations.lizard.modules if m.name == "clamp")
    fn = clamp.children[0].children[0]
    # Lizard는 선언 줄(3), lcov도 3이지만 이름으로 맞추므로 줄이 달라도 연결된다
    assert fn.values["coverage_hits"] == {"unit": 7}


def test_lizard_clean_links_static_functions(clean):
    ecl = next(m for m in clean.lizard.modules if m.name == "ecl")
    intake = next(f for f in ecl.children if f.name == "src/ecl/command_intake.c")
    code_in_range = intake.children[0]
    assert code_in_range.values["line"] == 21  # lcov FN은 22
    assert code_in_range.values["coverage_hits"]["unit"] == 100


def test_display_name_for_gtest_macro():
    fn = FunctionMetric("TEST", "t.cpp", 1, 1, 1, 1, signature="TEST( ClampTest , ReturnsLowerBound)")
    assert display_name(fn) == "TEST(ClampTest, ReturnsLowerBound)"
    assert display_name(FunctionMetric("clamp", "a.c", 1, 1, 1, 1, signature="clamp( int v)")) == "clamp"


# ---------------------------------------------------------------- 데이터 없음


def test_missing_tools_are_none_in_report():
    rep = build_report(VerificationResult())
    assert (rep.tests, rep.coverage, rep.cppcheck, rep.lizard) == (None, None, None, None)
    assert rep.gate.verdict is Verdict.NO_DATA
