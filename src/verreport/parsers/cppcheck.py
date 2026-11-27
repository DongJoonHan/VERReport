"""Cppcheck XML(--xml --xml-version=2) 파서."""

from __future__ import annotations

from pathlib import Path

from ..model import Finding, Tool
from ..paths import PathNormalizer
from . import ParseError, parse_xml


def parse_cppcheck_xml(path: Path, normalize: PathNormalizer | None = None) -> list[Finding]:
    normalize = normalize or PathNormalizer()
    root = parse_xml(path)
    if root.tag != "results":
        raise ParseError(path, f"Cppcheck XML이 아님 (루트 요소 <{root.tag}>)")
    if root.get("version") != "2":
        raise ParseError(path, "Cppcheck XML version 2가 아님 (--xml-version=2 필요)")
    errors = root.find("errors")
    if errors is None:
        raise ParseError(path, "<errors> 요소 없음")

    findings: list[Finding] = []
    for err in errors.findall("error"):
        # 여러 위치가 있는 지적(예: nullPointer)은 첫 location이 지적 위치이고,
        # 나머지는 경로 설명(info)이다. 텍스트 출력의 {file}:{line}과 같은 위치다.
        loc = err.find("location")
        file = normalize(loc.get("file", "")) if loc is not None else ""
        line = None
        if loc is not None and loc.get("line", "").isdigit():
            line = int(loc.get("line"))
        findings.append(
            Finding(
                tool=Tool.CPPCHECK,
                rule_id=err.get("id", ""),
                severity=err.get("severity", ""),
                file=file,
                line=line,
                message=err.get("verbose") or err.get("msg", ""),
            )
        )
    return findings
