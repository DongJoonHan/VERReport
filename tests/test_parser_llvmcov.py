import json

import pytest

from verreport.model import Metric
from verreport.parsers import ParseError
from verreport.parsers.llvmcov import parse_coverage, parse_lcov, parse_summary_json


def _files(report):
    return {f.path: f for f in report.files}


def test_clean_unit_totals_match_llvm_totals(clean_reports):
    report = parse_summary_json(clean_reports / "unit" / "summary.json", "unit")
    totals = json.loads((clean_reports / "unit" / "summary.json").read_text())["data"][0]["totals"]
    for key in ("lines", "functions", "branches", "mcdc", "regions"):
        assert report.total(key) == Metric(totals[key]["covered"], totals[key]["count"]), key


def test_clean_paths_are_normalized(clean_reports):
    report = parse_summary_json(clean_reports / "tdd" / "summary.json", "tdd")
    assert "src/ecl/command_intake.c" in _files(report)
    assert _files(report)["include/ecl/ecl_types.h"].lines.percent is None  # 측정 대상 없음


def test_clean_function_details(clean_reports):
    report = parse_coverage(clean_reports / "tdd", "tdd")
    f = _files(report)["src/ecl/command_intake.c"]
    names = [fc.name for fc in f.function_details]
    # static 함수 이름에 붙은 "command_intake.c:" 접두어가 제거되고, 라인 순으로 정렬된다
    assert names == ["code_in_range", "command_is_valid", "take_first", "mark_extra", "ecl_command_intake"]
    assert sum(fc.covered for fc in f.function_details) == f.functions.covered


def test_violation_details(violation_reports):
    report = parse_coverage(violation_reports / "unit", "unit")
    f = _files(report)["src/clamp/clamp.c"]
    assert f.lines == Metric(8, 10)
    assert f.mcdc == Metric(1, 2)
    assert [(fc.name, fc.hits) for fc in f.function_details] == [("clamp", 7), ("clamp_unused", 0)]
    assert f.uncovered_lines == [12, 13]
    ctrl = _files(report)["src/ctrl/controller.c"]
    assert ctrl.mcdc == Metric(0, 0)  # summary에 mcdc 키가 없는 경우
    assert ctrl.branches.percent is None


def test_lcov_is_optional(tmp_path, violation_reports):
    (tmp_path / "summary.json").write_bytes((violation_reports / "unit" / "summary.json").read_bytes())
    report = parse_coverage(tmp_path, "unit")
    assert all(f.function_details == [] for f in report.files)


def test_not_llvm_export(tmp_path):
    p = tmp_path / "summary.json"
    p.write_text('{"foo": 1}', encoding="utf-8")
    with pytest.raises(ParseError, match="llvm-cov export"):
        parse_summary_json(p, "unit")


def test_broken_json(tmp_path):
    p = tmp_path / "summary.json"
    p.write_text("{", encoding="utf-8")
    with pytest.raises(ParseError, match="JSON 형식 오류"):
        parse_summary_json(p, "unit")


def test_broken_lcov(tmp_path):
    p = tmp_path / "lcov.info"
    p.write_text("SF:/workspace/a.c\nDA:x,y\n", encoding="utf-8")
    with pytest.raises(ParseError, match="lcov 형식 오류"):
        parse_lcov(p)
