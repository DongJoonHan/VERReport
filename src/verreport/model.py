"""도구에 의존하지 않는 공통 데이터 모델.

모든 파서는 원본 리포트를 이 모델로 정규화한다. 집계(aggregate)와 렌더링(render)은
이 모델만 보고 동작하므로, 도구가 바뀌어도 파서만 교체하면 된다.

경로(path)는 프로젝트 루트 기준 상대 경로를 '/' 구분자로 저장한다 (예: "src/ecl/controller.c").
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum


class Tool(str, Enum):
    GTEST = "gtest"
    COVERAGE = "coverage"
    CPPCHECK = "cppcheck"
    LIZARD = "lizard"


class TestStatus(str, Enum):
    __test__ = False  # pytest 수집 대상 아님

    PASSED = "passed"
    FAILED = "failed"
    SKIPPED = "skipped"
    ERROR = "error"


@dataclass(frozen=True)
class BuildInfo:
    """보고서 머리글에 표시하는 빌드 정보."""

    project: str = ""
    build_time: datetime | None = None
    commit: str = ""
    build_id: str = ""
    build_time_source: str = ""  # "cli", "junit", "mtime" 중 어디서 얻었는지


# ---------------------------------------------------------------- Google Test


@dataclass(frozen=True)
class TestCase:
    __test__ = False  # pytest 수집 대상 아님

    suite: str  # 시험 단계: "tdd", "unit", "integration" ...
    fixture: str  # gtest 테스트 스위트(classname), 예: "EclCoreTddTest"
    name: str
    status: TestStatus
    time_s: float = 0.0
    file: str = ""
    line: int | None = None
    message: str = ""  # 실패/에러 메시지

    @property
    def full_name(self) -> str:
        return f"{self.fixture}.{self.name}"


# ---------------------------------------------------------------- Coverage


@dataclass(frozen=True)
class Metric:
    """covered/count 쌍. count가 0이면 측정 대상이 없으므로 percent는 None."""

    covered: int = 0
    count: int = 0

    @property
    def percent(self) -> float | None:
        if self.count == 0:
            return None
        return self.covered * 100.0 / self.count

    @property
    def missed(self) -> int:
        return self.count - self.covered

    def __add__(self, other: Metric) -> Metric:
        return Metric(self.covered + other.covered, self.count + other.count)


@dataclass(frozen=True)
class FunctionCoverage:
    name: str
    line: int | None
    hits: int

    @property
    def covered(self) -> bool:
        return self.hits > 0


@dataclass
class FileCoverage:
    path: str
    lines: Metric = field(default_factory=Metric)
    functions: Metric = field(default_factory=Metric)
    branches: Metric = field(default_factory=Metric)
    mcdc: Metric = field(default_factory=Metric)
    regions: Metric = field(default_factory=Metric)
    function_details: list[FunctionCoverage] = field(default_factory=list)
    uncovered_lines: list[int] = field(default_factory=list)


@dataclass
class CoverageReport:
    suite: str
    files: list[FileCoverage] = field(default_factory=list)

    def total(self, metric: str) -> Metric:
        """metric: "lines", "functions", "branches", "mcdc", "regions" 중 하나."""
        result = Metric()
        for f in self.files:
            result = result + getattr(f, metric)
        return result


# ---------------------------------------------------------------- Cppcheck / Lizard


@dataclass(frozen=True)
class Finding:
    """정적 분석 지적 한 건. Cppcheck 지적과 Lizard 기준 위반을 함께 표현한다."""

    tool: Tool
    rule_id: str  # cppcheck: "nullPointer" 등, lizard: "ccn" / "length"
    severity: str  # cppcheck: error/warning/style/..., lizard: "warning"
    file: str
    line: int | None
    message: str
    function: str = ""


@dataclass(frozen=True)
class FunctionMetric:
    """Lizard가 측정한 함수 하나의 지표."""

    name: str
    file: str
    line: int | None
    ccn: int
    nloc: int
    length: int | None = None  # 함수 전체 라인 수. 입력 형식에 따라 없을 수 있다.
    signature: str = ""  # 예: "TEST( Fx , Works)". gtest 매크로는 name이 모두 "TEST"라 구분에 쓴다.


# ---------------------------------------------------------------- 전체


@dataclass
class VerificationResult:
    """한 빌드의 검증 결과 전체. 도구 입력이 없으면 해당 필드는 None이다."""

    build: BuildInfo = field(default_factory=BuildInfo)
    tests: list[TestCase] | None = None
    coverage: list[CoverageReport] | None = None
    cppcheck: list[Finding] | None = None
    lizard_functions: list[FunctionMetric] | None = None
    problems: list[str] = field(default_factory=list)  # 읽지 못한 리포트, 판정 제약 등 보고서에 표시할 안내

    def available(self, tool: Tool) -> bool:
        attr = {
            Tool.GTEST: self.tests,
            Tool.COVERAGE: self.coverage,
            Tool.CPPCHECK: self.cppcheck,
            Tool.LIZARD: self.lizard_functions,
        }[tool]
        return attr is not None
