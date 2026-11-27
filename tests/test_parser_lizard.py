import pytest

from verreport.model import FunctionMetric, Tool
from verreport.parsers import ParseError
from verreport.parsers.lizard import find_violations, parse_lizard_csv, parse_lizard_xml


def test_clean_csv(clean_reports):
    fns = parse_lizard_csv(clean_reports / "lizard.csv")
    assert len(fns) == 156
    first = fns[0]
    assert (first.name, first.file, first.line) == ("code_in_range", "src/ecl/command_intake.c", 21)
    assert (first.nloc, first.ccn, first.length) == (4, 3, 4)
    assert find_violations(fns) == []


def test_clean_xml(clean_reports):
    fns = parse_lizard_xml(clean_reports / "lizard.xml")
    assert len(fns) == 102  # <measure type="Function">의 item만 (type="File" 19개 제외)
    first = fns[0]
    assert (first.name, first.file, first.line, first.nloc, first.ccn) == (
        "code_in_range", "src/ecl/command_intake.c", 21, 4, 3,
    )
    assert first.length is None


def test_gtest_macro_keeps_signature(violation_reports):
    fns = parse_lizard_csv(violation_reports / "lizard.csv")
    test_fn = next(f for f in fns if f.name == "TEST")
    assert test_fn.signature == "TEST( ClampTest , ReturnsLowerBound)"


def test_violations(violation_reports):
    findings = find_violations(parse_lizard_csv(violation_reports / "lizard.csv"))
    got = [(f.function, f.rule_id) for f in findings]
    # ctrl_both는 두 기준 모두 위반, edge는 경계값(CCN 10, 80라인)이라 위반 아님
    assert got == [("ctrl_step", "ccn"), ("ctrl_table", "length"), ("ctrl_both", "ccn"), ("ctrl_both", "length")]
    assert all(f.tool is Tool.LIZARD for f in findings)
    assert findings[0].message == "순환복잡도 14 > 10"
    assert findings[1].message == "함수 길이 95라인 > 80"


def test_custom_thresholds(violation_reports):
    findings = find_violations(parse_lizard_csv(violation_reports / "lizard.csv"), max_ccn=15, max_length=200)
    assert findings == []


def test_length_unknown_is_not_judged():
    fn = FunctionMetric("f", "a.c", 1, ccn=1, nloc=500, length=None)
    assert find_violations([fn]) == []


def test_csv_header_is_skipped(tmp_path):
    p = tmp_path / "lizard.csv"
    p.write_text(
        "NLOC,CCN,token,PARAM,length,location,file,function,long_name,start,end\n"
        '4,3,40,3,4,"f@1-4@a.c","a.c","f","f( int a)",1,4\n',
        encoding="utf-8",
    )
    assert [f.name for f in parse_lizard_csv(p)] == ["f"]


def test_windows_paths(tmp_path):
    p = tmp_path / "lizard.csv"
    p.write_text('4,3,40,3,4,"f@1-4@src\\a.c","src\\a.c","f","f( int a)",1,4\n', encoding="utf-8")
    assert parse_lizard_csv(p)[0].file == "src/a.c"


def test_csv_too_few_columns(tmp_path):
    p = tmp_path / "lizard.csv"
    p.write_text("1,2,3\n", encoding="utf-8")
    with pytest.raises(ParseError, match="열 수 부족"):
        parse_lizard_csv(p)


def test_csv_not_numeric(tmp_path):
    p = tmp_path / "lizard.csv"
    p.write_text('x,3,40,3,4,"f@1-4@a.c","a.c","f","f()",1,4\n', encoding="utf-8")
    with pytest.raises(ParseError, match="숫자 형식 오류"):
        parse_lizard_csv(p)
