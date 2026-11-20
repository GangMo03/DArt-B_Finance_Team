# figures/ — 발표용 그림

> **이 문서가 답하는 질문**: 발표 그림은 어떻게 다시 만들고, 왜 색을 회색으로만 쓰며,
> 그림마다 출처를 어디에 남기는가?

- 만든 사람: 경모 (2026-11-19)
- 그림: `presentation/figures/` · 목록표: [`presentation/figures/그림목록.md`](../../../presentation/figures/그림목록.md)

## 다시 만들기

```bash
pip install -r requirements.txt            # matplotlib 포함
python src/analysis/figures/make_all.py                 # 전부
python src/analysis/figures/make_all.py --only 03 10    # 번호로
python src/analysis/figures/make_all.py --index-only    # 목록표만
```

데이터는 `DARTB_DATA` 또는 `data/DArtB_공시데이터`에서 찾습니다(`src/analysis/paths.py` 규약).
`--data 폴더`로 직접 줄 수도 있습니다.

| 번호 | 스크립트 | 필요한 산출물 |
|---|---|---|
| ① | `fig01_flow.py` | `meta/filings_*.csv` · `parsed/docs_index.csv` · `car_table.csv` · `event_panel.csv` |
| ② | `fig02_spec_curve.py` | 위 + `analysis_market_beta/` · `analysis/`(시장모형) |
| ③ | `fig03_heatmap.py` | `event_panel.csv` · `ar_panel.csv.gz` |
| ④ | `fig04_caar_paths.py` | 같음 |
| ⑤ | `fig05_placebo.py` | `placebo.csv` |
| ⑥ | `fig06_coverage.py` | `coverage_*.csv` |
| ⑦ | `fig07_contract_size.py` | `meta/contract_terms.csv` ← `build_contract_terms.py` |
| ⑧ | `fig08_agent_eval.py` | `eval/results/20261116_agent_*.md` · `eval/golden_set.jsonl` |
| ⑨ | `fig09_adr_table.py` | `docs/decisions/ADR-*.md` |
| ⑩ | `fig10_duration.py` | `duration_by_category.csv` · `duration.json` |

**②는 몇 분 걸립니다** — 이벤트 패널을 두 번 다시 만듭니다. `--skip-공개일`로 줄일 수 있습니다.
임시 폴더(`_tmp_spec_*`)는 끝나고 지웁니다. **정본 산출물 폴더는 건드리지 않습니다.**

## 이 폴더가 지키는 것

- **계산하지 않습니다.** 모든 수치는 `src/analysis/`·`src/agent/`가 만든 산출물에서 읽습니다(철칙 2).
  검정이 필요한 곳은 `event_study._cluster_test`·`cross_section_regression`을 **그대로 호출**합니다 —
  그림이 자기 방식으로 다시 계산하면 리포트·논문 표의 숫자와 갈라집니다
- **색은 회색 계열만.** 한국 시장에서 빨강은 상승, 파랑은 하락을 뜻합니다. 부호를 색으로 칠하면
  "이 결과가 좋다/나쁘다"로 읽혀 **그림을 보기 전에 결론을 주게 됩니다.**
  크기는 **농도**로, 부호는 **숫자와 해칭**으로 보여 줍니다(공시 리포트 화면과 같은 규칙)
- **표본이 적으면 판정하지 않습니다.** `n < 30`인 칸·분위는 회색으로 덮고 값을 적지 않습니다(ADR-018 `min_cell`)
- **유의성은 공시일 군집 보정으로만 말합니다**(ADR-016). 독립가정 p로 별표를 찍지 않습니다
- **없는 숫자를 만들지 않습니다.** ⑧의 일반 LLM 비교처럼 측정하지 않은 칸은 "미측정"이라고 적습니다(철칙 6)
- **탐색적 분석은 그림 안에 그렇게 적습니다.** ⑦이 그렇습니다 — 사전에 고정한 분석이 아닙니다

## 그림마다 남기는 것

`style.save()`가 셋을 같이 남깁니다.

1. 그림 **아래 한 줄** — 생성 스크립트 · 입력 파일 · n
2. `presentation/figures/_meta/<이름>.json` — 같은 내용 + "한 줄 해석"
3. `presentation/figures/그림목록.md` — 전체 목록표 (`make_all.py`가 다시 씁니다)

꼬리말을 그림 안에 넣는 이유는 하나입니다 — **슬라이드에 붙여 넣은 뒤에도 출처가 그림에
남아 있어야** 질의응답에서 "그 숫자 어디서 나왔습니까"에 답할 수 있습니다.

## 한글 글꼴

맑은 고딕(Windows) → NanumGothic → Noto Sans KR 순으로 찾습니다. 없으면 한글이 □로 나오고
경고를 띄웁니다. 맑은 고딕에는 `−`(U+2212)가 없어서 글꼴을 목록으로 줘 그 글자만 대체합니다.
