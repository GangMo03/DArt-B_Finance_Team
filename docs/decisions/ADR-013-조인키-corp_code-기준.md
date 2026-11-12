# ADR-013 — 조인 키는 corp_code 하나로, stock_code는 주가를 붙일 때만

> 이 문서가 답하는 질문: 공시·재무·주가 테이블을 붙일 때 `corp_code`와 `stock_code` 중 무엇을 키로 쓰나?

- 상태: 채택
- 날짜: 2026-11-12
- 결정자: 경모 (데이터 분석 판단)
- 관련: ADR-007(티커 키 복구), ADR-008(코스피 유니버스), ADR-011(주가 표준형식)
- 영향 코드: `src/analysis/keys.py` (새 모듈), `src/analysis/test_keys.py`

## 맥락

테이블마다 가진 키가 다르다. CLAUDE.md의 "공통 키" 규칙은 `corp_code`·`stock_code`·`rcept_no`로 붙인다고만 적고 있어서, 같은 조인을 사람마다 다른 키로 하는 일이 생길 수 있었다.

| 키 | 가진 테이블 |
|---|---|
| `corp_code`만 | `financials_api`, `majorstock`, `docs_index` |
| `stock_code`만 | `market/prices`, `price_coverage`, `price_issues` |
| 둘 다 | `universe`, `market_of`, `filings_all`, `filings_selected`, `events_base`, `corp_codes` |
| 기업 키 없음 | `summary_counts`(기업명만), `validation`(`rcept_no`만) |

실측(2026-11-12, `python src/analysis/keys.py`):

- `universe.csv`·`market_of.csv` 50사 모두 `corp_code` ↔ `stock_code`가 **1:1**이다. 두 파일의 쌍도 50/50 일치한다.
- `filings_selected.csv`의 코드 쌍은 universe와 어긋나는 곳이 0건이다.
- `events_base.csv`에는 universe 밖 `corp_code`가 2사 있다(ADR-008 이전 산출물, 코스닥 2사).
- `summary_counts.csv`의 기업명 5개가 universe 기업명과 표기가 달라 이름 조인이 실패한다.

## 결정

1. **모든 테이블 조인은 `corp_code` 하나로 한다.**
2. `corp_code`와 `stock_code`를 둘 다 가진 테이블은 읽을 때 `stock_code`를 버린다(`keys.read_table` 기본값).
3. `stock_code`는 **주가를 붙일 때만** 쓴다. 변환은 `market/market_of.csv` 매핑 하나로만 한다.
   - 이벤트 → 주가: `add_stock_code(events, cmap)` 후 `event_study`에 넘긴다.
   - 주가 → 분석 테이블: `add_corp_code(prices, cmap)` 후 `corp_code`로 조인한다.
4. 매핑에 없는 키는 기본적으로 예외를 낸다. 일부러 버릴 때만 `on_missing="drop"`을 쓰고, 버린 개수(`attrs["dropped_keys"]`)를 보고서에 적는다.
5. `corp_name`으로는 조인하지 않는다.

## 근거

- **변환이 가장 적다.** DART에서 온 테이블이 대부분이고, `stock_code`만 가진 것은 주가 3종뿐이다.
- **`corp_code`는 바뀌지 않는다.** 종목코드는 비상장 자회사에 없고 합병·재상장 때 바뀔 수 있다. `events_base`의 유니버스 밖 2사 같은 행은 `stock_code`로는 걸러낼 기준조차 없다.
- **키가 둘이면 출처도 둘이다.** 테이블마다 들어 있는 `stock_code`가 어느 시점의 값인지 보장할 수 없다. 매핑 파일 하나에서만 오게 해야 어긋남을 한 곳에서 점검할 수 있다.
- 1:1 매핑이라 이 규칙으로 행이 늘거나 빠지지 않는다. `load_code_map`이 1:1이 아니면 멈춘다.

## 검토한 대안

| 대안 | 왜 택하지 않았나 |
|---|---|
| `stock_code`를 기준으로 | DART 테이블 3종에 `stock_code`가 없어 변환할 곳이 더 많다. 비상장·코드 변경에 약하다 |
| 지금처럼 둘 다 허용 | 같은 조인을 사람마다 다른 키로 하게 된다. 테이블 안의 `stock_code`가 매핑과 다를 때 잡을 수 없다 |
| 기업명으로 | 표기 차이로 5사가 매칭되지 않는다 |

## 결과·영향

- 새 분석 코드는 `keys.read_table`로 읽고 `corp_code`로 조인한다.
- 기존 `panel.py`·`event_study.py`는 주가 쪽이라 `stock_code`를 그대로 쓴다. 이벤트 테이블을 넘기기 직전에 `add_stock_code`를 부르면 된다. 기존 함수는 바꾸지 않았다.
- 테스트로 고정했다(`test_keys.py`): BOM·앞자리 0 복구, `stock_code` 버리기, 1:1 위반 예외, 매핑 밖 키 예외/버리기, 기존 `stock_code`를 매핑 값으로 덮어쓰기.

## 재검토 조건

- 유니버스에 우선주·복수 상장 종목이 들어와 `corp_code` 하나에 `stock_code`가 여럿이 되면, 매핑 키를 `(corp_code, 주식 종류)`로 넓힌다. 그때는 `load_code_map`이 먼저 멈춘다.
