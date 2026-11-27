"""VerificationResult를 화면에 쓸 요약(view)과 모듈 → 파일 → 함수 계층 트리로 집계하고, 게이트를 판정한다.

렌더러(템플릿)는 이 모듈의 Report만 본다. 계층은 공통 Node 트리로 표현하며,
각 Node.values에 그 단계의 소계(열 값)를, 말단 Node.items에 원본 레코드를 담는다.
"""

from __future__ import annotations

import fnmatch
import re
from collections import Counter
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Iterable, TypeVar

from .model import (
    BuildInfo,
    CoverageReport,
    FileCoverage,
    Finding,
    FunctionMetric,
    Metric,
    TestCase,
    TestStatus,
    Tool,
    VerificationResult,
)
from .parsers.lizard import DEFAULT_MAX_CCN, DEFAULT_MAX_LENGTH, find_violations

T = TypeVar("T")

COVERAGE_METRICS = ("lines", "functions", "branches", "mcdc", "regions")
SEVERITY_ORDER = ("error", "warning", "style", "performance", "portability", "information")

# ---------------------------------------------------------------- 모듈 분류


class ModuleResolver:
    """파일 경로 → 모듈 이름.

    rules: (fnmatch 패턴, 모듈 이름) 목록. 앞의 규칙부터 비교하고, 맞는 규칙이 없으면 기본 규칙을 쓴다.
    기본 규칙:
      src/<m>/..., include/<m>/..., lib/<m>/...  → <m>   (같은 모듈의 소스와 헤더를 묶는다)
      src/a.c 처럼 바로 아래 파일                → "src" / "include" / "lib"
      test/..., tests/...                        → "test"
      그 밖의 <dir>/...                          → <dir>
    """

    SOURCE_ROOTS = ("src", "include", "lib")
    TEST_ROOTS = ("test", "tests")
    NO_LOCATION = "(위치 없음)"
    EXTERNAL = "(외부)"
    ROOT = "(루트)"

    def __init__(self, rules: Iterable[tuple[str, str]] = ()):
        self.rules = list(rules)

    def __call__(self, path: str) -> str:
        if not path:
            return self.NO_LOCATION
        for pattern, module in self.rules:
            if fnmatch.fnmatchcase(path, pattern):
                return module
        if path.startswith("/") or re.match(r"^[A-Za-z]:/", path):
            return self.EXTERNAL
        parts = path.split("/")
        if parts[0] in self.SOURCE_ROOTS:
            return parts[1] if len(parts) >= 3 else parts[0]
        if parts[0] in self.TEST_ROOTS:
            return "test"
        return parts[0] if len(parts) >= 2 else self.ROOT


# ---------------------------------------------------------------- 공통 트리


@dataclass
class Node:
    level: str  # "module" | "file" | "function" | "suite" | "fixture"
    name: str
    values: dict[str, Any] = field(default_factory=dict)
    children: list[Node] = field(default_factory=list)
    items: list[Any] = field(default_factory=list)


def _group(items: Iterable[T], key: Callable[[T], str]) -> dict[str, list[T]]:
    """key별로 묶고 key 이름순으로 정렬한다. (특수 이름 "(…)"은 뒤로)"""
    groups: dict[str, list[T]] = {}
    for it in items:
        groups.setdefault(key(it), []).append(it)
    return dict(sorted(groups.items(), key=lambda kv: (kv[0].startswith("("), kv[0])))


# ---------------------------------------------------------------- Google Test


def _status_counts(tests: Iterable[TestCase]) -> dict[str, Any]:
    c = Counter(t.status for t in tests)
    total = sum(c.values())
    passed = c[TestStatus.PASSED]
    return {
        "total": total,
        "passed": passed,
        "failed": c[TestStatus.FAILED],
        "error": c[TestStatus.ERROR],
        "skipped": c[TestStatus.SKIPPED],
        "pass_rate": passed * 100.0 / total if total else None,
    }


@dataclass
class TestsView:
    __test__ = False  # pytest 수집 대상 아님

    totals: dict[str, Any]
    time_s: float
    suites: list[Node]  # suite → fixture → items(TestCase)
    not_passed: list[TestCase]


def build_tests_view(tests: list[TestCase]) -> TestsView:
    suites: list[Node] = []
    order = list(dict.fromkeys(t.suite for t in tests))  # 로더가 정한 단계 순서 유지
    for suite in order:
        in_suite = [t for t in tests if t.suite == suite]
        fixtures = [
            Node("fixture", fx, _status_counts(cases) | {"time_s": sum(t.time_s for t in cases)}, items=cases)
            for fx, cases in _group(in_suite, lambda t: t.fixture).items()
        ]
        suites.append(
            Node("suite", suite, _status_counts(in_suite) | {"time_s": sum(t.time_s for t in in_suite)},
                 children=fixtures)
        )
    return TestsView(
        totals=_status_counts(tests),
        time_s=sum(t.time_s for t in tests),
        suites=suites,
        not_passed=[t for t in tests if t.status is not TestStatus.PASSED],
    )


# ---------------------------------------------------------------- 커버리지


def _metrics_of(files: Iterable[FileCoverage]) -> dict[str, Metric]:
    totals = {m: Metric() for m in COVERAGE_METRICS}
    for f in files:
        for m in COVERAGE_METRICS:
            totals[m] = totals[m] + getattr(f, m)
    return totals


@dataclass
class CoverageView:
    suite: str
    totals: dict[str, Metric]
    modules: list[Node]  # module → file → function


def build_coverage_view(report: CoverageReport, modules: ModuleResolver) -> CoverageView:
    module_nodes = []
    for module, files in _group(report.files, lambda f: modules(f.path)).items():
        file_nodes = []
        for f in sorted(files, key=lambda f: f.path):
            fn_nodes = [
                Node("function", fc.name, {"line": fc.line, "hits": fc.hits, "covered": fc.covered})
                for fc in f.function_details
            ]
            file_nodes.append(
                Node("file", f.path, _metrics_of([f]) | {"uncovered_lines": f.uncovered_lines}, children=fn_nodes)
            )
        module_nodes.append(Node("module", module, _metrics_of(files), children=file_nodes))
    return CoverageView(report.suite, _metrics_of(report.files), module_nodes)


# ---------------------------------------------------------------- Cppcheck


def _severity_counts(findings: Iterable[Finding]) -> dict[str, int]:
    c = Counter(f.severity for f in findings)
    ordered = {s: c[s] for s in SEVERITY_ORDER if c[s]}
    ordered.update({s: n for s, n in sorted(c.items()) if s not in ordered})
    return ordered


@dataclass
class CppcheckView:
    total: int
    by_severity: dict[str, int]
    by_rule: list[tuple[str, str, int]]  # (rule_id, severity, 건수), 건수 내림차순
    modules: list[Node]  # module → file → items(Finding)


def build_cppcheck_view(findings: list[Finding], modules: ModuleResolver) -> CppcheckView:
    rules = Counter((f.rule_id, f.severity) for f in findings)
    module_nodes = []
    for module, in_module in _group(findings, lambda f: modules(f.file)).items():
        file_nodes = [
            Node("file", path or ModuleResolver.NO_LOCATION,
                 {"count": len(fs), "by_severity": _severity_counts(fs)},
                 items=sorted(fs, key=lambda f: (f.line or 0, f.rule_id)))
            for path, fs in _group(in_module, lambda f: f.file).items()
        ]
        module_nodes.append(
            Node("module", module, {"count": len(in_module), "by_severity": _severity_counts(in_module)},
                 children=file_nodes)
        )
    return CppcheckView(
        total=len(findings),
        by_severity=_severity_counts(findings),
        by_rule=sorted(((r, s, n) for (r, s), n in rules.items()), key=lambda x: (-x[2], x[0])),
        modules=module_nodes,
    )


# ---------------------------------------------------------------- Lizard

_GTEST_MACROS = {"TEST", "TEST_F", "TEST_P", "TYPED_TEST", "TYPED_TEST_P"}


def display_name(fn: FunctionMetric) -> str:
    """gtest 매크로는 name이 모두 "TEST"이므로 시그니처로 보여준다: "TEST(Fx, Works)"."""
    if fn.name in _GTEST_MACROS and fn.signature:
        sig = re.sub(r"\s*([(),])\s*", r"\1", fn.signature).replace(",", ", ")
        return sig
    return fn.name


@dataclass
class LizardView:
    max_ccn: int
    max_length: int
    length_judged: bool  # False면 입력(XML)에 함수 길이가 없어 라인 기준을 판정하지 않음
    function_count: int
    ccn_violations: int
    length_violations: int
    violating_functions: int
    worst_ccn: int | None
    worst_length: int | None
    findings: list[Finding]
    modules: list[Node]  # module → file → function (모든 함수, values["violations"]에 위반 사유)


def build_lizard_view(
    functions: list[FunctionMetric],
    modules: ModuleResolver,
    coverage: list[CoverageReport] | None = None,
    max_ccn: int = DEFAULT_MAX_CCN,
    max_length: int = DEFAULT_MAX_LENGTH,
) -> LizardView:
    findings = find_violations(functions, max_ccn, max_length)
    by_fn: dict[tuple[str, str, int | None], list[Finding]] = {}
    for f in findings:
        by_fn.setdefault((f.file, f.function, f.line), []).append(f)

    # 커버리지와 함수 단위 대조: 시작 줄이 도구마다 다르므로(선언 줄 vs 본문 줄) 파일+이름으로 맞춘다.
    hits: dict[tuple[str, str], dict[str, int]] = {}
    for report in coverage or []:
        for fc_file in report.files:
            for fc in fc_file.function_details:
                hits.setdefault((fc_file.path, fc.name), {})[report.suite] = fc.hits

    def fn_node(fn: FunctionMetric) -> Node:
        v = by_fn.get((fn.file, fn.name, fn.line), [])
        return Node("function", display_name(fn), {
            "line": fn.line, "ccn": fn.ccn, "nloc": fn.nloc, "length": fn.length,
            "violations": [f.rule_id for f in v], "messages": [f.message for f in v],
            "coverage_hits": hits.get((fn.file, fn.name), {}),
        })

    def summary(fns: list[FunctionMetric]) -> dict[str, Any]:
        nodes = [fn_node(fn) for fn in fns]
        return {
            "functions": len(fns),
            "violations": sum(len(n.values["violations"]) for n in nodes),
            "max_ccn": max((fn.ccn for fn in fns), default=None),
            "max_length": max((fn.length for fn in fns if fn.length is not None), default=None),
        }

    module_nodes = []
    for module, in_module in _group(functions, lambda fn: modules(fn.file)).items():
        file_nodes = [
            Node("file", path, summary(fns), children=[fn_node(fn) for fn in sorted(fns, key=lambda x: x.line or 0)])
            for path, fns in _group(in_module, lambda fn: fn.file).items()
        ]
        module_nodes.append(Node("module", module, summary(in_module), children=file_nodes))

    lengths = [fn.length for fn in functions if fn.length is not None]
    return LizardView(
        max_ccn=max_ccn,
        max_length=max_length,
        length_judged=bool(functions) and len(lengths) == len(functions),
        function_count=len(functions),
        ccn_violations=sum(f.rule_id == "ccn" for f in findings),
        length_violations=sum(f.rule_id == "length" for f in findings),
        violating_functions=len(by_fn),
        worst_ccn=max((fn.ccn for fn in functions), default=None),
        worst_length=max(lengths, default=None),
        findings=findings,
        modules=module_nodes,
    )


# ---------------------------------------------------------------- 게이트


class Verdict(str, Enum):
    PASS = "pass"
    FAIL = "fail"
    NO_DATA = "no_data"


@dataclass(frozen=True)
class GateCheck:
    tool: Tool
    label: str
    verdict: Verdict
    detail: str
    scope: str = ""  # 커버리지 기준의 대상 단계(suite)


@dataclass
class GateConfig:
    """게이트 기준. 기본값은 ClaudeClang CLAUDE.md 2절."""

    allow_skipped_tests: bool = False  # cc_tools tests: 건너뜀/비활성도 미달
    coverage: dict[str, dict[str, float]] = field(
        default_factory=lambda: {"unit": {"mcdc": 100.0}, "integration": {"functions": 100.0}}
    )
    max_cppcheck: int = 0
    max_lizard: int = 0
    max_ccn: int = DEFAULT_MAX_CCN
    max_length: int = DEFAULT_MAX_LENGTH


@dataclass
class GateResult:
    checks: list[GateCheck]

    @property
    def verdict(self) -> Verdict:
        verdicts = {c.verdict for c in self.checks}
        if Verdict.FAIL in verdicts:
            return Verdict.FAIL
        if not self.checks or Verdict.NO_DATA in verdicts:
            return Verdict.NO_DATA
        return Verdict.PASS

    def for_tool(self, tool: Tool) -> list[GateCheck]:
        return [c for c in self.checks if c.tool is tool]


_METRIC_LABELS = {"lines": "라인", "functions": "함수", "branches": "분기", "mcdc": "MC/DC", "regions": "영역"}


def evaluate_gate(result: VerificationResult, config: GateConfig) -> GateResult:
    checks: list[GateCheck] = []

    # 시험 성공률
    if result.tests is None:
        checks.append(GateCheck(Tool.GTEST, "시험 성공률 100%", Verdict.NO_DATA, "시험 결과 없음"))
    else:
        c = _status_counts(result.tests)
        bad = c["failed"] + c["error"] + (0 if config.allow_skipped_tests else c["skipped"])
        if c["total"] == 0:
            verdict, detail = Verdict.FAIL, "실행된 시험이 없음"
        else:
            verdict = Verdict.FAIL if bad else Verdict.PASS
            detail = f"{c['total']}건 중 통과 {c['passed']}, 실패 {c['failed']}, 오류 {c['error']}, 스킵 {c['skipped']}"
        checks.append(GateCheck(Tool.GTEST, "시험 성공률 100%", verdict, detail))

    # 커버리지 기준 (단계별)
    reports = {r.suite: r for r in result.coverage or []}
    for suite, required in config.coverage.items():
        for metric, threshold in required.items():
            label = f"{suite} {_METRIC_LABELS.get(metric, metric)} 커버리지 ≥ {threshold:g}%"
            report = reports.get(suite)
            if report is None:
                checks.append(GateCheck(Tool.COVERAGE, label, Verdict.NO_DATA, f"{suite} 커버리지 결과 없음", suite))
                continue
            m = report.total(metric)
            if m.percent is None:
                checks.append(GateCheck(Tool.COVERAGE, label, Verdict.PASS, "측정 대상 없음 (해당 없음)", suite))
            else:
                ok = m.percent + 1e-9 >= threshold
                checks.append(GateCheck(Tool.COVERAGE, label, Verdict.PASS if ok else Verdict.FAIL,
                                        f"{m.percent:.2f}% ({m.covered}/{m.count})", suite))

    # Cppcheck
    label = f"Cppcheck 지적 ≤ {config.max_cppcheck}건"
    if result.cppcheck is None:
        checks.append(GateCheck(Tool.CPPCHECK, label, Verdict.NO_DATA, "Cppcheck 결과 없음"))
    else:
        n = len(result.cppcheck)
        checks.append(GateCheck(Tool.CPPCHECK, label, Verdict.PASS if n <= config.max_cppcheck else Verdict.FAIL,
                                f"지적 {n}건"))

    # Lizard
    label = f"Lizard 위반 ≤ {config.max_lizard}건 (CCN ≤ {config.max_ccn}, 함수 ≤ {config.max_length}라인)"
    if result.lizard_functions is None:
        checks.append(GateCheck(Tool.LIZARD, label, Verdict.NO_DATA, "Lizard 결과 없음"))
    else:
        n = len(find_violations(result.lizard_functions, config.max_ccn, config.max_length))
        detail = f"위반 {n}건"
        if any(fn.length is None for fn in result.lizard_functions):
            detail += " (함수 길이 미판정: lizard.csv 없음)"
        checks.append(GateCheck(Tool.LIZARD, label, Verdict.PASS if n <= config.max_lizard else Verdict.FAIL,
                                detail))

    return GateResult(checks)


# ---------------------------------------------------------------- 전체


@dataclass
class Report:
    build: BuildInfo
    gate: GateResult
    tests: TestsView | None
    coverage: list[CoverageView] | None
    cppcheck: CppcheckView | None
    lizard: LizardView | None
    problems: list[str]


def build_report(
    result: VerificationResult,
    gate_config: GateConfig | None = None,
    modules: ModuleResolver | None = None,
) -> Report:
    gate_config = gate_config or GateConfig()
    modules = modules or ModuleResolver()
    lizard = None
    if result.lizard_functions is not None:
        lizard = build_lizard_view(
            result.lizard_functions, modules, result.coverage, gate_config.max_ccn, gate_config.max_length
        )
    return Report(
        build=result.build,
        gate=evaluate_gate(result, gate_config),
        tests=build_tests_view(result.tests) if result.tests is not None else None,
        coverage=[build_coverage_view(r, modules) for r in result.coverage] if result.coverage is not None else None,
        cppcheck=build_cppcheck_view(result.cppcheck, modules) if result.cppcheck is not None else None,
        lizard=lizard,
        problems=list(result.problems),
    )
