import pytest

from verreport.model import Tool
from verreport.parsers import ParseError
from verreport.parsers.cppcheck import parse_cppcheck_xml


def test_clean_has_no_findings(clean_reports):
    assert parse_cppcheck_xml(clean_reports / "cppcheck.xml") == []


def test_violations(violation_reports):
    findings = parse_cppcheck_xml(violation_reports / "cppcheck.xml")
    assert [(f.rule_id, f.severity) for f in findings] == [
        ("nullPointer", "error"),
        ("variableScope", "style"),
        ("passedByValue", "performance"),
        ("toomanyconfigs", "information"),
    ]
    null = findings[0]
    assert null.tool is Tool.CPPCHECK
    assert (null.file, null.line) == ("src/ctrl/controller.c", 14)  # 첫 location = 지적 위치
    assert "Be careful" in findings[1].message  # verbose 우선


def test_finding_without_location(violation_reports):
    last = parse_cppcheck_xml(violation_reports / "cppcheck.xml")[-1]
    assert (last.file, last.line) == ("", None)


def test_rejects_xml_version_1(tmp_path):
    p = tmp_path / "cppcheck.xml"
    p.write_text('<results><error file="a.c" line="1" id="x" severity="style" msg="m"/></results>', encoding="utf-8")
    with pytest.raises(ParseError, match="version 2"):
        parse_cppcheck_xml(p)


def test_empty_file(tmp_path):
    p = tmp_path / "cppcheck.xml"
    p.write_text("\n", encoding="utf-8")
    with pytest.raises(ParseError, match="빈 파일"):
        parse_cppcheck_xml(p)
