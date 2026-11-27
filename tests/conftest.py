from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def clean_reports() -> Path:
    """ClaudeClang 실제 빌드 리포트 (지적 0건, 시험 전부 통과)."""
    return FIXTURES / "claudeclang_clean"


@pytest.fixture
def violation_reports() -> Path:
    """직접 작성한 리포트: 시험 실패/스킵/비활성, Cppcheck 지적, Lizard 위반 포함."""
    return FIXTURES / "violations"
