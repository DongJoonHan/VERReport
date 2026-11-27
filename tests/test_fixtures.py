"""fixtures가 M2 파서 시험에 필요한 파일을 모두 갖추었는지 확인한다."""

import pytest

SUITES = ["tdd", "unit", "integration"]


@pytest.mark.parametrize("name", ["cppcheck.xml", "lizard.xml"])
def test_static_analysis_reports_exist(clean_reports, name):
    assert (clean_reports / name).is_file()


@pytest.mark.parametrize("suite", SUITES)
@pytest.mark.parametrize("name", ["junit.xml", "summary.json", "lcov.info"])
def test_suite_reports_exist(clean_reports, suite, name):
    assert (clean_reports / suite / name).is_file()
