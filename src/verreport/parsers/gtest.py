"""Google Test XML(--gtest_output=xml, JUnit 형식) 파서."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from ..model import TestCase, TestStatus
from ..paths import PathNormalizer
from . import ParseError, parse_xml


@dataclass
class JUnitReport:
    tests: list[TestCase] = field(default_factory=list)
    timestamp: datetime | None = None  # <testsuites timestamp>. gtest는 시간대 없이 실행 장비의 현지 시각을 쓴다.


def _float(value: str | None) -> float:
    try:
        return float(value) if value else 0.0  # gtest는 "0." 같은 값을 쓴다
    except ValueError:
        return 0.0


def _int(value: str | None) -> int | None:
    try:
        return int(value) if value else None
    except ValueError:
        return None


def _timestamp(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def _message(elem) -> str:
    """failure/error 요소의 본문(CDATA)을 우선하고, 없으면 message 속성을 쓴다."""
    body = (elem.text or "").strip()
    return body or elem.get("message", "").strip()


def _status(case) -> tuple[TestStatus, str]:
    failures = case.findall("failure")
    if failures:
        return TestStatus.FAILED, "\n\n".join(_message(f) for f in failures)
    errors = case.findall("error")
    if errors:
        return TestStatus.ERROR, "\n\n".join(_message(e) for e in errors)
    skipped = case.find("skipped")
    if skipped is not None:
        return TestStatus.SKIPPED, _message(skipped)
    # DISABLED_ 시험: status="notrun" result="suppressed"
    if case.get("status") == "notrun" or case.get("result") in ("skipped", "suppressed"):
        return TestStatus.SKIPPED, ""
    return TestStatus.PASSED, ""


def parse_junit(path: Path, suite: str, normalize: PathNormalizer | None = None) -> JUnitReport:
    normalize = normalize or PathNormalizer()
    root = parse_xml(path)
    if root.tag not in ("testsuites", "testsuite"):
        raise ParseError(path, f"JUnit XML이 아님 (루트 요소 <{root.tag}>)")

    report = JUnitReport(timestamp=_timestamp(root.get("timestamp")))
    suites = [root] if root.tag == "testsuite" else root.findall("testsuite")
    for ts in suites:
        if report.timestamp is None:
            report.timestamp = _timestamp(ts.get("timestamp"))
        for case in ts.findall("testcase"):
            status, message = _status(case)
            report.tests.append(
                TestCase(
                    suite=suite,
                    fixture=case.get("classname") or ts.get("name", ""),
                    name=case.get("name", ""),
                    status=status,
                    time_s=_float(case.get("time")),
                    file=normalize(case.get("file", "")),
                    line=_int(case.get("line")),
                    message=message,
                )
            )
    return report
