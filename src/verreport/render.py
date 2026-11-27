"""Report를 정적 HTML(대시보드 + 도구별 상세 페이지)로 렌더링한다.

출력 디렉터리 구조:
    index.html, tests.html, coverage.html, cppcheck.html, lizard.html
    assets/verreport.css, assets/verreport.js, assets/chart.umd.min.js (Chart.js, MIT)

외부 네트워크 없이 열리도록 모든 자원을 출력에 복사한다.
"""

from __future__ import annotations

import re
import shutil
from datetime import datetime
from importlib import resources
from pathlib import Path
from typing import Any

from jinja2 import Environment, PackageLoader, StrictUndefined, select_autoescape

from . import __version__
from .aggregate import COVERAGE_METRICS, CppcheckView, CoverageView, LizardView, Report, TestsView, Verdict
from .model import Metric, TestStatus, Tool

PAGES = [
    ("index.html", "대시보드", None),
    ("tests.html", "Google Test", Tool.GTEST),
    ("coverage.html", "커버리지", Tool.COVERAGE),
    ("cppcheck.html", "Cppcheck", Tool.CPPCHECK),
    ("lizard.html", "Lizard", Tool.LIZARD),
]
ASSETS = ("verreport.css", "verreport.js", "chart.umd.min.js")

SUITE_LABELS = {"tdd": "TDD", "unit": "단위", "integration": "통합", "system": "시스템"}
METRIC_LABELS = {"lines": "라인", "functions": "함수", "branches": "분기", "mcdc": "MC/DC", "regions": "영역"}
CHART_METRICS = ("lines", "functions", "branches", "mcdc")
VERDICT_LABELS = {Verdict.PASS: "통과", Verdict.FAIL: "실패", Verdict.NO_DATA: "데이터 없음"}
STATUS_LABELS = {
    TestStatus.PASSED: "통과", TestStatus.FAILED: "실패", TestStatus.ERROR: "오류", TestStatus.SKIPPED: "스킵",
}
# 상태 색은 의미(좋음/나쁨)를 가질 때만 쓴다. CSS 변수 이름으로 넘기고 JS가 현재 테마 값으로 바꾼다.
STATUS_COLORS = {
    TestStatus.PASSED: "--status-good", TestStatus.FAILED: "--status-critical",
    TestStatus.ERROR: "--status-serious", TestStatus.SKIPPED: "--status-warning",
}


# ---------------------------------------------------------------- 템플릿 필터


def pct(m: Metric | None) -> str:
    if m is None or m.percent is None:
        return "–"
    p = m.percent
    return "100%" if m.covered == m.count else f"{min(p, 99.9):.1f}%"  # 99.95%를 100%로 반올림하지 않는다


def pct_value(m: Metric | None) -> float | None:
    return None if m is None or m.percent is None else round(m.percent, 2)


def fmt_dt(value: datetime | None) -> str:
    if value is None:
        return "–"
    text = value.strftime("%Y-%m-%d %H:%M:%S")
    return f"{text} {value.strftime('%Z')}".strip() if value.tzinfo else text


def line_ranges(lines: list[int], limit: int = 12) -> str:
    """[3,4,5,9] → "3–5, 9". 구간이 많으면 limit개까지 보이고 나머지는 개수만."""
    ranges: list[str] = []
    start = prev = None
    for n in sorted(lines):
        if start is None:
            start = prev = n
        elif n == prev + 1:
            prev = n
        else:
            ranges.append(f"{start}–{prev}" if start != prev else str(start))
            start = prev = n
    if start is not None:
        ranges.append(f"{start}–{prev}" if start != prev else str(start))
    if len(ranges) > limit:
        return ", ".join(ranges[:limit]) + f" 외 {len(ranges) - limit}구간"
    return ", ".join(ranges)


def coverage_issue(values: dict[str, Any]) -> str:
    """커버리지 파일 행이 미달(측정 대상 중 미실행 존재)이면 "issue"."""
    if values.get("uncovered_lines"):
        return "issue"
    return "issue" if any(isinstance(m, Metric) and m.missed for m in values.values()) else ""


_LOCATION_LINE = re.compile(r"^\S+:\d+$")


def message_summary(message: str, limit: int = 120) -> str:
    """gtest 메시지의 첫 줄은 보통 "파일:라인"이라 정보가 없으므로, 그 줄을 건너뛴 첫 내용 줄을 쓴다."""
    lines = [ln.strip() for ln in message.splitlines() if ln.strip()]
    content = [ln for ln in lines if not _LOCATION_LINE.match(ln)]
    first = (content or lines or [""])[0]
    return first if len(first) <= limit else first[: limit - 1] + "…"


def suite_label(suite: str) -> str:
    label = SUITE_LABELS.get(suite)
    return f"{label} ({suite})" if label else suite


def _env() -> Environment:
    env = Environment(
        loader=PackageLoader("verreport", "templates"),
        autoescape=select_autoescape(["html"]),
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
    )
    env.filters.update(
        pct=pct, pct_value=pct_value, dt=fmt_dt, line_ranges=line_ranges, suite_label=suite_label,
        coverage_issue=coverage_issue, message_summary=message_summary,
        metric_label=lambda k: METRIC_LABELS.get(k, k),
        verdict_label=lambda v: VERDICT_LABELS.get(v, "판정 없음") if v else "판정 없음",
        status_label=lambda s: STATUS_LABELS[s],
    )
    return env


# ---------------------------------------------------------------- 차트 데이터


def tool_verdict(report: Report, tool: Tool) -> Verdict | None:
    """도구별 판정. 해당 도구 기준이 하나도 없으면 None("판정 없음")."""
    checks = report.gate.for_tool(tool)
    if not checks:
        return None
    verdicts = {c.verdict for c in checks}
    if Verdict.FAIL in verdicts:
        return Verdict.FAIL
    if Verdict.NO_DATA in verdicts:
        return Verdict.NO_DATA
    return Verdict.PASS


def tests_chart(view: TestsView) -> dict[str, Any]:
    """단계별 시험 결과: 가로 누적 막대 (상태 색)."""
    return {
        "kind": "stacked-h",
        "labels": [suite_label(s.name) for s in view.suites],
        "datasets": [
            {"label": STATUS_LABELS[st], "color": STATUS_COLORS[st],
             "data": [s.values[st.value] for s in view.suites]}
            for st in (TestStatus.PASSED, TestStatus.FAILED, TestStatus.ERROR, TestStatus.SKIPPED)
        ],
        "unit": "건",
    }


def coverage_chart(views: list[CoverageView]) -> dict[str, Any]:
    """지표별 단계 비교: 묶음 막대. 단계는 고정 순서의 범주 색 (단계 3개까지 모든 쌍 검증됨)."""
    return {
        "kind": "grouped",
        "labels": [METRIC_LABELS[m] for m in CHART_METRICS],
        "datasets": [
            {"label": suite_label(v.suite), "color": f"--series-{i + 1}",
             "data": [pct_value(v.totals[m]) for m in CHART_METRICS]}
            for i, v in enumerate(views[:8])
        ],
        "unit": "%",
        "max": 100,
    }


def cppcheck_chart(view: CppcheckView) -> dict[str, Any]:
    return {
        "kind": "bar-h",
        "labels": list(view.by_severity),
        "datasets": [{"label": "지적", "color": "--series-1", "data": list(view.by_severity.values())}],
        "unit": "건",
    }


def lizard_chart(view: LizardView, functions_ccn: list[int]) -> dict[str, Any]:
    """CCN 분포: 1..기준은 값별, 기준 초과는 구간으로. 기준 초과 막대만 critical 상태 색으로 강조."""
    edges = [(n, n, str(n)) for n in range(1, view.max_ccn + 1)]
    m = view.max_ccn
    edges += [(m + 1, m + 5, f"{m + 1}–{m + 5}"), (m + 6, m + 10, f"{m + 6}–{m + 10}"), (m + 11, 10**9, f"{m + 11}+")]
    counts = [sum(lo <= c <= hi for c in functions_ccn) for lo, hi, _ in edges]
    colors = ["--series-1" if lo <= m else "--status-critical" for lo, _, _ in edges]
    return {
        "kind": "histogram",
        "labels": [label for _, _, label in edges],
        "datasets": [{"label": "함수 수", "color": colors, "data": counts}],
        "unit": "개",
        "xTitle": "순환복잡도(CCN)",
    }


def _lizard_ccns(view: LizardView) -> list[int]:
    return [fn.values["ccn"] for m in view.modules for f in m.children for fn in f.children]


# ---------------------------------------------------------------- 렌더링


def render_report(report: Report, out_dir: Path, *, generated_at: datetime | None = None) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    env = _env()
    charts = {
        "tests": tests_chart(report.tests) if report.tests else None,
        "coverage": coverage_chart(report.coverage) if report.coverage else None,
        "cppcheck": cppcheck_chart(report.cppcheck) if report.cppcheck and report.cppcheck.total else None,
        "lizard": lizard_chart(report.lizard, _lizard_ccns(report.lizard)) if report.lizard else None,
    }
    common = {
        "report": report,
        "build": report.build,
        "gate": report.gate,
        "Verdict": Verdict,
        "Tool": Tool,
        "TestStatus": TestStatus,
        "tool_verdict": lambda tool: tool_verdict(report, tool),
        "charts": charts,
        "pages": PAGES,
        "version": __version__,
        "generated_at": fmt_dt((generated_at or datetime.now()).replace(microsecond=0)),
        "coverage_metrics": COVERAGE_METRICS,
    }
    written: list[Path] = []
    for filename, title, tool in PAGES:
        html = env.get_template(filename).render(common, page=filename, title=title, tool=tool)
        path = out_dir / filename
        path.write_text(html, encoding="utf-8")
        written.append(path)

    assets_dir = out_dir / "assets"
    assets_dir.mkdir(exist_ok=True)
    source = resources.files("verreport") / "assets"
    for name in ASSETS:
        with resources.as_file(source / name) as src:
            shutil.copyfile(src, assets_dir / name)
            written.append(assets_dir / name)
    return written
