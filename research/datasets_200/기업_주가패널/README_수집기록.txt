KOSPI 비금융 시가총액 상위 200개 기업 — 기업 목록 + 일별 주가 패널
작성: 2026-11-20 (승문). 팀 리포·드라이브에는 올리지 않은 개인 전달본입니다.

이 폴더가 답하는 질문
  - 2026-10-30 종가 기준 KOSPI 비금융 시총 상위 200개 기업은 어디이고, 그 기업들의 수정주가 패널은 무엇인가?

■ 파일
  KOSPI비금융200_마스터_20261030.xlsx   시트1 「기업」(= 기업_200.csv), 시트2 「주가」(= prices_krx_200.csv)
  기업_200.csv          순위, 티커, 종목명, 시가총액, 종가, 거래량, 거래대금, 다트고유번호 (2026-10-30 KRX 공식값)
  prices_krx_200.csv    date, stock_code, close, volume, open, high, low — 팀 market/prices_krx.csv와 같은 형식
  prices_krx_200_changes.csv   2026-09-14 이후 KRX 값으로 바꾼 칸 목록(날짜·종목·열·이전값·새값·차이율)
  market_of_200.csv     stock_code, name, market, index_code, corp_code — 팀 market/market_of.csv와 같은 형식
  universe_200.csv      팀 meta/universe.csv와 같은 형식 (KOSPI 전체 시총순위 mcap_rank·업종코드·포함 사유)
  universe_candidates_200.csv   후보 320개 전체와 제외 사유
  scripts/              만든 코드 (아래 재현 방법)

■ 선정 기준 (팀 50개와 같은 규칙, 개수만 200)
  - 2026-10-30(금) 종가 기준 KOSPI 시가총액 순
  - 제외: 우선주, 스팩, 리츠, 금융·보험업(KSIC 64~66). 금융지주 9곳은 종목코드 목록으로 제외
  - 포함: 비금융(일반) 지주회사(KSIC 64992). 업종이 '649'로만 등록된 효성·오리온홀딩스·HDC·쿠쿠홀딩스는
    일반 지주회사로 보고 포함 — 분류 최종 확인은 기열·혁진 님 몫
  - 200번째 = 한국카본(KOSPI 전체 241위, 시총 7,839억 원). 그보다 큰 KOSPI 종목 244개 중 빠진 44개는
    전부 우선주 9 · 금융지주 9 · 금융·보험 23 · 리츠 3 (KRX 공식 데이터로 대조)
  - 상위 50개는 팀 universe.csv·market_of.csv와 완전히 같다

■ 주가 패널
  - 기간 2021-11-01 ~ 2026-11-06 (팀 prices_krx.csv와 같음), 236,716행, 200종목, 결측 0
  - 수정주가: FinanceDataReader(네이버 시세) 수정주가. 액면분할·무상증자가 과거 가격에 반영돼 있다
  - 2026-09-14 이후 고가·저가·종가는 KRX 정규장 값으로 교체(네이버가 이 시기부터 KRX+NXT 통합 시세를 줌, 추정).
    방법은 팀 krx_fix_prices.py와 같다. 구간 안 수정 사건 207940(삼성바이오로직스) 2026-10-02 계수 0.9923 반영
  - 거래정지일 표기: 시가·고가·저가 0, 거래량 0, 종가는 직전 값 (팀 패널과 같음. 분석 코드가 거래량 0을 결측 처리)

■ 검증 (collect_prices_200.py가 매번 다시 확인, 하나라도 실패하면 파일을 안 씀)
  - 2026-09-14 ~ 11-06 종가·고가·저가·시가 KRX 일치 7,200/7,200, 거래량 7,188/7,188
  - 2026-09-11(교체 전날) 종가 KRX 일치 200/200 — 교체 전후가 같은 수정주가 기준으로 이어짐
  - 종목별 거래일 빠짐 0, (날짜·종목) 중복 0, 일간 수익률 ±30% 초과 0 (미수정 분할 없음)
  - 상위 50개 부분을 팀 prices_krx.csv와 비교: 60,745행 전부 일치.
    다른 칸은 2026-11-06 거래량 13칸뿐이고 이번 값이 KRX 공식값과 같다(팀 파일 쪽이 장 마감 전 값으로 보임)
  - 알려진 특성: 네이버 수정주가 반올림 때문에 종가가 고가보다 1~10원 높은 날 88건(최대 0.063%).
    팀 패널에도 같은 현상 6건. 원본 그대로 두었다

■ 재현 방법
  1) 기업 선정 (DART_API_KEY 필요, 팀 리포 코드 그대로 복사해 둠)
     python scripts/dart_collect.py universe --out <폴더> --n-corps 200 --pool 320 --base-date 20261030
     → <폴더>/meta/universe.csv 를 universe_200.csv 로
  2) 기업·market_of 파일
     python scripts/make_companies_200.py --universe universe_200.csv --krx-day <krx_raw>/20261030.json --out .
  3) 주가 패널
     python scripts/collect_prices_200.py --companies 기업_200.csv --krx-raw <krx_raw> --out .
  <krx_raw> = 팀 데이터 폴더 market/krx_raw/ (KRX OpenAPI 원본 2026-09-11 ~ 11-06, 10-30 포함)

■ 주의
  - 팀 분석 코드(market_convert.py·패널 로더)는 "종목 50개가 아니면 멈춤"(ADR-007)이다. 이 파일로 분석하려면
    팀 결정과 코드 수정이 필요하다. 지수(indices.csv)·거래일 달력은 팀 파일을 그대로 쓸 수 있다(같은 기간·같은 KOSPI)
