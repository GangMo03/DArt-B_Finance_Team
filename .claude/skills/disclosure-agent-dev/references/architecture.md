# 공시 에이전트 아키텍처 참고

이 문서가 답하는 질문: 에이전트의 도구는 어떤 모양이고, 프롬프트와 데모는 어떻게 구성하나?

## 구조

```
사용자 질문
  → router: 유형 분류 (규칙 + LLM)          ── 거절 유형이면 바로 거절 응답
  → planner: 필요한 도구 결정 (function calling)
  → tools: search_disclosures / get_financials / get_event_stats / get_correction_chain / calc
  → composer: 도구 결과만으로 답변 작성 + 근거 목록
  → guard: 예측·권유 표현 검사, 숫자-도구결과 대조, 면책 문구
  → 응답 {answer, citations[], stats?, warnings[]}
```

## 도구 스키마 (초안 — 데이터 팀과 합의 후 확정)

```python
search_disclosures(query: str, stock_code: str | None, date_from: str | None, date_to: str | None,
                   category: list[str] | None, top_k: int = 5)
  -> [{rcept_no, corp_name, report_nm, rcept_dt, section_path, text, score}]

get_financials(stock_code: str, metrics: list[str], period: str | None)   # period 예: "2025A", "2026H1"
  -> [{metric, value, unit, bsns_year, reprt_code, rcept_no, available_from}]

get_event_stats(category: str, size_bucket: str | None, risk_bucket: str | None)
  -> {N, period, car_mean, car_p10, car_p50, car_p90, window, settle_day, vol_normal_day, low_sample}

get_similar_events(rcept_no: str, k: int = 5)      # 같은 유형·비슷한 규모의 과거 공시와 실제 CAR
  -> [{rcept_no, corp_name, rcept_dt, size, car_0_5}]

get_correction_chain(rcept_no: str)
  -> [{rcept_no, report_nm, rcept_dt, is_correction}]

calc(op: "pct_change" | "ratio" | "sum" | "diff", values: list[float]) -> float
```

- 모든 반환값에 출처 키(rcept_no 또는 통계 테이블 버전)를 포함한다 — 답변 근거와 qa 대조의 기반
- `get_event_stats`는 market-event-analyst의 `event_stats` 테이블만 읽는다. 에이전트가 CAR을 즉석 계산하지 않는다 (분석과 답변의 숫자가 달라지는 것을 막기 위해)

## 시스템 프롬프트 골격 (`src/agent/prompts/system.md`)

1. 역할: 2023-01~2026-10 공시 기반 정보 제공 도우미, 대상 50개 비금융 대형주
2. 근거 규칙: 도구 결과와 공시 원문에 있는 내용만, 숫자는 도구 결과만, 근거 형식
3. 반응 질문 규칙: 과거 사례 통계로만, 표본 수·기간 명시, 예측 표현 금지
4. 거절 규칙: 주가 예측·매매 권유·범위 밖 기업 → 이유 + 가능한 대안
5. 출력 형식: 결론 1~2문장 → 근거 수치 → 근거 공시 목록 → (반응 질문) 범위·지속기간 → 면책 문구

## 데모 화면 (Streamlit 예)

- 왼쪽: 질문 입력, 예시 질문 버튼 3~5개(시연 시나리오)
- 가운데: 답변, 근거 공시 카드(클릭하면 원문 섹션)
- 오른쪽(반응 질문일 때): CAAR 곡선 + 80% 범위 음영, 유사 과거 사례 표
- 하단: "일반 LLM 답변과 비교" 토글 (시연 핵심 장면)

## 모델 선택 ADR 체크리스트

- 한국어 공시 문장 이해·요약 품질 (골든셋 일부로 비교)
- 도구 호출(function calling) 지원과 안정성
- 비용·무료 크레딧, 팀원 접근성(키 공유 방식)
- 데모 현장 네트워크 장애 대비(캐시)
