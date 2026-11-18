# eval/results/ — 어느 예측으로 어떤 점수가 나왔나

> **이 문서가 답하는 질문**: 이 폴더의 파일은 각각 무엇이고, 몇 문항이며, 어떤 명령으로 만들어 어느 채점에 쓰였나? 어떤 숫자를 인용해도 되나?
>
> 갱신 2026-11-18. 채점 규칙은 [../README.md](../README.md), 골든셋 정본은 `../golden_set.jsonl`(50문항).

**인용해도 되는 것은 `20261116_agent_verified.md`뿐이다.** 나머지는 중간 기록이다.

## 날짜별

### 2026-11-16 — 첫 실측 채점 (유효)

| 파일 | 내용 |
|---|---|
| `20261116/predictions_v2.jsonl` | **50문항 완본.** fact 10 · num 13 · list 5 · chg 5 · resp 7 · rej 10. `refused=true` 12건. 응답시간 합 17,205초(중앙값 0.4초, `fact-007` 한 건이 16,043초) |
| `20261116_agent_verified.md` | **정본 점수.** verified 33문항 → correct 0 / incorrect 21 / 수동검토 12 |
| `20261116_agent_policy.md` | 거절 10문항 → 전부 수동검토(채점 규칙 지문 불일치) |

만든 명령

```bash
python eval/run_agent_predictions.py --restart --out eval/results/20261116/predictions_v2.jsonl
python eval/score.py --pred eval/results/20261116/predictions_v2.jsonl --scope verified \
       --out eval/results/20261116_agent_verified.md
python eval/score.py --pred eval/results/20261116/predictions_v2.jsonl --scope policy \
       --out eval/results/20261116_agent_policy.md
```

**읽는 법**: 정답 0건을 "에이전트가 다 틀렸다"로 읽으면 안 된다. incorrect 21건의 정체는 **수치 묶음 미제출 15건 + 근거누락 6건**이다. 앞의 15건은 `run_agent_predictions.py`가 `numbers`를 빈 dict로 넘기기 때문이고(항목명 → `metric` 매핑이 아직 없다 — 결정 A-3), 에이전트는 `values`를 이미 구조화해 낸다. 이 예측 파일은 그 모형이 **시장조정모형**(`analysis_market_adj/`, ADR-015) 기준으로 생성된 것이다.

### 2026-11-13 — 중간 실행분 (대체됨)

| 파일 | 내용 |
|---|---|
| `20261113/predictions_new.jsonl` | 25문항(fact 10 · num 13 · list 2). **완본이 아니다** — 실행이 중간에 끊겼다 |
| `20261113/predictions_rej.jsonl` | 2문항(rej). 거절 라우팅만 따로 확인한 실행 |
| `20261113_agent_v2_1.md` | 거절 10문항 채점인데 **전부 incorrect(0%)**. 원인은 에이전트가 아니라 **예측 파일에 그 문항이 없었던 것**이다(사유 열 "무응답(예측 파일에 없음)") |

**이 날짜의 숫자는 인용하지 않는다.** 남겨 둔 이유는 하나다 — "예측 범위를 빠뜨리면 점수가 0%로 나온다"는 실패 사례이고, 같은 실수를 다시 하지 않기 위한 기록이다. 두 예측 파일은 11-16 완본(`20261116/predictions_v2.jsonl`)으로 대체됐다.

## 새 채점을 추가할 때

1. 예측을 먼저 만든다 — `eval/run_agent_predictions.py --restart --out eval/results/<YYYYMMDD>/predictions.jsonl`
2. 채점 전에 `python eval/validate_golden.py`를 돌린다(스키마·유형 배분·홀드아웃 점검, 필수)
3. 점수는 `eval/results/<YYYYMMDD>_agent_<scope>.md`로 둔다. 같은 파일을 덮어쓰려면 `--overwrite`가 필요하다(실수로 지우는 것을 막는 장치다)
4. **예측 파일과 점수 파일을 같이 남긴다.** 점수만 있으면 "그 숫자가 어떤 답변에서 나왔는지"를 다시 볼 수 없다
