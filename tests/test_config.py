import pytest

from verreport.config import ConfigError, load_config, parse_config


def test_defaults_when_empty():
    cfg = parse_config({})
    assert cfg.strip_prefixes == ["/workspace/"]
    assert cfg.gate.coverage == {"unit": {"mcdc": 100.0}, "integration": {"functions": 100.0}}
    assert cfg.module_rules == []


def test_full_file(tmp_path):
    p = tmp_path / "verreport.toml"
    p.write_text(
        """
project = "ClaudeClang"
strip_prefixes = ["/workspace/", "/src/proj/"]

[gate]
allow_skipped_tests = true
max_cppcheck = 3
max_ccn = 15
max_length = 100

[gate.coverage]
unit = { mcdc = 90, lines = 95.5 }

[[modules]]
pattern = "src/ecl/rule_*"
name = "rules"
""",
        encoding="utf-8",
    )
    cfg = load_config(p)
    assert cfg.project == "ClaudeClang"
    assert cfg.strip_prefixes == ["/workspace/", "/src/proj/"]
    g = cfg.gate
    assert (g.allow_skipped_tests, g.max_cppcheck, g.max_lizard, g.max_ccn, g.max_length) == (True, 3, 0, 15, 100)
    assert g.coverage == {"unit": {"mcdc": 90.0, "lines": 95.5}}  # 기본값을 통째로 대체
    assert cfg.module_rules == [("src/ecl/rule_*", "rules")]


def test_empty_coverage_table_disables_coverage_gate():
    assert parse_config({"gate": {"coverage": {}}}).gate.coverage == {}


@pytest.mark.parametrize(
    "data,message",
    [
        ({"projct": "x"}, "알 수 없는 키 projct"),
        ({"gate": {"max_cpp": 1}}, "gate: 알 수 없는 키 max_cpp"),
        ({"gate": {"max_ccn": -1}}, "0 이상의 정수"),
        ({"gate": {"max_ccn": True}}, "0 이상의 정수"),
        ({"gate": {"coverage": {"unit": {"mcdc": 120}}}}, "0~100"),
        ({"gate": {"coverage": {"unit": {"mcdcc": 100}}}}, "알 수 없는 키 mcdcc"),
        ({"gate": {"allow_skipped_tests": "yes"}}, "true/false"),
        ({"strip_prefixes": "/workspace/"}, "문자열 목록"),
        ({"modules": [{"pattern": "src/*"}]}, "pattern과 name"),
    ],
)
def test_invalid(data, message):
    with pytest.raises(ConfigError, match=message):
        parse_config(data)


def test_toml_syntax_error(tmp_path):
    p = tmp_path / "verreport.toml"
    p.write_text("project = ", encoding="utf-8")
    with pytest.raises(ConfigError, match="TOML 형식 오류"):
        load_config(p)
