# DArt-B_Finance_Team
다트비 학술제 금융 1팀 깃허브

> **공시 이벤트가 나오면 주가가 과거에 어떻게 반응했고, 그 영향이 얼마나 지속됐는가** — 공시·재무위험 데이터로 이벤트 반응과 지속기간을 분석하고, 그 결과를 근거와 함께 답하는 공시 에이전트를 만든다.

## 팀

| 이름 | 담당 |
|---|---|
| 김경모 | 공시 수집·파싱·색인, 에이전트 개발 |
| 강병익 | 시장 반응·변동성·지속기간 분석 |
| 김기열 | 재무위험 지표 |
| 서혁진 | 공시 유형 분류·피처 정의 |
| 김민주 | 선행연구 |
| 이승문 | 주가·지수 데이터 수집·EDA |

## 문서 지도 — 뭘 먼저 읽나

| 알고 싶은 것 | 문서 |
|---|---|
| **지금 뭐가 있고 뭐가 막혔나** | [docs/현황.md](docs/현황.md) ← **여기서 시작** |
| 내 역할과 이번 주 할 일 | [docs/팀-역할과-분담.md](docs/팀-역할과-분담.md) |
| 연구 범위·규칙·철칙 | [CLAUDE.md](CLAUDE.md) |
| 왜 그렇게 정했나 | [docs/decisions/](docs/decisions/) (**ADR-001 ~ ADR-018**) |
| **코드 어디서 뭘 돌리나** | [src/README.md](src/README.md) — 폴더별 역할, 분석 실행 순서, 테스트 |
| 이번 회의에서 정할 것 | [_workspace/p4_경모_결정대기-목록.md](_workspace/p4_경모_결정대기-목록.md) |
| **데이터를 내 컴퓨터에 연결하기** | [docs/드라이브-연결.md](docs/드라이브-연결.md) ← 처음 합류하면 필수 |
| 데이터가 어떻게 생겼나 | [src/pipeline/데이터_설명.md](src/pipeline/데이터_설명.md) |
| 선행연구 | [research/literature/](research/literature/) |
| 공시 유형·피처 정의 | [research/disclosure_features/](research/disclosure_features/) |
| 재무비율·위험점수 | [research/financial_risk/README.md](research/financial_risk/README.md) |

## 처음 시작하기

1. 리포 클론 → `pip install -r requirements.txt`
2. `.env.example`을 복사해 `.env`를 만들고 키를 채운다 (`.env`는 커밋하지 않음)
3. 데이터는 구글 드라이브 공유 폴더 `DArtB_공시데이터`를 로컬에 동기화하고 `.env`에 `DARTB_DATA=경로`를 적는다 (5분, 한 번만) — **[docs/드라이브-연결.md](docs/드라이브-연결.md)**
   ```bash
   python src/pipeline/setup_data.py init --path "G:/공유 드라이브/DArtB_공시데이터"
   python src/pipeline/setup_data.py doctor   # 내 설정이 맞는지 점검
   ```
4. **훅을 켠다 (한 번만)** — `main` 직접 푸시를 막는다
   ```bash
   git config core.hooksPath .githooks
   ```
5. 테스트가 도는지 확인한다
   ```bash
   pip install -r requirements-dev.txt     # pytest·streamlit 등 테스트용
   python src/analysis/test_event_study.py
   python src/agent/test_agent.py
   ```
6. Claude Code로 이 폴더를 열고 `/dartb` 입력 → 현재 단계와 오늘 할 일 안내 (사용법: `.claude/README.md`)

## 폴더 구조

```text
src/pipeline/              공시 수집(dart_collect.py)·파싱(dart_parse.py)·주가 수집(market_collect.py)
src/analysis/              이벤트 스터디(event_study.py)·재무위험(risk_metrics.py) 공통 계산 모듈 + 테스트
src/agent/                 공시 에이전트 — 규칙 기반 (검색·도구·답변 조립·근거 판정)
src/apps/                  띄워서 쓰는 앱 (car_dashboard·dart_eda) — 계산은 src/analysis가 정본
eval/                      골든셋·평가 스크립트·평가 결과 (eval/results/README.md 참고)
research/
  literature/              선행연구 정리·비교표
  disclosure_features/     공시 유형·피처 정의서, 정답 샘플 (서혁진)
  financial_risk/          재무비율·위험점수 (김기열)
  references/              외부 자료·팀 산출물 반영 내역
docs/
  현황.md                   지금 뭐가 있고 뭐가 막혔나
  팀-역할과-분담.md          역할·소유권·이번 주 할 일
  decisions/               의사결정 기록 (ADR-NNN)
  dictionary/              팀 용어 사전
  meetings/                회의록 (YYYY-MM-DD.md)
presentation/              발표 자료·시연 시나리오
_workspace/                에이전트·팀 중간 산출물 ({phase}_{담당}_{산출물}.md)
data/                      로컬 데이터 — git에 올리지 않음. 원본은 구글 드라이브
.github/workflows/         CI — PR·main 푸시 때 테스트 13개 (tests.yml)
.githooks/                 pre-push 훅 (main 직접 푸시 차단)
.claude/                   팀 하네스 (에이전트·스킬)
CLAUDE.md                  연구 범위·규칙 (모든 작업의 기준 문서)
```

## 협업 규칙

- 개인 브랜치에서 작업 → PR → main 합치기. **`main`에 직접 올리지 않는다**
  - 이 리포는 비공개 + 무료 플랜이라 **GitHub 브랜치 보호를 걸 수 없다**(유료 기능). 그래서 `.githooks/pre-push`가 로컬에서 막는다 — `git config core.hooksPath .githooks`를 **각자 한 번** 실행해야 작동한다
- **CI가 PR과 `main` 푸시마다 테스트 13개를 돌린다**([.github/workflows/tests.yml](.github/workflows/tests.yml), Python 3.13). PR을 올리면 Checks 탭에서 결과를 본다. 드라이브 데이터 없이 도는 테스트만 들어 있다
- 커밋 메시지는 한국어, 산출물 단위로
- 루트에 파일을 두지 않는다. 산출물은 `research/{주제}/`, 중간물은 `_workspace/`, 데이터는 `data/`
- **API 키·데이터 파일은 커밋하지 않는다.** 데이터 원본은 구글 드라이브가 기준 (`.gitignore`가 `data/`·루트 CSV·엑셀을 막는다 — 근거: [ADR-006](docs/decisions/ADR-006-팀-산출물-저장-규칙과-정본.md))
- 데이터를 읽을 때는 **`dtype=str`**. 티커·고유번호·접수번호의 앞자리 0이 사라지면 조인이 조용히 깨진다 ([ADR-007](docs/decisions/ADR-007-주가-패널-확정과-티커-키-복구.md))
- **Windows PowerShell로 한글 파일을 고치지 않는다.** `Get-Content`가 UTF-8이 아니라 시스템 코드페이지(CP949)로 읽어서 한글이 깨지고, `Set-Content -Encoding utf8`은 BOM을 붙인다. 이 리포는 문서가 전부 한글이다. 편집은 VS Code로 하고, 꼭 명령으로 해야 하면 .NET을 쓴다

  ```powershell
  $p = Resolve-Path 파일명
  [System.IO.File]::WriteAllLines($p, ([System.IO.File]::ReadAllLines($p) | ForEach-Object { $_.TrimEnd() }))
  ```

  커밋 전 확인: `git diff --check`(줄 끝 공백)와 `git diff`(한글이 깨졌는지 눈으로)
- 공통 계산 코드(`src/analysis/`)를 고치면 테스트를 돌리고 PR에 결과를 적는다
  ```bash
  python src/analysis/test_event_study.py
  python src/analysis/test_risk_metrics.py
  ```
  전체 목록과 실행 방법은 [src/README.md](src/README.md) "테스트" 절에 있다
