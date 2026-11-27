from datetime import datetime

import pytest

from verreport.model import TestStatus
from verreport.parsers import ParseError
from verreport.parsers.gtest import parse_junit


@pytest.mark.parametrize("suite,count", [("tdd", 6), ("unit", 53), ("integration", 7)])
def test_clean_all_passed(clean_reports, suite, count):
    report = parse_junit(clean_reports / suite / "junit.xml", suite)
    assert len(report.tests) == count
    assert all(t.status is TestStatus.PASSED for t in report.tests)
    assert all(t.suite == suite for t in report.tests)


def test_clean_fields(clean_reports):
    report = parse_junit(clean_reports / "tdd" / "junit.xml", "tdd")
    first = report.tests[0]
    assert first.full_name == "EclCoreTddTest.ValidSnapshotIsAllValid"
    assert first.file == "test/tdd/ecl_core_tdd_test.cpp"
    assert first.line == 39
    assert first.time_s == 0.0  # gtest의 "0." 표기
    assert report.timestamp == datetime(2026, 11, 27, 5, 6, 48, 923000)


def test_statuses(violation_reports):
    tests = {t.name: t for t in parse_junit(violation_reports / "unit" / "junit.xml", "unit").tests}
    assert tests["ReturnsLowerBound"].status is TestStatus.PASSED
    assert tests["ReturnsUpperBound"].status is TestStatus.FAILED
    assert tests["NotReadyYet"].status is TestStatus.SKIPPED
    assert tests["DISABLED_Legacy"].status is TestStatus.SKIPPED
    assert tests["ReturnsUpperBound"].time_s == pytest.approx(0.009)


def test_failure_message_from_cdata(violation_reports):
    tests = {t.name: t for t in parse_junit(violation_reports / "unit" / "junit.xml", "unit").tests}
    msg = tests["ReturnsUpperBound"].message
    assert msg.startswith("/workspace/test/unit/clamp_test.cpp:23")
    assert "Which is: 11" in msg


def test_error_element(tmp_path):
    p = tmp_path / "junit.xml"
    p.write_text(
        '<testsuite name="S" timestamp="2026-01-01T00:00:00">'
        '<testcase classname="S" name="Crash"><error message="segfault"/></testcase>'
        "</testsuite>",
        encoding="utf-8",
    )
    report = parse_junit(p, "unit")
    assert report.tests[0].status is TestStatus.ERROR
    assert report.tests[0].message == "segfault"
    assert report.timestamp == datetime(2026, 1, 1)


def test_empty_file(tmp_path):
    p = tmp_path / "junit.xml"
    p.write_text("", encoding="utf-8")
    with pytest.raises(ParseError, match="빈 파일"):
        parse_junit(p, "unit")


def test_broken_xml(tmp_path):
    p = tmp_path / "junit.xml"
    p.write_text("<testsuites><testsuite>", encoding="utf-8")
    with pytest.raises(ParseError, match="XML 형식 오류"):
        parse_junit(p, "unit")


def test_wrong_root(tmp_path):
    p = tmp_path / "junit.xml"
    p.write_text("<results/>", encoding="utf-8")
    with pytest.raises(ParseError, match="JUnit XML이 아님"):
        parse_junit(p, "unit")
