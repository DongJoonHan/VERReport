"""설정 파일(verreport.toml) 로더.

예:
    project = "ClaudeClang"
    strip_prefixes = ["/workspace/"]

    [gate]
    allow_skipped_tests = false
    max_cppcheck = 0
    max_lizard = 0
    max_ccn = 10
    max_length = 80

    [gate.coverage]            # 단계별 지표 기준(%). 이 표를 쓰면 기본값을 통째로 대체한다.
    unit = { mcdc = 100 }
    integration = { functions = 100 }

    [[modules]]                # 앞의 규칙부터 적용, 맞지 않으면 기본 규칙
    pattern = "src/ecl/rule_*"
    name = "rules"

모르는 키는 오타일 가능성이 높으므로 오류로 처리한다.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field, fields
from pathlib import Path

from .aggregate import COVERAGE_METRICS, GateConfig
from .paths import DEFAULT_STRIP_PREFIXES


class ConfigError(Exception):
    pass


@dataclass
class Config:
    project: str = ""
    strip_prefixes: list[str] = field(default_factory=lambda: list(DEFAULT_STRIP_PREFIXES))
    gate: GateConfig = field(default_factory=GateConfig)
    module_rules: list[tuple[str, str]] = field(default_factory=list)


_TOP_KEYS = {"project", "strip_prefixes", "gate", "modules"}
_GATE_TYPES = {f.name: f.type for f in fields(GateConfig)}


def _check_keys(table: dict, allowed: set[str], where: str) -> None:
    unknown = sorted(set(table) - allowed)
    if unknown:
        raise ConfigError(f"{where}: 알 수 없는 키 {', '.join(unknown)} (허용: {', '.join(sorted(allowed))})")


def _int(value, where: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ConfigError(f"{where}: 0 이상의 정수여야 합니다 (값: {value!r})")
    return value


def parse_config(data: dict) -> Config:
    _check_keys(data, _TOP_KEYS, "설정")
    cfg = Config()

    if "project" in data:
        if not isinstance(data["project"], str):
            raise ConfigError("project: 문자열이어야 합니다")
        cfg.project = data["project"]

    if "strip_prefixes" in data:
        sp = data["strip_prefixes"]
        if not isinstance(sp, list) or not all(isinstance(p, str) for p in sp):
            raise ConfigError("strip_prefixes: 문자열 목록이어야 합니다")
        cfg.strip_prefixes = sp

    gate = data.get("gate", {})
    if not isinstance(gate, dict):
        raise ConfigError("gate: 표(table)여야 합니다")
    _check_keys(gate, set(_GATE_TYPES), "gate")
    g = cfg.gate
    if "allow_skipped_tests" in gate:
        if not isinstance(gate["allow_skipped_tests"], bool):
            raise ConfigError("gate.allow_skipped_tests: true/false 여야 합니다")
        g.allow_skipped_tests = gate["allow_skipped_tests"]
    for key in ("max_cppcheck", "max_lizard", "max_ccn", "max_length"):
        if key in gate:
            setattr(g, key, _int(gate[key], f"gate.{key}"))
    if "coverage" in gate:
        cov = gate["coverage"]
        if not isinstance(cov, dict):
            raise ConfigError("gate.coverage: 표(table)여야 합니다")
        parsed: dict[str, dict[str, float]] = {}
        for suite, req in cov.items():
            if not isinstance(req, dict):
                raise ConfigError(f"gate.coverage.{suite}: {{ 지표 = 기준% }} 형식이어야 합니다")
            _check_keys(req, set(COVERAGE_METRICS), f"gate.coverage.{suite}")
            parsed[suite] = {}
            for metric, threshold in req.items():
                if isinstance(threshold, bool) or not isinstance(threshold, (int, float)) or not 0 <= threshold <= 100:
                    raise ConfigError(f"gate.coverage.{suite}.{metric}: 0~100 사이 숫자여야 합니다")
                parsed[suite][metric] = float(threshold)
        g.coverage = parsed

    modules = data.get("modules", [])
    if not isinstance(modules, list):
        raise ConfigError("modules: [[modules]] 표 목록이어야 합니다")
    for i, rule in enumerate(modules, 1):
        if not isinstance(rule, dict):
            raise ConfigError(f"modules[{i}]: 표(table)여야 합니다")
        _check_keys(rule, {"pattern", "name"}, f"modules[{i}]")
        if not isinstance(rule.get("pattern"), str) or not isinstance(rule.get("name"), str):
            raise ConfigError(f"modules[{i}]: pattern과 name(문자열)이 필요합니다")
        cfg.module_rules.append((rule["pattern"], rule["name"]))
    return cfg


def load_config(path: Path) -> Config:
    try:
        with path.open("rb") as fp:
            data = tomllib.load(fp)
    except OSError as e:
        raise ConfigError(f"{path}: 읽을 수 없음 ({e.strerror})") from e
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f"{path}: TOML 형식 오류 ({e})") from e
    try:
        return parse_config(data)
    except ConfigError as e:
        raise ConfigError(f"{path}: {e}") from e
