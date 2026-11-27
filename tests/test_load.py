import os
import shutil
from datetime import datetime

from verreport.load import find_suites, load_reports
from verreport.model import TestStatus, Tool


def test_suite_order(clean_reports):
    assert find_suites(clean_reports) == ["tdd", "unit", "integration"]


def test_clean(clean_reports):
    r = load_reports(clean_reports)
    assert r.problems == []
    assert len(r.tests) == 66
    assert [c.suite for c in r.coverage] == ["tdd", "unit", "integration"]
    assert r.cppcheck == []
    assert len(r.lizard_functions) == 156  # lizard.csv 우선
    assert r.build.build_time == datetime(2026, 11, 27, 5, 6, 48, 923000)  # 가장 이른 junit
    assert r.build.build_time_source == "junit"
    assert all(r.available(t) for t in Tool)


def test_violations(violation_reports):
    r = load_reports(violation_reports)
    assert r.problems == []
    assert sum(t.status is TestStatus.FAILED for t in r.tests) == 1
    assert len(r.cppcheck) == 4
    assert len(r.lizard_functions) == 6


def test_falls_back_to_lizard_xml(tmp_path, clean_reports):
    shutil.copy(clean_reports / "lizard.xml", tmp_path)
    r = load_reports(tmp_path)
    assert len(r.lizard_functions) == 102
    assert any("lizard.xml" in p for p in r.problems)


def test_missing_tools_are_none(tmp_path, clean_reports):
    shutil.copy(clean_reports / "cppcheck.xml", tmp_path)
    r = load_reports(tmp_path)
    assert r.available(Tool.CPPCHECK)
    assert not r.available(Tool.GTEST)
    assert not r.available(Tool.COVERAGE)
    assert not r.available(Tool.LIZARD)
    assert r.build.build_time_source == "mtime"


def test_broken_report_is_recorded_not_raised(tmp_path, clean_reports):
    shutil.copytree(clean_reports, tmp_path / "r")
    (tmp_path / "r" / "unit" / "junit.xml").write_text("<testsuites>", encoding="utf-8")
    (tmp_path / "r" / "cppcheck.xml").write_text("", encoding="utf-8")
    r = load_reports(tmp_path / "r")
    assert r.cppcheck is None
    assert len(r.tests) == 13  # tdd 6 + integration 7, unit은 읽지 못함
    assert any(p.startswith("unit/junit.xml:") for p in r.problems)
    assert any(p.startswith("cppcheck.xml: 빈 파일") for p in r.problems)


def test_mtime_fallback_uses_newest_input(tmp_path, clean_reports):
    shutil.copy(clean_reports / "cppcheck.xml", tmp_path)
    shutil.copy(clean_reports / "lizard.csv", tmp_path)
    os.utime(tmp_path / "cppcheck.xml", (1_000_000_000, 1_000_000_000))
    os.utime(tmp_path / "lizard.csv", (1_700_000_000, 1_700_000_000))
    r = load_reports(tmp_path)
    assert r.build.build_time == datetime.fromtimestamp(1_700_000_000)


def test_empty_dir(tmp_path):
    r = load_reports(tmp_path)
    assert not any(r.available(t) for t in Tool)
    assert r.build.build_time is None
