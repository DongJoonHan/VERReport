"""Lizard 파서와 기준 위반 판정.

- lizard.csv (권장): `lizard --csv` 결과. 함수 전체 라인 수(length)가 있어 라인 기준을 판정할 수 있다.
  열: NLOC, CCN, token, PARAM, length, location, file, function, long_name, start, end (헤더 없음)
- lizard.xml (대체): `lizard --xml` 결과. NCSS와 CCN만 있어 length는 None이 된다.
"""

from __future__ import annotations

import csv
import io
import re
from pathlib import Path

from ..model import Finding, FunctionMetric, Tool
from ..paths import PathNormalizer
from . import ParseError, parse_xml, read_text

DEFAULT_MAX_CCN = 10
DEFAULT_MAX_LENGTH = 80

_CSV_COLUMNS = 11


def parse_lizard_csv(path: Path, normalize: PathNormalizer | None = None) -> list[FunctionMetric]:
    normalize = normalize or PathNormalizer()
    functions: list[FunctionMetric] = []
    for row in csv.reader(io.StringIO(read_text(path))):
        if not row:
            continue
        if row[0].strip().upper() == "NLOC":  # 버전에 따라 헤더가 붙는 경우
            continue
        if len(row) < _CSV_COLUMNS:
            raise ParseError(path, f"Lizard CSV 열 수 부족 ({len(row)}개): {row!r}")
        try:
            nloc, ccn, _token, _param, length = (int(v) for v in row[:5])
            start = int(row[9])
        except ValueError as e:
            raise ParseError(path, f"Lizard CSV 숫자 형식 오류: {row!r}") from e
        functions.append(
            FunctionMetric(
                name=row[7], file=normalize(row[6]), line=start, ccn=ccn, nloc=nloc, length=length, signature=row[8]
            )
        )
    return functions


# "code_in_range(...) at src/ecl/command_intake.c:21"
_XML_ITEM = re.compile(r"^(?P<name>.*?)(?:\(\.\.\.\))? at (?P<file>.+):(?P<line>\d+)$")


def parse_lizard_xml(path: Path, normalize: PathNormalizer | None = None) -> list[FunctionMetric]:
    normalize = normalize or PathNormalizer()
    root = parse_xml(path)
    if root.tag != "cppncss":
        raise ParseError(path, f"Lizard XML이 아님 (루트 요소 <{root.tag}>)")
    functions: list[FunctionMetric] = []
    for measure in root.findall("measure"):
        if measure.get("type") != "Function":
            continue
        labels = [lb.text or "" for lb in measure.findall("labels/label")]
        try:
            i_ncss, i_ccn = labels.index("NCSS"), labels.index("CCN")
        except ValueError as e:
            raise ParseError(path, f"Lizard XML 라벨에 NCSS/CCN 없음: {labels}") from e
        for item in measure.findall("item"):
            m = _XML_ITEM.match(item.get("name", ""))
            values = [v.text or "" for v in item.findall("value")]
            if not m or len(values) <= max(i_ncss, i_ccn):
                raise ParseError(path, f"Lizard XML 항목 형식 오류: {item.get('name')!r}")
            functions.append(
                FunctionMetric(
                    name=m["name"],
                    file=normalize(m["file"]),
                    line=int(m["line"]),
                    ccn=int(values[i_ccn]),
                    nloc=int(values[i_ncss]),
                    length=None,
                )
            )
    return functions


def find_violations(
    functions: list[FunctionMetric],
    max_ccn: int = DEFAULT_MAX_CCN,
    max_length: int = DEFAULT_MAX_LENGTH,
) -> list[Finding]:
    """CCN > max_ccn, length > max_length 인 함수를 지적으로 만든다 (lizard -C/-L과 같은 판정).

    length가 없는 함수(XML 입력)는 라인 기준을 판정하지 않는다.
    """
    findings: list[Finding] = []
    for fn in functions:
        if fn.ccn > max_ccn:
            findings.append(
                Finding(Tool.LIZARD, "ccn", "warning", fn.file, fn.line,
                        f"순환복잡도 {fn.ccn} > {max_ccn}", function=fn.name)
            )
        if fn.length is not None and fn.length > max_length:
            findings.append(
                Finding(Tool.LIZARD, "length", "warning", fn.file, fn.line,
                        f"함수 길이 {fn.length}라인 > {max_length}", function=fn.name)
            )
    return findings
