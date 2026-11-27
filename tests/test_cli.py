import shutil

import pytest

from verreport import __version__
from verreport.cli import main


@pytest.fixture(autouse=True)
def _no_ci_env(monkeypatch, tmp_path):
    for name in ("GIT_COMMIT", "GITHUB_SHA", "CI_COMMIT_SHA", "BUILD_NUMBER", "GITHUB_RUN_NUMBER", "CI_PIPELINE_ID"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir(tmp_path)  # 현재 디렉터리의 verreport.toml을 줍지 않도록


def test_version(capsys):
    with pytest.raises(SystemExit) as e:
        main(["--version"])
    assert e.value.code == 0
    assert __version__ in capsys.readouterr().out


def test_missing_reports_dir_returns_2(tmp_path):
    assert main(["--reports", str(tmp_path / "nope"), "--out", str(tmp_path / "out")]) == 2


def test_build_time_must_be_iso8601(tmp_path, capsys):
    with pytest.raises(SystemExit) as e:
        main(["--reports", str(tmp_path), "--out", str(tmp_path), "--build-time", "어제"])
    assert e.value.code == 2
    assert "ISO 8601" in capsys.readouterr().err


def test_clean_build(clean_reports, tmp_path, capsys):
    out = tmp_path / "out"
    assert main(["--reports", str(clean_reports), "--out", str(out), "--fail-on-gate"]) == 0
    assert (out / "index.html").is_file()
    stdout = capsys.readouterr().out
    assert "게이트: 통과" in stdout


def test_violations_exit_code(violation_reports, tmp_path, capsys):
    out = tmp_path / "out"
    assert main(["--reports", str(violation_reports), "--out", str(out)]) == 0  # 보고서는 만든다
    assert main(["--reports", str(violation_reports), "--out", str(out), "--fail-on-gate"]) == 1
    assert "게이트: 실패" in capsys.readouterr().out


def test_build_info_overrides(clean_reports, tmp_path):
    out = tmp_path / "out"
    main([
        "--reports", str(clean_reports), "--out", str(out),
        "--project", "데모", "--commit", "abcdef1234567890", "--build-id", "#42",
        "--build-time", "2026-11-27T14:05:00",
    ])
    html = (out / "index.html").read_text(encoding="utf-8")
    assert "데모" in html
    assert "abcdef123456" in html and "abcdef1234567890" not in html  # 12자로 줄여 표시
    assert "#42" in html
    assert "2026-11-27 14:05:00" in html and "지정값" in html


def test_ci_env_fills_build_info(clean_reports, tmp_path, monkeypatch):
    monkeypatch.setenv("GIT_COMMIT", "feedbeef00112233")
    monkeypatch.setenv("BUILD_NUMBER", "77")
    out = tmp_path / "out"
    main(["--reports", str(clean_reports), "--out", str(out)])
    html = (out / "index.html").read_text(encoding="utf-8")
    assert "feedbeef0011" in html and "<b>77</b>" in html


def test_config_in_reports_dir_is_used(clean_reports, tmp_path, capsys):
    reports = tmp_path / "reports"
    shutil.copytree(clean_reports, reports)
    (reports / "verreport.toml").write_text('project = "설정이름"\n[gate]\nmax_ccn = 5\n', encoding="utf-8")
    out = tmp_path / "out"
    # 기준을 CCN 5로 낮추면 기존 함수(CCN 6, 7)가 위반이 된다
    assert main(["--reports", str(reports), "--out", str(out), "--fail-on-gate"]) == 1
    assert "설정이름" in (out / "index.html").read_text(encoding="utf-8")
    assert "CCN ≤ 5" in capsys.readouterr().out


def test_bad_config_returns_2(clean_reports, tmp_path, capsys):
    cfg = tmp_path / "bad.toml"
    cfg.write_text("[gate]\nmax_cpp = 1\n", encoding="utf-8")
    assert main(["--reports", str(clean_reports), "--out", str(tmp_path / "o"), "--config", str(cfg)]) == 2
    assert "max_cpp" in capsys.readouterr().err


def test_problems_are_warned(clean_reports, tmp_path, capsys):
    reports = tmp_path / "reports"
    shutil.copytree(clean_reports, reports)
    (reports / "cppcheck.xml").write_text("", encoding="utf-8")
    assert main(["--reports", str(reports), "--out", str(tmp_path / "o"), "--fail-on-gate"]) == 1  # NO_DATA
    captured = capsys.readouterr()
    assert "경고: cppcheck.xml: 빈 파일" in captured.err
    assert "게이트: 데이터 없음" in captured.out
