# DArt-B 학술제 공시 데이터 수집·파싱

`dart_collect.py`로 공시를 모으고, `dart_parse.py`로 분석 가능한 형태로 바꾸고, `market_collect.py`로 주가·지수를 받습니다. 세 스크립트 모두 중간에 멈춰도 같은 명령을 다시 실행하면 이어서 진행합니다.

## 수집 범위 (기본값)

| 항목 | 값 |
|---|---|
| 기업 | 2026-10-30(금) 종가 기준 **코스피** 시가총액 상위 **50개 비금융 기업** (보통주). 코스닥까지 보려면 `--markets KOSPI KOSDAQ "KOSDAQ GLOBAL"` (ADR-008) |
| 제외 | 우선주, 스팩, 리츠, 금융·보험업(KSIC 64~66). 단 비금융지주(64992: SK, LG 등)는 포함 |
| 기간 | 2023-01-01 ~ 2026-10-31 (분석은 2026년 반기보고서(8월 중순 공시)까지. 2026-07 이후 공시는 사후 60거래일이 없어 장기 창 수치가 NaN) |
| 정기공시 | 사업·반기·분기보고서 (정정 포함) |
| 수시공시 | 공급계약, 시설투자, 증자·감자, CB·BW·EB, 자기주식, 배당, 타법인주식, 유형자산, 합병·분할, 잠정실적, 소송 |
| 지분공시 | 대량보유(5%) 보고, 최대주주 변동 |

10월 31일은 토요일이라 시총 기준일은 10월 30일(금)입니다.

---

## 0. 준비 (처음 한 번)

1. **OpenDART 인증키 발급**: [opendart.fss.or.kr](https://opendart.fss.or.kr) → 인증키 신청/관리 → 인증키 신청 → 이메일 인증 후 발급
2. **패키지 설치**: 이 폴더에서 `pip install -r requirements.txt`
3. **키 설정** (PowerShell 기준, 창을 새로 열면 다시 설정)
   ```powershell
   $env:DART_API_KEY="발급받은키"
   ```

## 1. 시험 실행 (2개 기업, 5분 이내)

```powershell
python dart_collect.py all --limit-corps 2 --out C:\dartb\test
python dart_parse.py all --data C:\dartb\test
```

`C:\dartb\test\meta\universe_candidates.csv`와 `parsed\docs_index.csv`를 열어서 정상인지 확인하세요.

## 2. 본 수집 (약 1~3시간, API 4,000~7,000회)

```powershell
python dart_collect.py all --out C:\dartb\data
```

- 끝나면 **`meta/universe_candidates.csv`를 열어 포함·제외 판정을 꼭 검토하세요.** "확인 필요"로 표시된 기업이 잘못 분류됐다면:
  ```powershell
  python dart_collect.py universe --out C:\dartb\data --include-codes 402340   # 포함 고정
  python dart_collect.py universe --out C:\dartb\data --exclude-codes 402340   # 제외 고정
  python dart_collect.py all --out C:\dartb\data                               # 나머지 이어서
  ```
- 일일 한도(20,000회)에 걸리면 자동으로 멈춥니다. 다음 날 같은 명령을 실행하면 이어서 받습니다.
- 시가총액 자동 다운로드가 실패하면 KRX 정보데이터시스템 [12001] 전종목 시세 CSV를 받아 `--listing-csv 파일경로`를 붙이세요.

## 3. 파싱 (약 30분~1시간)

```powershell
python dart_parse.py parse --data C:\dartb\data --workers 4     # 원문 → 섹션·표·청크
python dart_parse.py validate --data C:\dartb\data              # 파싱 수치 vs 재무 API 대조
```

- 특정 유형만: `--category 사업보고서 공급계약`
- 특정 기업만: `--corp 005930`
- 한 건 들여다보기: `python dart_parse.py inspect --data C:\dartb\data --rcept 접수번호`
- 파싱 규칙을 고친 뒤 처음부터 다시: `--redo`

**validate 결과(일치율)는 발표 자료로 바로 쓸 수 있어요.** 불일치·파싱_없음 건은 `parsed/validation.csv`에서 접수번호를 찾아 inspect로 원인을 확인하세요.

## 4. 주가·지수 수집 (약 5~10분, API 키 불필요)

```powershell
python market_collect.py all --out C:\dartb\data --limit-corps 3   # 먼저 3개로 시험
python market_collect.py all --out C:\dartb\data                   # 본 수집
```

- 공시 수집과 **같은 `--out` 폴더**를 씁니다 (`meta/universe.csv`에서 기업 목록을 읽음). 결과는 `market/` 아래에 생깁니다.
- 기본 기간은 **2021-12-01 ~ 2026-10-31**입니다. 공시는 2023-01부터지만, 이벤트 스터디가 공시 앞 250거래일(약 13개월)로 주가 민감도(베타)를 추정하기 때문에 더 앞에서 시작해야 합니다. 2022-07부터 받으면 2023년 상반기 공시가 분석에서 전부 빠집니다.
- 끝나면 **`market/quality_report.md`를 열어 확인란을 채우세요.** 특히 "분할비 근사 급락"이 남아 있으면 수정주가가 아닐 수 있고, 그 상태로 분석하면 수익률이 −50% 같은 값으로 들어갑니다.
- 점검만 다시 돌리기: `python market_collect.py quality --out C:\dartb\data`

| 결과 파일 | 내용 |
|---|---|
| `market/prices.csv` | 종목별 일봉 (date, stock_code, close, volume, open, high, low) |
| `market/indices.csv` | 코스피·코스닥 지수 (date, index_code, close) |
| `market/market_of.csv` | 종목 → 비교 지수 (코스피 종목은 코스피 지수와 비교) |
| `market/calendar.csv` | 거래일 달력 (지수 날짜 기준) |
| `market/quality_report.md` | 수정주가·결측·거래정지·추정 기간 확보 점검 결과 (**사람이 확인**) |
| `market/price_issues.csv`, `price_coverage.csv` | 건별·종목별 상세 |

**직접 모은 주가 CSV가 있을 때** (2026-11 이승문 수집본: `주가.csv`·`기업.csv`)

원본을 `market/manual_raw/`에 넣고 `market_convert.py`로 위와 같은 표준 형식으로 바꾼 뒤 품질 점검을 돌립니다. 변환할 때 티커 앞자리 0을 복구하고 분석 상한(2026-10-31)으로 자릅니다.

```powershell
python market_convert.py --out C:\dartb\data --market KOSPI --universe C:\dartb\data\DArtB_공시데이터\meta\universe.csv
python market_collect.py quality --out C:\dartb\data
```

- 종목 수가 50이 아니거나 유니버스와 어긋나면 **파일을 쓰지 않고 종료코드 1로 멈춥니다** (ADR-007).
- **이 출력이 주가 분석 입력의 정본입니다** (ADR-011). 분석에서는 `주가.csv`를 직접 읽지 말고 `src/analysis/panel.py`의 `load_standard_panel("<data>/market")`을 쓰세요 — 로더가 유니버스 매칭과 분석 상한을 다시 검사합니다.

## 5. 구글 드라이브에 정리·공유

수집·파싱은 **로컬 폴더(C:\dartb\data)에서 한 뒤 끝나면 드라이브로 복사**하세요. 드라이브 동기화 폴더에서 바로 작업하면 큰 파일이 계속 다시 업로드돼서 느려집니다.

1. [Google Drive 데스크톱 앱](https://www.google.com/drive/download/) 설치 후 로그인 → 탐색기에 `G:\내 드라이브`가 생깁니다.
2. 복사:
   ```powershell
   robocopy C:\dartb\data "G:\내 드라이브\DArtB_공시데이터" /E
   ```
3. 드라이브 웹에서 `DArtB_공시데이터` 폴더 → 공유 → 팀원 이메일 추가 (권한: 뷰어 권장, 원본 보호)

결과 폴더에 `데이터_설명.md`가 같이 들어가니, 팀원들은 그 파일부터 보면 됩니다.

## 6. 이미 수집된 데이터만 받아 쓰기 (수집·파싱을 다시 돌리지 않고)

드라이브 `DArtB_공시데이터` 폴더가 "링크가 있는 모든 사용자 — 뷰어"로 공유돼 있으면, 드라이브 앱 없이 받을 수 있습니다 (ADR-009).

```powershell
python src/pipeline/fetch_data.py                # small: meta 표 + docs_index·validation (약 80MB)
python src/pipeline/fetch_data.py --set core     # + chunks·sections (약 1.7GB)
python src/pipeline/fetch_data.py --set full     # + tables (약 3.8GB)
python src/pipeline/fetch_data.py --check        # 무엇이 있는지만 보기
```

- 받는 곳: `data/DArtB_공시데이터/` (git에 안 올라감). 다시 실행하면 바뀐 파일만 받고, 끊기면 이어 받습니다.
- 파일 목록·ID: `drive_files.json`. 드라이브에서 파일을 **덮어쓰기**로 갱신하면 ID가 그대로라 고칠 필요가 없습니다. 지우고 새로 올렸다면 `id`를 바꾸세요.
- **Claude Code 클라우드 세션**은 세션 시작 훅이 알아서 받습니다. 환경 설정에서 할 일:
  1. 네트워크 액세스 → **사용자 지정(Custom)** → `drive.usercontent.google.com` 추가, "기본 목록 포함" 체크
  2. (선택, 권장) **설정 스크립트**에 `cloud_setup.sh` 내용을 통째로 붙여 넣기 → 데이터가 환경 캐시에 들어가 다음 세션부터 바로 시작
  - `cloud_setup.sh`는 `python src/pipeline/fetch_data.py --setup-script --set full --out src/pipeline/cloud_setup.sh`로 다시 만듭니다(`>`는 윈도우에서 UTF-16으로 깨집니다 — 6-1절). `fetch_data.py`나 `drive_files.json`을 고치면 다시 만들고, 환경 설정에도 다시 붙여 넣으세요.

### 6-1. 드라이브에 **새 파일**을 올렸을 때 — 등록 절차

추가 수집분(`meta/financials_api_extra.csv`, `meta/filings_extra_*.csv` 등)은 드라이브에 올리고 **`drive_files.json`에 등록해야** 팀원·클라우드 세션이 받습니다.

1. **드라이브에 올립니다** — `DArtB_공시데이터` 폴더 안, **로컬과 같은 상대 경로**로. 예: `meta/financials_api_extra.csv`는 드라이브의 `DArtB_공시데이터/meta/` 안에
2. 올린 파일 → **공유 → 링크 복사** (폴더가 "링크가 있는 모든 사용자 — 뷰어"면 파일도 그 설정을 물려받습니다)
3. **등록** — 링크를 그대로 붙여 넣습니다. 크기는 로컬 파일에서 읽고, 그 ID로 실제 내려오는지까지 확인합니다

   ```bash
   python src/pipeline/drive_register.py meta/financials_api_extra.csv "<복사한 링크>"
   python src/pipeline/drive_register.py meta/filings_extra_20221001_20221231.csv "<복사한 링크>"
   python src/pipeline/drive_register.py --verify-all      # 등록된 전체 ID·크기 점검
   ```

4. **`cloud_setup.sh`를 다시 만듭니다** (`drive_files.json`을 품고 있습니다). **`>` 대신 `--out`을 쓰세요**

   ```bash
   python src/pipeline/fetch_data.py --setup-script --set full --out src/pipeline/cloud_setup.sh
   ```

   > **윈도우에서 `>`로 쓰면 깨집니다.** PowerShell 5.1의 `>`는 **UTF-16(BOM 포함)**으로 쓰고 한글을 `?`로 바꿉니다. 그러면 `#!/bin/bash`를 못 읽어 클라우드 설정이 조용히 실패합니다(2026-11-18에 실제로 겪었습니다 — 21KB 파일이 39KB UTF-16이 됐습니다). `--out`은 UTF-8·LF로 직접 씁니다.

5. `drive_files.json`·`cloud_setup.sh`를 커밋·PR하고, 팀에 공지합니다. **공지 문안은 아래 6-2를 그대로 쓰세요**

---

## 6-2. 데이터 갱신 공지 문안 (그대로 복사해 쓰는 것)

> 드라이브 데이터를 갱신했습니다. 받으시려면:
>
> ```bash
> git pull                                        # drive_files.json 갱신분
> python src/pipeline/fetch_data.py --set small    # core/full 쓰시는 분은 그 세트로
> python src/agent/retrieve.py --check-offsets     # 색인 상태 확인
> python src/agent/retrieve.py --build-offsets     # ✗ stale 이면 한 번 돌립니다
> ```
>
> **`chunks.jsonl`을 새로 받았으면 오프셋 색인을 다시 만들어야 합니다.** 줄 위치가
> 바뀌는데 색인은 옛것이 남아 있어서, 그대로 쓰면 검색이 **빈 결과**로 조용히
> 떨어집니다(2026-11-19에 실제로 리포트 ② 블록이 빈칸이 됐습니다).
> `--check-offsets`가 `ok`면 다시 만들 필요가 없습니다.

`--check-offsets`는 색인에 적어 둔 **원본 크기·수정시각**을 지금 `chunks.jsonl`과
비교합니다. 판정은 네 가지입니다.

| 판정 | 뜻 | 할 일 |
|---|---|---|
| `ok` | 색인이 지금 파일에서 만들어졌다 | 없음 |
| `stale` | 크기가 다르다 — 다시 받았거나 재파싱했다 | `--build-offsets` |
| `unknown` | 색인에 원본 기록이 없다(2026-11-19 이전 형식) | 한 번 `--build-offsets`를 돌려 두면 이후로 판정됩니다 |
| `missing` | 색인이 없다 | `--build-offsets` (없어도 동작은 하지만 질문마다 15초 걸립니다) |

색인을 따로 확인하지 않아도, `Index.load`가 **읽기 전에 같은 비교를 해서** 낡았으면
경고를 띄우고 전체 훑기로 되돌립니다. 느려지기만 하고 틀린 답은 나오지 않습니다.

> **`size`를 손으로 적지 마세요.** `fetch_data.py`는 크기로 최신 여부를 판단합니다 — 틀린 크기는 "팀원이 옛 파일을 계속 쓰는" 조용한 사고가 됩니다. 그래서 스크립트가 로컬 파일에서 읽습니다.

---

## 7. 재파싱 — 파서를 고친 뒤 (2026-11-12 기준)

파서 버그 6종을 고쳤다(`research/parsing/파싱수치-불일치-원인분석-20261112.md`). **코드만 고쳤고 `parsed/` 산출물은 아직 수정 전 것이다.** 재파싱이 필요하다.

### 누가 하나

**원문 ZIP(`raw/docs`)을 가진 사람이 한다** — 지금은 김경모다. 팀원 전체가 raw를 받을 필요는 없다.

ZIP이 공시 1건당 1개씩 **7,679개**라서(`raw/docs/{corp_code}/{rcept_no}.zip`) `drive_files.json`에 등록하면 목록이 1MB가 된다. 그 파일은 클라우드 설정 스크립트에 **본문째로 삽입**되는 구조여서(`fetch_data.py --setup-script`) 등록이 오히려 팀 환경을 망친다. 그래서 **raw는 배포하지 않고, 재파싱 결과를 검증 가능하게 만드는 쪽**으로 정했다.

### 절차

```bash
# 1. 재파싱 (약 30분~1시간). --redo 는 parsed/ 를 지우고 새로 만든다
python src/pipeline/dart_parse.py parse --data "G:/내 드라이브/DArtB_공시데이터" --redo

# 2. 재무 수치 대조
python src/pipeline/dart_parse.py validate --data "G:/내 드라이브/DArtB_공시데이터"

# 3. 품질 점검 — 수정 전 기준선과 비교한다. 나빠지면 종료코드 1
python src/pipeline/check_parse_quality.py --data "G:/내 드라이브/DArtB_공시데이터"
```

3번이 통과해야 끝이다.

**2026-11-12 재파싱을 이미 한 번 돌렸다** (Colab, 7,679건 전부, `parsed/` 5개 파일 드라이브 교체 완료). 결과는 이렇다.

| 항목 | 수정 전 | 재파싱 후 |
|---|---|---|
| 당기순이익 일치율 | 82.0% | **99.1%** |
| 당기순이익 불일치 중 **별도값을 집은 건** | **46건** | **0건** |
| 전체 일치율 | 95.0% (3,808건 대조) | **98.7%** (3,801건 대조) |
| 단위 자릿수 의심 | 7건 | 4건 |
| 파싱 실패 공시 | — | 0건 (7,679건 전부 `ok`) |

재파싱 중에 버그가 하나 더 나와서 함께 고쳤다(7종). 표 위에 붙은 **각주**가 캡션으로 잡혀 별도 표를 연결로 오판한 경우다 — POSCO홀딩스 별도 요약재무정보 표 위의 `* 상기 연결에 포함된 회사수...`. `statement_basis()`가 `*`·`※`로 시작하거나 `상기`가 든 캡션을 버린다.

기준선은 `src/pipeline/parse_quality_baseline.json`에 박아 뒀고 위 수치로 갱신했다. 다음에 또 재파싱해서 결과를 받아들이기로 했으면 `--save-baseline --note "어느 파싱인지"`로 갱신한다.

### 재파싱 후 할 일

1. `parsed/` 5개 파일을 드라이브에 올린다 (`sections.jsonl`·`tables.jsonl`·`chunks.jsonl`·`docs_index.csv`·`validation.csv`). **같은 파일을 덮어써서 드라이브 ID를 유지한다** — ID가 바뀌면 `drive_files.json`의 `id`도 전부 고쳐야 한다
2. **`drive_files.json`의 `size`를 갱신한다.** 파일을 덮어쓰면 드라이브 ID는 유지되지만 크기가 바뀐다. `fetch_data.py`가 크기로 최신 여부를 판단하므로 갱신하지 않으면 팀원이 옛 파일을 계속 쓴다
3. `데이터_설명.md`의 일치율 줄과 `manifest.json`을 갱신한다 (드라이브 쪽 파일). 리포 쪽도 같이 본다 — `CLAUDE.md`·`docs/데이터-구조.md`에도 일치율이 적혀 있다
4. **`cloud_setup.sh`를 다시 만든다** — `drive_files.json`을 그대로 품고 있어서 같이 갱신해야 한다. `python src/pipeline/fetch_data.py --setup-script --set full > src/pipeline/cloud_setup.sh`
5. 팀에 공지한다 — 문안은 **6-2**를 쓴다. `fetch_data.py --set core`(또는 `full`) 재실행과
   **`retrieve.py --build-offsets` 재생성**이 둘 다 들어가야 한다. 재파싱하면 `chunks.jsonl`의
   줄 위치가 전부 바뀌어 **옛 오프셋 색인은 쓸 수 없다**

### 주의 — 함께 확인할 것

재파싱하면 `section_id`·`table_id`가 **다시 매겨진다.** 다음을 같이 확인한다.

- **골든셋 근거**: `eval/golden_set.jsonl`이 섹션·표 ID를 인용하면 깨진다. `python eval/validate_golden.py`와 `python eval/test_scoring.py`를 돌려 본다
- **공시 피처**: `research/disclosure_features/`가 표 ID를 참조하면 함께 본다
- 분석 코드(`src/analysis/`)는 재무 수치를 `meta/financials_api.csv`에서 가져오므로 **영향 없다**

## 파일 구성

| 파일 | 역할 |
|---|---|
| `dart_collect.py` | 기업 선정 → 공시 목록 → 원문 ZIP → 재무 API → 대량보유 |
| `dart_parse.py` | 원문 ZIP → 섹션·표·청크, 재무 수치 검증, 단건 확인 |
| `market_collect.py` | 주가·지수 수집 → 분석용 파일 + 품질 점검 리포트 |
| `market_convert.py` | 직접 모은 주가 CSV → 표준 분석 입력 형식 (정본, ADR-011) |
| `fetch_data.py` | 드라이브의 수집·파싱 결과 내려받기 (표준 라이브러리만) |
| `drive_files.json` | 드라이브 파일 ID 목록 (fetch_data.py가 읽음) |
| `drive_register.py` | 드라이브에 새로 올린 파일을 `drive_files.json`에 등록·검증 (6-1절) |
| `cloud_setup.sh` | 클라우드 환경 설정 스크립트 (fetch_data.py로 생성, 붙여 넣기용) |
| `check_pipeline.py` | **재현성 점검** — 정본 데이터 버전, 파싱 품질이 문서 수치와 맞는지, 2026-07 이후 잠금(`eval/locked_holdout/`)이 지켜지는지 확인 (ADR-027·028) |
| `데이터_설명.md` | 팀원용 데이터 설명서 (결과 폴더에 자동 복사) |

## 8. 재현성 점검 — 분석 결과를 인용하기 전에

```bash
python src/pipeline/check_pipeline.py
```

정본 데이터 버전, 파싱 품질이 문서에 적힌 수치와 맞는지, **2026-07 이후 잠금 홀드아웃이 지켜지는지**를
한 번에 확인한다(ADR-027 STEP 0·ADR-028). 드라이브 데이터가 없으면 해당 항목을 건너뛴다.

CI에는 넣지 않았다 — 드라이브 데이터가 없는 CI에서는 대부분이 skip이라 신호가 되지 않는다.
**발표 수치를 동결할 때와 잠금 홀드아웃을 열기 전에 사람이 돌린다.**

## 파서가 처리하는 것

- DART XML의 섹션 계층(`SECTION-1/2/3` + `TITLE`)을 그대로 경로로 보존 (예: `III. 재무에 관한 사항 > 2. 연결재무제표`)
- 목차(TOC)는 제외, 본문 + 첨부서류(감사보고서 등) 모두 처리
- 표의 병합 셀(ROWSPAN/COLSPAN)을 펼쳐서 2차원 배열로 저장
- 표 앞에 따로 붙은 "(단위 : 백만원)" 한 줄짜리 표를 다음 표의 단위로 연결, 배수(1e6 등) 계산
- `(1,234)`, `△1,234` → 음수 변환
- `&nbsp;` 같은 HTML 엔티티, 이스케이프 안 된 `&`, 닫히지 않은 태그가 있어도 최대한 복구해서 읽음
- 거래소공시처럼 HTML로 된 원문도 처리

## 알려진 한계

- 실제 DART 원문이 아닌 **구조를 재현한 샘플로만 테스트**했습니다. 시험 실행 결과를 보고 규칙을 다듬어야 합니다.
- 재무 수치 검증은 "연결재무제표·요약재무정보 표에서 첫 번째 숫자(당기)"를 찾는 단순 규칙입니다. 표 모양이 특이한 기업은 파싱_없음이 나올 수 있어요.
- 재무 API 수집은 12월 결산 기업만 자동 처리합니다.
