# DArt-B 학술제 공시 데이터 수집·파싱

`dart_collect.py`로 공시를 모으고, `dart_parse.py`로 분석 가능한 형태로 바꿉니다. 두 스크립트 모두 중간에 멈춰도 같은 명령을 다시 실행하면 이어서 진행합니다.

## 수집 범위 (기본값)

| 항목 | 값 |
|---|---|
| 기업 | 2026-10-30(금) 종가 기준 코스피·코스닥 통합 시가총액 상위 **50개 비금융 기업** (보통주) |
| 제외 | 우선주, 스팩, 리츠, 금융·보험업(KSIC 64~66). 단 비금융지주(64992: SK, LG 등)는 포함 |
| 기간 | 2023-01-01 ~ 2026-10-31 (분석은 2026-06까지 쓰고, 이후는 시장 반응 관측용) |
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

## 4. 구글 드라이브에 정리·공유

수집·파싱은 **로컬 폴더(C:\dartb\data)에서 한 뒤 끝나면 드라이브로 복사**하세요. 드라이브 동기화 폴더에서 바로 작업하면 큰 파일이 계속 다시 업로드돼서 느려집니다.

1. [Google Drive 데스크톱 앱](https://www.google.com/drive/download/) 설치 후 로그인 → 탐색기에 `G:\내 드라이브`가 생깁니다.
2. 복사:
   ```powershell
   robocopy C:\dartb\data "G:\내 드라이브\DArtB_공시데이터" /E
   ```
3. 드라이브 웹에서 `DArtB_공시데이터` 폴더 → 공유 → 팀원 이메일 추가 (권한: 뷰어 권장, 원본 보호)

결과 폴더에 `데이터_설명.md`가 같이 들어가니, 팀원들은 그 파일부터 보면 됩니다.

---

## 파일 구성

| 파일 | 역할 |
|---|---|
| `dart_collect.py` | 기업 선정 → 공시 목록 → 원문 ZIP → 재무 API → 대량보유 |
| `dart_parse.py` | 원문 ZIP → 섹션·표·청크, 재무 수치 검증, 단건 확인 |
| `데이터_설명.md` | 팀원용 데이터 설명서 (결과 폴더에 자동 복사) |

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
