"""명령줄 진입점: verreport --reports <dir> --out <dir> ...

종료 코드: 0 = 보고서 생성(게이트 결과와 무관), 1 = --fail-on-gate이고 게이트가 통과가 아님,
          2 = 인자/설정 오류
"""

from __future__ import annotations

import argparse
import dataclasses
import os
import sys
from datetime import datetime
from pathlib import Path

from . import __version__
from .aggregate import ModuleResolver, Verdict, build_report
from .config import Config, ConfigError, load_config
from .load import load_reports
from .render import VERDICT_LABELS, render_report

# CI 환경변수에서 빌드 정보를 가져온다 (명령줄 인자가 우선).
_COMMIT_ENV = ("GIT_COMMIT", "GITHUB_SHA", "CI_COMMIT_SHA")
_BUILD_ID_ENV = ("BUILD_NUMBER", "GITHUB_RUN_NUMBER", "CI_PIPELINE_ID")


def _iso_datetime(text: str) -> datetime:
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"ISO 8601 형식이 아닙니다: {text!r} (예: 2026-11-27T14:05:00)")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="verreport",
        description="검증 결과(Google Test, LLVM 커버리지, Cppcheck, Lizard)로 HTML 보고서를 만든다.",
    )
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    p.add_argument("--reports", required=True, type=Path, help="리포트 디렉터리 (예: build/reports)")
    p.add_argument("--out", required=True, type=Path, help="HTML 출력 디렉터리")
    p.add_argument("--project", default=None, help="보고서에 표시할 프로젝트 이름 (설정 파일보다 우선)")
    p.add_argument("--commit", default=None, help=f"커밋 해시 (없으면 {', '.join(_COMMIT_ENV)})")
    p.add_argument("--build-id", default=None, help=f"빌드 번호/ID (없으면 {', '.join(_BUILD_ID_ENV)})")
    p.add_argument(
        "--build-time", type=_iso_datetime, default=None,
        help="빌드 날짜/시간 (ISO 8601). 없으면 junit.xml timestamp, 그다음 리포트 파일 시각",
    )
    p.add_argument("--config", type=Path, default=None,
                   help="설정 파일 (기본: 리포트 디렉터리 또는 현재 디렉터리의 verreport.toml)")
    p.add_argument("--fail-on-gate", action="store_true",
                   help="게이트가 통과가 아니면(실패 또는 데이터 없음) 종료 코드 1")
    return p


def _find_config(args) -> Path | None:
    if args.config:
        return args.config
    for candidate in (args.reports / "verreport.toml", Path.cwd() / "verreport.toml"):
        if candidate.is_file():
            return candidate
    return None


def _env(names: tuple[str, ...]) -> str:
    return next((os.environ[n] for n in names if os.environ.get(n)), "")


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if not args.reports.is_dir():
        print(f"오류: 리포트 디렉터리가 없습니다: {args.reports}", file=sys.stderr)
        return 2

    config_path = _find_config(args)
    try:
        config = load_config(config_path) if config_path else Config()
    except ConfigError as e:
        print(f"오류: 설정 파일: {e}", file=sys.stderr)
        return 2

    result = load_reports(args.reports, strip_prefixes=config.strip_prefixes)
    build = result.build
    overrides = {
        "project": args.project if args.project is not None else config.project,
        "commit": args.commit if args.commit is not None else _env(_COMMIT_ENV),
        "build_id": args.build_id if args.build_id is not None else _env(_BUILD_ID_ENV),
    }
    if args.build_time is not None:
        overrides.update(build_time=args.build_time, build_time_source="cli")
    result.build = dataclasses.replace(build, **overrides)

    report = build_report(result, config.gate, ModuleResolver(config.module_rules))
    render_report(report, args.out)

    for p in report.problems:
        print(f"경고: {p}", file=sys.stderr)
    for c in report.gate.checks:
        print(f"[{VERDICT_LABELS[c.verdict]}] {c.label} — {c.detail}")
    verdict = report.gate.verdict
    print(f"게이트: {VERDICT_LABELS[verdict]}")
    print(f"보고서: {(args.out / 'index.html').resolve()}")

    if args.fail_on_gate and verdict is not Verdict.PASS:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
