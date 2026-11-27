"""도구별 리포트 파서. 각 파서는 원본 파일을 verreport.model 객체로 변환한다."""

from __future__ import annotations

from pathlib import Path


class ParseError(Exception):
    """리포트 파일을 읽을 수 없거나 형식이 맞지 않을 때 발생한다."""

    def __init__(self, path: Path | str, reason: str):
        self.path = Path(path)
        self.reason = reason
        super().__init__(f"{self.path}: {reason}")


def read_text(path: Path) -> str:
    """파일을 UTF-8로 읽는다. 비어 있으면 ParseError (도구가 중간에 죽었을 가능성)."""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError as e:
        raise ParseError(path, f"읽을 수 없음 ({e.strerror})") from e
    if not text.strip():
        raise ParseError(path, "빈 파일")
    return text


def parse_xml(path: Path):
    """XML 루트 요소를 돌려준다. 형식 오류는 ParseError로 바꾼다."""
    import xml.etree.ElementTree as ET

    text = read_text(path)
    try:
        return ET.fromstring(text)
    except ET.ParseError as e:
        raise ParseError(path, f"XML 형식 오류 ({e})") from e
