# VERReport
테스트, 정적분석 등의 결과를 한 번에 보여준다.

Google Test, LLVM 커버리지, Cppcheck, Lizard 결과를 읽어 **정적 HTML 보고서**(대시보드 + 도구별 상세 페이지)를 만든다.
출력은 서버 없이 브라우저로 바로 열리며, 외부 네트워크가 필요 없다(차트 라이브러리 포함).

| 페이지 | 내용 |
|---|---|
| `index.html` | 빌드 날짜/시간, 게이트 판정 표, 도구별 카드(핵심 수치·차트·표·**상세 결과 보기** 버튼) |
| `tests.html` | 통과하지 못한 시험 목록(실패 메시지), 단계 → 테스트 그룹 → 케이스 |
| `coverage.html` | 단계별 탭, 모듈 → 파일 → 함수 (라인/함수/분기/MC/DC/영역, 미실행 라인·함수) |
| `cppcheck.html` | 심각도별·규칙별 집계, 모듈 → 파일 → 지적 |
| `lizard.html` | CCN 분포, 위반 함수 목록, 모듈 → 파일 → 함수 (CCN·NLOC·길이·커버리지 실행 횟수) |

상세 페이지의 계층 표는 펼치기/접기, 검색, 필터(결과·심각도·위반 여부), 열 정렬을 지원한다. 밝은/어두운 테마를 지원한다.

## 설치

Python 3.11 이상.

```bash
pip install git+https://github.com/DongJoonHan/VERReport.git
# 또는 저장소에서
pip install .
```

## 사용법

```bash
verreport --reports build/reports --out build/verreport --project ClaudeClang
```

| 옵션 | 설명 |
|---|---|
| `--reports DIR` | 리포트 디렉터리 (필수) |
| `--out DIR` | HTML 출력 디렉터리 (필수) |
| `--project NAME` | 보고서 제목 (설정 파일보다 우선) |
| `--commit SHA` | 커밋. 없으면 `GIT_COMMIT` / `GITHUB_SHA` / `CI_COMMIT_SHA` |
| `--build-id ID` | 빌드 번호. 없으면 `BUILD_NUMBER` / `GITHUB_RUN_NUMBER` / `CI_PIPELINE_ID` |
| `--build-time ISO8601` | 빌드 날짜/시간. 없으면 junit.xml의 가장 이른 timestamp, 그다음 리포트 파일 수정 시각 |
| `--config FILE` | 설정 파일. 없으면 `<reports>/verreport.toml`, 그다음 현재 디렉터리의 `verreport.toml` |
| `--fail-on-gate` | 게이트가 통과가 아니면(실패 또는 데이터 없음) 종료 코드 1 |

종료 코드: `0` 보고서 생성, `1` `--fail-on-gate`이고 게이트 미통과, `2` 인자·설정 오류.
콘솔에는 게이트 항목별 판정이 출력되고, 읽지 못한 리포트는 경고로 표시된다(보고서 상단에도 표시).

## 입력 (리포트 디렉터리)

```
reports/
├─ cppcheck.xml          cppcheck --xml --xml-version=2
├─ lizard.csv            lizard --csv   (없으면 lizard.xml. 단 함수 길이 기준은 판정 불가)
└─ <suite>/              tdd, unit, integration, system ... (그 밖의 이름도 인식)
   ├─ junit.xml          --gtest_output=xml
   ├─ summary.json       llvm-cov export -summary-only
   └─ lcov.info          llvm-cov export -format=lcov (함수·미실행 라인 상세, 선택)
```

- 파일이 없는 도구는 "데이터 없음"으로 표시한다. 파일이 비었거나 형식이 깨졌으면 경고와 함께 "데이터 없음"으로 처리한다.
- 경로의 `/workspace/` 접두어(ClaudeClang Docker 작업 경로)는 떼고 프로젝트 상대 경로로 맞춘다 (`strip_prefixes`로 변경).
- Lizard CSV는 lizard 1.26.1 형식(헤더 없음, 11열)을 기준으로 하며, 헤더가 있어도 건너뛴다. 프로젝트 루트에서 실행해야 경로가 `src/...`가 된다.

## 게이트

기본값은 ClaudeClang CLAUDE.md 2절과 같다. `verreport.toml`로 바꿀 수 있다 (`verreport.example.toml` 참고).

| 항목 | 기본 기준 |
|---|---|
| 시험 | 성공률 100% (스킵·비활성도 미달), 실행된 시험 0건이면 실패 |
| 커버리지 | unit MC/DC 100%, integration 함수 100% (측정 대상 0개면 해당 없음으로 통과). tdd는 보고만 |
| Cppcheck | 지적 0건 |
| Lizard | 위반 0건 (CCN ≤ 10, 함수 ≤ 80라인. 초과하면 위반 — `lizard -C/-L`과 같은 판정) |

판정은 **통과 / 실패 / 데이터 없음**. 하나라도 실패면 실패, 실패 없이 데이터 없음이 있으면 데이터 없음.

## 모듈 분류

`src/<m>/…`, `include/<m>/…`, `lib/<m>/…` → `<m>` (소스와 헤더를 같은 모듈로), `test/…` → `test`, 그 밖은 첫 디렉터리.
설정의 `[[modules]]` 패턴 규칙이 먼저 적용된다.

## CI 연동 예시 (ClaudeClang)

ClaudeClang의 `ci/scripts/check-lizard.sh`가 `$REPORT_DIR/lizard.csv`(`lizard --csv`)를 만든다는 전제다.

**GitHub Actions** — `Upload reports` 단계 앞에 추가:

```yaml
      - name: Verification report
        if: ${{ !cancelled() }}
        run: |
          python3 -m venv .verreport && .verreport/bin/pip install -q git+https://github.com/DongJoonHan/VERReport.git
          .verreport/bin/verreport --reports build/reports --out build/verreport --project ClaudeClang
      - name: Upload verification report
        if: ${{ !cancelled() }}
        uses: actions/upload-artifact@v7
        with:
          name: verification-report
          path: build/verreport/
```

**Jenkins** — 리포트 단계 뒤 `post { always { … } }`에 추가:

```groovy
sh '''
  python3 -m venv .verreport && .verreport/bin/pip install -q git+https://github.com/DongJoonHan/VERReport.git
  .verreport/bin/verreport --reports build/reports --out build/verreport --project ClaudeClang \
      --commit "$GIT_COMMIT" --build-id "$BUILD_NUMBER"
'''
publishHTML(target: [reportDir: 'build/verreport', reportFiles: 'index.html', reportName: 'Verification Report',
                     keepAll: true, alwaysLinkToLastBuild: true, allowMissing: true])
```

Jenkins HTML Publisher는 기본 CSP가 스크립트를 막는다. ClaudeClang의 `ci/jenkins/init.groovy.d/csp.groovy` 설정(`script-src 'self' 'unsafe-inline'`)이면 그대로 동작한다.
CSP를 완화하지 않은 Jenkins에서는 표는 모두 펼쳐진 상태로 보이지만 차트·검색·정렬은 동작하지 않으므로, 아카이브(`archiveArtifacts`)로 내려받아 보는 것을 권장한다.

## 제약

- gtest의 timestamp에는 시간대가 없다. 빌드 시각은 실행 장비의 현지 시각 그대로 표시된다 (`--build-time`으로 지정 가능).
- Lizard 함수와 커버리지 함수는 파일+함수 이름으로 대조한다. lcov의 C++ 함수 이름은 맹글링되어 있어 C++ 함수는 대조되지 않을 수 있다 (C 함수는 대조됨).
- 분기·MC/DC의 세부 위치는 llvm-cov HTML 리포트를 참고한다 (이 보고서는 파일·함수 단위 수치까지).

## 개발

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[dev]"
.\.venv\Scripts\python -m pytest
```

Git Bash에서 한글 출력이 깨지면 `PYTHONUTF8=1`을 설정한다.

| 경로 | 내용 |
|---|---|
| `src/verreport/model.py` | 도구에 의존하지 않는 공통 데이터 모델 |
| `src/verreport/parsers/` | 도구별 파서 (gtest, llvmcov, cppcheck, lizard) |
| `src/verreport/load.py` | 리포트 디렉터리 탐색, 전체 결과 로딩, 빌드 시각 결정 |
| `src/verreport/paths.py` | 도구별 경로 표기 정규화 |
| `src/verreport/aggregate.py` | 모듈 → 파일 → 함수 계층 집계, 도구별 요약, 게이트 판정 |
| `src/verreport/render.py` | HTML 렌더링, 차트 데이터 |
| `src/verreport/templates/` | Jinja2 템플릿 (대시보드, 상세 페이지 4종) |
| `src/verreport/assets/` | CSS, 페이지 스크립트, Chart.js 4.4.7 (MIT) |
| `src/verreport/config.py` | 설정 파일(TOML) 로더 |
| `src/verreport/cli.py` | 명령줄 진입점 |
| `tests/fixtures/claudeclang_clean/` | ClaudeClang 실제 빌드 리포트 (지적 0건) |
| `tests/fixtures/violations/` | 직접 작성한 리포트 (시험 실패, Cppcheck 지적, Lizard 위반 포함) |
