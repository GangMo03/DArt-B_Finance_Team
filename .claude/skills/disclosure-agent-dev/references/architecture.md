# 공시 에이전트 아키텍처 참고

이 문서가 답하는 질문: **질문 하나가 들어와 답이 나갈 때까지 어떤 모듈을 거치나? 확장할 곳은 어디인가?**

- 갱신 2026-11-17. 구조가 LLM 기반(router·planner·composer·guard)으로 적혀 있던 것을 **실제 구현(규칙 기반)**으로 다시 썼다
- 요약과 규칙은 `../SKILL.md`. 이 문서는 흐름과 확장 지점만 적는다

## 흐름

```
질문
 → scoped_index(question)                     answer.py
     · question_scope(): 기업명·공시유형·항목·섹션을 뽑는다 (items.py)
     · 기업명도 유형도 직접 말하지 않았으면 → None (색인 안 만든다)
     · docs_for(meta, corp, category)로 대상 접수번호를 고른 뒤
       chunks.offsets.json으로 그 줄만 읽어 BM25 색인 (retrieve.py)
 → answer(question, index=...)                answer.py — 5갈래
     1 범위 밖 기업        → 거절
     2 투자 판단(ADVICE)   → 거절 (+ 가능하면 과거 분포를 대신 제시)
     3 반응·이력 질문      → tools.event_stats / duration_stats  → 이벤트반응
     4 기업만 주고 질문 없음 → 되묻기
     5 그 외              → index.search() → verify.screen() → 통과면 사실조회
                                                            → 실패면 확인불가(stage 표시)
 → Answer.to_dict() = {text, values, route, citations, refused, note}
```

사람이 보는 출력은 `__str__`이 만들고, 채점기가 보는 출력은 `to_dict()`다. **둘이 같은 객체에서 나오므로 화면과 점수가 어긋나지 않는다.**

## 모듈 경계 — 무엇을 어디서 고치나

| 하고 싶은 일 | 고칠 곳 | 주의 |
|---|---|---|
| 새 항목(예: 배당기준일)을 답하게 | `items.py`의 `ITEMS`에 항목 추가(이름·별칭·담당 유형·담당 섹션·단위) | **여기부터 고친다.** 검색·문장부터 고치면 `verify` 2단계가 막는다 |
| 수치 추출 범위 확대 | `values.py` (`from_table`·`from_text`) | 단위 환산은 10의 거듭제곱만. `원문표기`를 반드시 남긴다 |
| 근거 판정 기준 조정 | `verify.py` (`screen`·`known_items`·`answers_question`) | 느슨하게 하면 철칙 3 위반이 바로 늘어난다. 골든셋 거절·확인불가 문항으로 회귀 확인 |
| 분석 결과를 더 답하게 | `tools.py` (`event_stats`·`duration_stats`) | `analysis_market_adj/`가 주 결과(ADR-015). 표본 30건 미만은 "보통 이렇다"로 말하지 않는다 |
| 새 라우팅 경로 | `answer.py`의 `ROUTES`와 단계 순서 | 순서가 규칙이다. 거절(1·2)을 절대 뒤로 내리지 않는다 |
| 검색 품질 | `retrieve.py` (`tokens`·`BM25`·`content_matches`) | `chunks.jsonl`은 54.7만 줄이다. 범위를 좁히는 쪽이 모형을 바꾸는 쪽보다 효과가 크다 |

## 성능 메모

| 구간 | 비용 |
|---|---|
| 오프셋 색인 빌드(`--build-offsets`) | 한 번. 이후 질문마다 필요한 줄만 읽는다 |
| 범위가 좁은 질문(기업 + 유형) | **0.4초**(중앙값) |
| 정기보고서 본문을 넓게 잡는 질문 | 수십 초 ~ **16,043초**(골든셋 `fact-007`). 시연 전에 섹션 필터·캐시로 막는다 |
| 범위를 못 좁힌 질문 | 색인을 만들지 않는다(10분+ 방지) |

## LLM을 붙일 때 (아직 안 붙였다)

- **숫자는 도구 반환값만.** 시스템 프롬프트에 명시하고, 답변 숫자와 도구 결과를 기계로 대조한다
- 붙이는 범위는 **문장 다듬기까지**다. 라우팅·계산·근거 판정을 넘기면 지금의 재현성이 사라진다
- 모델 선택은 ADR로 기록한다(한국어 품질·도구 호출·비용·팀 접근성)
- 프롬프트는 파일로 두고, 바꿀 때마다 골든셋 회귀 채점과 짝을 이룬다

## 산출물

- `src/agent/` — `answer.py` · `retrieve.py` · `items.py` · `values.py` · `verify.py` · `tools.py` · `sample.py` · `test_agent.py`
- `eval/` — `run_agent_predictions.py`(예측 생성) · `score.py`(채점) · `results/`(날짜별 결과)
- `presentation/` — 시연 시나리오(아직 없음), 중간발표 피드백 정리
