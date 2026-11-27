"""도구마다 다른 경로 표기를 프로젝트 루트 기준 상대 경로로 맞춘다.

- 커버리지/Cppcheck(compile DB 사용 시)는 "/workspace/src/a.c" 같은 절대 경로를,
  Lizard는 "src/a.c"(Windows에서는 "src\\a.c") 같은 상대 경로를 낸다.
- 정규화 결과는 '/' 구분자의 상대 경로다. 접두어가 맞지 않는 절대 경로는 그대로 둔다.
"""

from __future__ import annotations

DEFAULT_STRIP_PREFIXES: tuple[str, ...] = ("/workspace/",)


class PathNormalizer:
    def __init__(self, strip_prefixes: tuple[str, ...] | list[str] = DEFAULT_STRIP_PREFIXES):
        # 긴 접두어부터 비교해야 "/workspace/sub/"가 "/workspace/"보다 먼저 맞는다.
        cleaned = (self._slashes(p).rstrip("/") + "/" for p in strip_prefixes if p)
        self._prefixes = sorted(set(cleaned), key=len, reverse=True)

    @staticmethod
    def _slashes(path: str) -> str:
        return path.replace("\\", "/")

    def __call__(self, path: str) -> str:
        p = self._slashes(path.strip())
        for prefix in self._prefixes:
            if p.startswith(prefix):
                p = p[len(prefix):]
                break
        while p.startswith("./"):
            p = p[2:]
        return p
