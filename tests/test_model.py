from verreport.model import (
    CoverageReport,
    FileCoverage,
    Metric,
    TestCase,
    TestStatus,
    Tool,
    VerificationResult,
)


def test_metric_percent():
    assert Metric(3, 4).percent == 75.0
    assert Metric(3, 4).missed == 1


def test_metric_without_targets_has_no_percent():
    assert Metric(0, 0).percent is None


def test_metric_add():
    assert Metric(1, 2) + Metric(3, 4) == Metric(4, 6)


def test_coverage_total_sums_files():
    report = CoverageReport(
        suite="unit",
        files=[
            FileCoverage("src/a.c", lines=Metric(5, 10)),
            FileCoverage("src/b.c", lines=Metric(10, 10)),
        ],
    )
    assert report.total("lines") == Metric(15, 20)
    assert report.total("branches").percent is None


def test_test_case_full_name():
    tc = TestCase(suite="tdd", fixture="Fx", name="Works", status=TestStatus.PASSED)
    assert tc.full_name == "Fx.Works"


def test_available_reflects_missing_inputs():
    result = VerificationResult(tests=[], cppcheck=None)
    assert result.available(Tool.GTEST)
    assert not result.available(Tool.CPPCHECK)
