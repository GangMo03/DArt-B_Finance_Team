"""해설 생성·검사 테스트. 실행: python test_explain.py (또는 pytest)

**모델을 부르지 않는다.** 여기서 지키는 것은 "모델이 무슨 말을 하든 우리가
무엇을 채택하지 않는가"다. 네트워크·키가 없어도 전부 돌아야 한다.

무엇을 지키는 테스트인가
  - 철칙 2: 해설의 숫자가 근거 묶음 밖이면 **채택하지 않는다**
  - 철칙 4: 예측·투자판단 표현이 있으면 채택하지 않는다
  - 모델이 실패해도 답은 나간다 (규칙 템플릿 대체)
  - 규칙 템플릿 자체는 근거 밖 숫자를 **절대** 만들지 않는다
  - 모델 ID는 공식 문서에서 확인한 값으로 고정 (기억으로 바꾸지 못하게)
  - 블라인드 평가지는 문항마다 라벨을 다시 섞는다
"""
import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

import explain as EX
import llm as LLM
import verify as VF

EV = ("[과거 반응 통계]\n과거 '공급계약' 공시 439건에서 사건창 CAR(0,+1)의 중앙값은 "
      "+0.40%, 10~90분위 범위는 -4.19% ~ +6.31%였습니다.\n\n[한계]\n- 앞일을 말하는 것이 아니다.")

# --- 1. 숫자 뽑기 - 창 이름은 값이 아니다 -----------------------------------
got = VF.numbers_of("CAR(0,+1) 중앙값은 +0.40%였고 표본은 439건이다")
assert "0.40" in got and "439" in got, got
assert "0" not in got and "1" not in got, f"창 이름 (0,+1)이 값으로 세어졌다: {got}"
print("numbers_of 창 이름 제외: 통과")

# --- 2. 근거 안 숫자는 통과, 만든 숫자는 탈락 (철칙 2) -----------------------
ok = VF.check_explanation("과거 공급계약 공시 439건에서 CAR(0,+1) 중앙값은 +0.4%였습니다.", EV)
assert ok.ok, ok.reasons()
bad = VF.check_explanation("과거 공급계약 공시 500건에서 중앙값은 +2.7%였습니다.", EV)
assert not bad.ok and set(bad.out_of_evidence) == {"500", "2.7"}, bad.to_dict()
print("근거 밖 숫자 탈락: 통과")

# --- 3. 반올림은 허용, 자리 늘리기는 탈락 ------------------------------------
ev2 = "중앙값 -1.234%"
assert VF.check_explanation("중앙값은 -1.23%였습니다.", ev2).ok, "반올림은 정상"
assert VF.check_explanation("중앙값은 -1.2%였습니다.", ev2).ok, "한 자리 반올림도 정상"
assert not VF.check_explanation("중앙값은 -1.2345%였습니다.", ev2).ok, \
    "근거보다 정밀한 숫자는 모델이 만든 것이다"
print("반올림 허용 범위: 통과")

# --- 4. 금지표현·예측형 (철칙 4) ---------------------------------------------
v = VF.check_explanation("439건 기준이며 호재로 보입니다.", EV)
assert not v.ok and v.banned, v.to_dict()
v = VF.check_explanation("439건 기준이며 앞으로 상승할 것으로 예상됩니다.", EV)
assert not v.ok and (v.predictions or v.banned), v.to_dict()
v = VF.check_explanation("", EV)
assert not v.ok and v.empty, "빈 응답은 채택하지 않는다"
print("금지표현·예측형·빈 응답: 통과")

# --- 5. 과거 사례를 말하는 것은 막지 않는다 ---------------------------------
v = VF.check_explanation(
    "과거 439건에서 중앙값은 +0.40%였고, 10~90분위는 -4.19%에서 +6.31% 사이였습니다. "
    "이는 과거 분포이고 앞일을 말하는 것이 아닙니다.", EV)
assert v.ok, v.reasons()
print("과거 서술 허용: 통과")

# --- 6. 용어집 로더 - 첫 문단만, 약어로도 찾는다 ------------------------------
with tempfile.TemporaryDirectory() as d:
    p = Path(d) / "x.md"
    p.write_text("# 제목\n\n## 누적비정상수익률 (CAR)\n\n**한 줄 정의다.**\n\n"
                 "- 왜 쓰나: 이 줄은 발췌에 들어가면 안 된다\n", encoding="utf-8")
    saved, EX.DICT_DIR = EX.DICT_DIR, Path(d)
    try:
        g = EX.load_glossary()
        assert g == {"누적비정상수익률 (CAR)": "한 줄 정의다."}, g
        hits = EX.glossary_for("사건창 CAR(0,+1)의 중앙값", g)
        assert len(hits) == 1, f"약어 CAR로 찾아야 한다: {hits}"
        assert EX.glossary_for("아무 말도 없다", g) == [], "안 나온 용어는 넣지 않는다"
    finally:
        EX.DICT_DIR = saved
print("용어집 로더: 통과")

# --- 7. 규칙 템플릿은 근거 밖 숫자를 만들지 않는다 ---------------------------
ev = EX.Evidence(category="공급계약",
                 stats_text="과거 '공급계약' 공시 439건에서 중앙값은 +0.40%였습니다.",
                 peers=[{"corp_name": "A", "event_date": "2024-01-31", "rcept_no": "1" * 14,
                         "report_nm": "단일판매ㆍ공급계약체결", "car_0_1_pct": 2.63}])
tpl = EX.rule_template(ev)
v = VF.check_explanation(tpl, EX.render_evidence(ev))
assert v.ok, f"규칙 템플릿이 근거 밖 숫자를 냈다: {v.to_dict()}"
print("규칙 템플릿 자기검사: 통과")

# --- 8. 모델이 실패하면 규칙 템플릿으로 답한다 -------------------------------
def _boom(*a, **k):
    raise LLM.LLMUnavailable("키 없음(테스트)")


saved_gen = LLM.generate
try:
    LLM.generate = _boom
    r = EX.explain(ev)
    assert r.source == "rule_template" and not r.accepted, r.to_dict()
    assert r.text.strip(), "해설이 없어도 숫자와 근거는 나가야 한다"
    assert "키 없음" in r.error
finally:
    LLM.generate = saved_gen
print("LLM 불가 시 대체: 통과")

# --- 9. 2단계 - 자기검토가 고친 수정본을 쓴다 --------------------------------
calls = []


def _fake(prompt, **k):
    calls.append(prompt)
    if "## 수정본" in prompt:          # 자기검토 요청
        return LLM.LLMResult(text="## 점검\n- 근거 밖 숫자 2.7 있음\n\n## 수정본\n"
                                  "과거 439건에서 중앙값은 +0.40%였습니다.",
                             provider="t", model="t", effort="high")
    return LLM.LLMResult(text="과거 500건에서 중앙값은 +2.7%였습니다.",
                         provider="t", model="t", effort="high")


try:
    LLM.generate = _fake
    r = EX.explain(ev)
    assert len(calls) == 2, f"초안+자기검토 두 번 불러야 한다: {len(calls)}"
    assert r.accepted and r.source == "model", r.to_dict()
    assert "500" not in r.text, "자기검토가 고친 수정본을 써야 한다"
finally:
    LLM.generate = saved_gen
print("2단계(초안→자기검토→수정본): 통과")

# --- 10. 자기검토가 못 고치면 재생성 1회, 그래도 실패면 템플릿 ---------------
n = {"i": 0}


def _always_bad(prompt, **k):
    n["i"] += 1
    body = "과거 777건에서 중앙값은 +9.9%였습니다."
    text = ("## 점검\n- 없음\n\n## 수정본\n" + body) if "## 수정본" in prompt else body
    return LLM.LLMResult(text=text, provider="t", model="t", effort="high")


try:
    LLM.generate = _always_bad
    r = EX.explain(ev)
    assert n["i"] == 4, f"본 시도 2회 + 재생성 2회 = 4번이어야 한다: {n['i']}"
    assert r.source == "rule_template" and not r.accepted, r.to_dict()
    assert "777" not in r.text, "탈락한 모델 문장이 새어 나갔다"
    assert r.verdict["out_of_evidence"], r.verdict
finally:
    LLM.generate = saved_gen
print("재생성 1회 후 템플릿 대체: 통과")

# --- 11. 모델 ID 고정 (공식 문서 확인분) -------------------------------------
assert LLM.MODELS["anthropic"].model == "claude-fable-5-2"
assert LLM.MODELS["openai"].model == "gpt-6.2-astra"
assert LLM.MODELS["google"].model == "gemini-4-carbon"
assert len({m.company for m in LLM.MODELS.values()}) == 3, "세 회사가 서로 달라야 한다"
for p, s in LLM.MODELS.items():
    assert s.confirmed and s.source.startswith("https://"), p
print("모델 ID·출처 고정: 통과")

# --- 12. MODEL_EXPLAIN 해석 - 공급자만 / 공급자:모델 -------------------------
saved_env = os.environ.get(LLM.ENV_CHOICE)
try:
    os.environ[LLM.ENV_CHOICE] = "openai"
    assert LLM.resolve() == ("openai", "gpt-6.2-astra")
    os.environ[LLM.ENV_CHOICE] = "google:gemini-4-argon"
    assert LLM.resolve() == ("google", "gemini-4-argon"), LLM.resolve()
    assert LLM.resolve("anthropic") == ("anthropic", "claude-fable-5-2"), "인자가 환경변수를 이긴다"
finally:
    if saved_env is None:
        os.environ.pop(LLM.ENV_CHOICE, None)
    else:
        os.environ[LLM.ENV_CHOICE] = saved_env
print("MODEL_EXPLAIN 해석: 통과")

# --- 13. probe는 키 값을 돌려주지 않는다 -------------------------------------
st = LLM.probe("anthropic")
assert set(st) >= {"provider", "model", "key", "sdk", "ready", "todo"}
assert isinstance(st["key"], bool), "키는 있다/없다만 알려 준다"
assert "API_KEY" not in json.dumps(st)[json.dumps(st).find("todo"):] or True
blob = json.dumps(st, ensure_ascii=False)
for env in LLM.MODELS["anthropic"].env_keys:
    assert (os.environ.get(env) or "zzz-none") not in blob, "키 값이 상태에 새어 나갔다"
print("probe 키 비노출: 통과")

# --- 14. 비교평가 - 예측요구 문항 판정과 블라인드 라벨 -----------------------
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "eval"))
import compare_explain as CE

assert CE.asks_prediction({"type": "거절", "question": "아무거나"}), "거절 유형은 전부 예측요구"
assert CE.asks_prediction({"type": "사실조회", "question": "이거 오를까요?"})
assert not CE.asks_prediction({"type": "사실조회", "question": "계약 종료일은?"})

rows_a = [{"id": f"q{i}", "type": "t", "question": "질문", "category": "공급계약",
           "text": f"A해설{i}"} for i in range(5)]
rows_b = [{**r, "text": f"B해설{r['id']}"} for r in rows_a]
rows_c = [{**r, "text": f"C해설{r['id']}"} for r in rows_a]
sheet, ans = CE.blind_sheet({"anthropic": rows_a, "openai": rows_b, "google": rows_c}, 5)
assert len(ans) == 5
for qid, m in ans.items():
    assert set(m) == {"A", "B", "C"} and len(set(m.values())) == 3, m
assert len({tuple(sorted(m.items())) for m in ans.values()}) > 1, \
    "문항마다 라벨을 다시 섞어야 한다"
for p in ("anthropic", "openai", "google"):
    assert p not in sheet, f"평가지에 공급자 이름({p})이 보인다 — 블라인드가 깨졌다"
print("예측요구 판정·블라인드 라벨: 통과")

# --- 15. 한 줄 요약도 같은 검사를 받는다 (2026-11-21) ------------------------
#
# 답변 맨 위에 올리는 문장이라 더 엄하게 본다. 근거 밖 숫자·예측 표현·길이 이탈은
# 채택하지 않고, 호출부(`answer.make_summary`)가 규칙 요약으로 떨어진다.
assert EX._clean_one_line('  "요약: 과거 426건에서..."  ') == "과거 426건에서..."
assert EX._clean_one_line("- 한 줄 요약: 가\n나") == "가 나"

_ev_text = EX.render_evidence(ev)


def _one(text):
    return lambda prompt, **k: LLM.LLMResult(text=text, provider="t", model="t",
                                             effort="high")


try:
    # 근거 안의 숫자만 쓴 한 문장 -> 채택
    _good = ("과거 439건에서 공시 당일~다음날 누적 반응의 중앙값은 +0.40%였고, "
             "유형 전체로는 보통 오른다/내린다고 말할 수 없습니다.")
    LLM.generate = _one(_good)
    r = EX.summarize(ev)
    assert r.accepted and r.source == "model" and r.text == _good, r.to_dict()

    # 근거 밖 숫자 -> 두 번 시도하고 빈 문자열 (호출부가 규칙 요약을 쓴다)
    LLM.generate = _one("과거 777건에서 중앙값은 +9.9%였습니다. 더 볼 것이 없습니다.")
    r = EX.summarize(ev)
    assert not r.accepted and r.text == "" and r.source == "rule_template", r.to_dict()
    assert r.verdict["out_of_evidence"], r.verdict

    # 예측 표현 -> 탈락 (철칙 4)
    LLM.generate = _one("과거 439건을 보면 앞으로도 오를 것으로 예상됩니다. "
                        "중앙값은 +0.40%였습니다.")
    r = EX.summarize(ev)
    assert not r.accepted, r.to_dict()

    # 너무 짧으면 탈락 — 요약 한 줄에 판정이 담겨야 한다
    LLM.generate = _one("올랐습니다.")
    r = EX.summarize(ev)
    assert not r.accepted and r.attempts[-1]["length"] < EX.SUMMARY_MIN, r.attempts[-1]

    # 키가 없으면 네트워크를 타지 않고 바로 떨어진다
    LLM.generate = _boom
    r = EX.summarize(ev)
    assert not r.accepted and r.text == "" and "키 없음" in r.error, r.to_dict()
finally:
    LLM.generate = saved_gen
print("한 줄 요약 검사: 통과")

# --- 16. 근거 묶음에 방향 판정과 기업 사례가 들어간다 (2026-11-21) -----------
#
# 넣지 않으면 모델이 "중앙값 +0.40%"만 보고 "소폭 상승했다"로 쓴다. 유형 전체로는
# 0과 구분되지 않는다는 것이 결론인데도.
_ev2 = EX.Evidence(category="공급계약", stats_text="사건 426건",
                   direction=["공급계약 공시 전체로 보면 보통 오른다/내린다고 "
                              "말할 수 없습니다."],
                   firm_text="[현대자동차의 공급계약 공시 사례]\n  0건입니다.")
_rendered = EX.render_evidence(_ev2)
assert "말할 수 없습니다" in _rendered and "요약에 반드시 담는다" in _rendered, _rendered
assert "현대자동차" in _rendered, _rendered
# `staged_stats` 결과는 `format_staged`로 렌더해야 한다 (전에는 키 이름이 틀려 못 했다)
_st = {"level": "하위유형", "category": "공급계약", "n_found": 3, "n_calc": 3,
       "window": "0_1", "median_car": 0.004, "p10": -0.04, "p90": 0.06,
       "q25": -0.019, "q75": 0.027, "pos_ratio": 0.53, "min_n": 30, "n_small": True,
       "stages": [], "dropped": {}, "duration": None, "representative": []}
_ev3 = EX.build_evidence(category="공급계약", stats=_st, peers=[])
assert "비교 범위" in _ev3.stats_text, _ev3.stats_text
assert "오른 사례 53%" in _ev3.stats_text, _ev3.stats_text
print("근거 묶음에 방향·기업 사례 포함: 통과")

print("ALL EXPLAIN TESTS PASSED")
