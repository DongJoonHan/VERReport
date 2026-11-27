"""리포트 디렉터리를 탐색해 VerificationResult를 만든다.

기대하는 구조 (ClaudeClang build/reports):

    reports/
    ├─ cppcheck.xml
    ├─ lizard.csv           (없으면 lizard.xml)
    └─ <suite>/             tdd, unit, integration ...
       ├─ junit.xml
       ├─ summary.json
       └─ lcov.info

파일이 없으면 해당 도구는 None("데이터 없음"), 읽지 못하면 None + problems에 사유를 남긴다.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from .model import BuildInfo, CoverageReport, TestCase, VerificationResult
from .parsers import ParseError
from .parsers.cppcheck import parse_cppcheck_xml
from .parsers.gtest import parse_junit
from .parsers.lizard import parse_lizard_csv, parse_lizard_xml
from .parsers.llvmcov import parse_coverage
from .paths import DEFAULT_STRIP_PREFIXES, PathNormalizer

SUITE_ORDER = ("tdd", "unit", "integration", "system")
_SUITE_MARKERS = ("junit.xml", "summary.json")


def find_suites(reports_dir: Path) -> list[str]:
    """junit.xml 또는 summary.json이 있는 하위 디렉터리. 알려진 단계 순서, 나머지는 이름순."""
    names = [d.name for d in reports_dir.iterdir() if d.is_dir() and any((d / m).is_file() for m in _SUITE_MARKERS)]
    rank = {s: i for i, s in enumerate(SUITE_ORDER)}
    return sorted(names, key=lambda n: (rank.get(n, len(rank)), n))


def load_reports(
    reports_dir: Path,
    *,
    strip_prefixes: tuple[str, ...] | list[str] = DEFAULT_STRIP_PREFIXES,
) -> VerificationResult:
    """Lizard는 함수 지표만 읽는다. 기준 위반 판정은 게이트 기준과 함께 aggregate에서 한다."""
    normalize = PathNormalizer(strip_prefixes)
    result = VerificationResult()
    inputs: list[Path] = []

    def problem(e: ParseError) -> None:
        result.problems.append(f"{_rel(e.path, reports_dir)}: {e.reason}")

    # Google Test / 커버리지 (단계별)
    tests: list[TestCase] = []
    coverage: list[CoverageReport] = []
    junit_times: list[datetime] = []
    saw_junit = saw_cov = False
    for suite in find_suites(reports_dir):
        d = reports_dir / suite
        if (d / "junit.xml").is_file():
            saw_junit = True
            inputs.append(d / "junit.xml")
            try:
                j = parse_junit(d / "junit.xml", suite, normalize)
                tests.extend(j.tests)
                if j.timestamp:
                    junit_times.append(j.timestamp)
            except ParseError as e:
                problem(e)
        if (d / "summary.json").is_file():
            saw_cov = True
            inputs.append(d / "summary.json")
            try:
                coverage.append(parse_coverage(d, suite, normalize))
            except ParseError as e:
                problem(e)
    if saw_junit:
        result.tests = tests
    if saw_cov:
        result.coverage = coverage

    # Cppcheck
    cpp = reports_dir / "cppcheck.xml"
    if cpp.is_file():
        inputs.append(cpp)
        try:
            result.cppcheck = parse_cppcheck_xml(cpp, normalize)
        except ParseError as e:
            problem(e)

    # Lizard
    liz_csv, liz_xml = reports_dir / "lizard.csv", reports_dir / "lizard.xml"
    try:
        if liz_csv.is_file():
            inputs.append(liz_csv)
            result.lizard_functions = parse_lizard_csv(liz_csv, normalize)
        elif liz_xml.is_file():
            inputs.append(liz_xml)
            result.lizard_functions = parse_lizard_xml(liz_xml, normalize)
            result.problems.append(
                "lizard.csv가 없어 lizard.xml을 사용했습니다. 함수 길이 기준은 판정하지 못했습니다."
            )
    except ParseError as e:
        problem(e)

    result.build = _build_info(junit_times, inputs)
    return result


def _build_info(junit_times: list[datetime], inputs: list[Path]) -> BuildInfo:
    """빌드 시각: 가장 이른 junit timestamp, 없으면 입력 파일 중 가장 최근 수정 시각."""
    if junit_times:
        return BuildInfo(build_time=min(junit_times), build_time_source="junit")
    if inputs:
        mtime = max(p.stat().st_mtime for p in inputs)
        return BuildInfo(build_time=datetime.fromtimestamp(mtime).replace(microsecond=0), build_time_source="mtime")
    return BuildInfo()


def _rel(path: Path, base: Path) -> str:
    try:
        return path.relative_to(base).as_posix()
    except ValueError:
        return str(path)
