"""LLVM 소스 기반 커버리지 파서.

- summary.json : `llvm-cov export -summary-only` 결과. 파일 단위 line/function/branch/MC-DC/region 수치.
- lcov.info    : `llvm-cov export -format=lcov` 결과. 함수 단위 호출 횟수(FN/FNDA)와 미실행 라인(DA).

수치는 summary.json을 기준으로 하고, lcov.info는 함수/라인 상세를 덧붙이는 데만 쓴다.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from ..model import CoverageReport, FileCoverage, FunctionCoverage, Metric
from ..paths import PathNormalizer
from . import ParseError, read_text

_METRICS = ("lines", "functions", "branches", "mcdc", "regions")


def _metric(summary: dict, key: str) -> Metric:
    m = summary.get(key) or {}  # mcdc는 LLVM 18 미만이거나 -fcoverage-mcdc가 없으면 없다
    return Metric(covered=int(m.get("covered", 0)), count=int(m.get("count", 0)))


def parse_summary_json(path: Path, suite: str, normalize: PathNormalizer | None = None) -> CoverageReport:
    normalize = normalize or PathNormalizer()
    try:
        doc = json.loads(read_text(path))
        files = doc["data"][0]["files"]
    except json.JSONDecodeError as e:
        raise ParseError(path, f"JSON 형식 오류 ({e})") from e
    except (KeyError, IndexError, TypeError) as e:
        raise ParseError(path, "llvm-cov export 형식이 아님 (data[0].files 없음)") from e

    report = CoverageReport(suite=suite)
    for f in files:
        summary = f.get("summary", {})
        report.files.append(
            FileCoverage(
                path=normalize(f.get("filename", "")),
                **{key: _metric(summary, key) for key in _METRICS},
            )
        )
    return report


@dataclass
class _LcovFile:
    function_lines: dict[str, int] = field(default_factory=dict)
    function_hits: dict[str, int] = field(default_factory=dict)
    uncovered_lines: list[int] = field(default_factory=list)


def _display_name(name: str, path: str) -> str:
    """static 함수는 "command_intake.c:mark_extra"처럼 파일명이 붙으므로 떼어 낸다."""
    base = path.rsplit("/", 1)[-1]
    prefix = base + ":"
    return name[len(prefix):] if base and name.startswith(prefix) else name


def parse_lcov(path: Path, normalize: PathNormalizer | None = None) -> dict[str, _LcovFile]:
    normalize = normalize or PathNormalizer()
    result: dict[str, _LcovFile] = {}
    current: _LcovFile | None = None
    current_path = ""
    for raw in read_text(path).splitlines():
        line = raw.strip()
        tag, _, value = line.partition(":")
        try:
            if tag == "SF":
                current_path = normalize(value)
                current = result.setdefault(current_path, _LcovFile())
            elif current is None:
                continue
            elif tag == "FN":
                lineno, name = value.split(",", 1)
                current.function_lines[_display_name(name, current_path)] = int(lineno)
            elif tag == "FNDA":
                hits, name = value.split(",", 1)
                key = _display_name(name, current_path)
                current.function_hits[key] = current.function_hits.get(key, 0) + int(hits)
            elif tag == "DA":
                lineno, hits = value.split(",")[:2]
                if int(hits) == 0:
                    current.uncovered_lines.append(int(lineno))
            elif line == "end_of_record":
                current = None
        except ValueError as e:
            raise ParseError(path, f"lcov 형식 오류: {raw!r}") from e
    return result


def attach_lcov(report: CoverageReport, lcov: dict[str, _LcovFile]) -> None:
    """lcov 상세를 summary.json 기반 보고서의 같은 경로 파일에 붙인다."""
    for f in report.files:
        detail = lcov.get(f.path)
        if detail is None:
            continue
        names = list(detail.function_lines) + [n for n in detail.function_hits if n not in detail.function_lines]
        f.function_details = sorted(
            (FunctionCoverage(n, detail.function_lines.get(n), detail.function_hits.get(n, 0)) for n in names),
            key=lambda fc: (fc.line is None, fc.line or 0, fc.name),
        )
        # 요약상 라인 측정 대상이 없는 파일(헤더 등)은 lcov DA가 있어도 미실행 라인으로 보이지 않는다.
        f.uncovered_lines = sorted(set(detail.uncovered_lines)) if f.lines.count else []


def parse_coverage(suite_dir: Path, suite: str, normalize: PathNormalizer | None = None) -> CoverageReport:
    """suite 디렉터리의 summary.json(필수)과 lcov.info(있으면)를 읽는다."""
    report = parse_summary_json(suite_dir / "summary.json", suite, normalize)
    lcov_path = suite_dir / "lcov.info"
    if lcov_path.is_file():
        attach_lcov(report, parse_lcov(lcov_path, normalize))
    return report
