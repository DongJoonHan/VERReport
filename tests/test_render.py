import json
import re
from datetime import datetime
from html.parser import HTMLParser

import pytest

from verreport.aggregate import build_report
from verreport.load import load_reports
from verreport.model import Metric, VerificationResult
from verreport.render import (
    ASSETS,
    PAGES,
    coverage_issue,
    line_ranges,
    message_summary,
    pct,
    render_report,
)


class _Collector(HTMLParser):
    """중복 id, data-parent가 가리키는 행의 존재, 차트 JSON을 확인하기 위한 간단한 수집기."""

    def __init__(self):
        super().__init__()
        self.ids: list[str] = []
        self.row_ids: set[str] = set()
        self.parents: list[str] = []
        self.links: list[str] = []
        self._in_chart = False
        self.charts: list[str] = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if "id" in a:
            self.ids.append(a["id"])
        if tag == "tr" and "data-id" in a:
            self.row_ids.add(a["data-id"])
            if a.get("data-parent"):
                self.parents.append(a["data-parent"])
        if tag in ("a", "link", "script") and (a.get("href") or a.get("src")):
            self.links.append(a.get("href") or a.get("src"))
        self._in_chart = tag == "script" and a.get("type") == "application/json"

    def handle_data(self, data):
        if self._in_chart:
            self.charts.append(data)

    def handle_endtag(self, tag):
        if tag == "script":
            self._in_chart = False


def _render(reports, tmp_path):
    report = build_report(load_reports(reports))
    render_report(report, tmp_path, generated_at=datetime(2026, 11, 27, 9, 0, 0))
    return report


@pytest.mark.parametrize("fixture", ["clean_reports", "violation_reports"])
def test_all_pages_and_assets_written(fixture, request, tmp_path):
    _render(request.getfixturevalue(fixture), tmp_path)
    for filename, _, _ in PAGES:
        assert (tmp_path / filename).is_file()
    for name in ASSETS:
        assert (tmp_path / "assets" / name).stat().st_size > 0


@pytest.mark.parametrize("fixture", ["clean_reports", "violation_reports"])
def test_pages_are_well_formed(fixture, request, tmp_path):
    _render(request.getfixturevalue(fixture), tmp_path)
    for filename, _, _ in PAGES:
        c = _Collector()
        c.feed((tmp_path / filename).read_text(encoding="utf-8"))
        assert len(c.ids) == len(set(c.ids)), f"{filename}: 중복 id"
        assert set(c.parents) <= c.row_ids, f"{filename}: 없는 부모 행 참조"
        for chart in c.charts:
            spec = json.loads(chart)
            assert spec["labels"] and spec["datasets"]
        # 외부 자원 없이 열려야 한다 (상대 경로만)
        assert not [u for u in c.links if re.match(r"^(https?:)?//", u)], filename


def test_dashboard_content(violation_reports, tmp_path):
    _render(violation_reports, tmp_path)
    html = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert "2026-11-26 22:10:05" in html  # 빌드 날짜/시간 (junit)
    assert "보고서 생성<b>2026-11-27 09:00:00" in html
    assert html.count("상세 결과 보기") == 4
    assert html.count('<canvas data-chart="chart-') == 4
    assert "integration 커버리지 결과 없음" in html


def test_clean_dashboard_has_no_cppcheck_chart(clean_reports, tmp_path):
    _render(clean_reports, tmp_path)
    html = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert 'data-chart="chart-cppcheck"' not in html
    assert "지적 0건" in html


def test_detail_pages_have_hierarchy(violation_reports, tmp_path):
    _render(violation_reports, tmp_path)
    cov = (tmp_path / "coverage.html").read_text(encoding="utf-8")
    assert 'data-level="2"' in cov and "clamp_unused" in cov and "미실행" in cov
    liz = (tmp_path / "lizard.html").read_text(encoding="utf-8")
    assert 'data-viol="viol ccn length"' in liz  # ctrl_both
    cpp = (tmp_path / "cppcheck.html").read_text(encoding="utf-8")
    assert 'data-severity="error"' in cpp and "nullPointer" in cpp
    tests = (tmp_path / "tests.html").read_text(encoding="utf-8")
    assert 'data-status="failed"' in tests and "Which is: 11" in tests


def test_html_is_escaped(tmp_path):
    from verreport.model import TestCase, TestStatus

    r = VerificationResult(tests=[TestCase("unit", "Fx", "<script>x</script>", TestStatus.FAILED, message="<b>")])
    render_report(build_report(r), tmp_path)
    html = (tmp_path / "tests.html").read_text(encoding="utf-8")
    assert "<script>x</script>" not in html
    assert "&lt;script&gt;x&lt;/script&gt;" in html


def test_empty_result_renders_no_data(tmp_path):
    render_report(build_report(VerificationResult()), tmp_path)
    for filename, _, tool in PAGES:
        html = (tmp_path / filename).read_text(encoding="utf-8")
        if tool is not None:
            assert "결과가 없습니다" in html


# ---------------------------------------------------------------- 필터


def test_pct_does_not_round_up_to_100():
    assert pct(Metric(9999, 10000)) == "99.9%"
    assert pct(Metric(5, 5)) == "100%"
    assert pct(Metric(0, 0)) == "–"


def test_line_ranges():
    assert line_ranges([9, 3, 4, 5, 11, 12]) == "3–5, 9, 11–12"
    assert line_ranges([]) == ""
    assert line_ranges(list(range(0, 40, 2)), limit=3) == "0, 2, 4 외 17구간"


def test_message_summary_skips_location_line():
    msg = "/workspace/test/a.cpp:23\nExpected equality of these values:\n  1\n"
    assert message_summary(msg) == "Expected equality of these values:"
    assert message_summary("segfault") == "segfault"
    assert message_summary("x" * 200, limit=10) == "x" * 9 + "…"


def test_coverage_issue():
    assert coverage_issue({"lines": Metric(1, 2)}) == "issue"
    assert coverage_issue({"lines": Metric(2, 2), "uncovered_lines": []}) == ""
    assert coverage_issue({"lines": Metric(0, 0), "uncovered_lines": [3]}) == "issue"
