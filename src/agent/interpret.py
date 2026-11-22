"""질문 해석 — 해설 모델이 자유 질문을 **정해진 선택지 안에서** 구조화한다 (계산은 하지 않는다).

이 모듈이 답하는 질문
  - 규칙(정규식)이 못 알아듣는 말투("주가에 영향 줄 만한 최근 공시", "CAR 보여 줄 수 있는 공시")를
    어떻게 기존 계산 경로(agent200의 반응·재무·항목·최근 공시)로 보내나?

원칙 (CLAUDE.md 철칙 2·3·4)
  - 모델은 **무엇을 묻는지만** 고른다: 의도·기업·공시 유형·항목·연도·개수·정렬. 숫자를 만들지 않는다.
  - 모든 칸은 **목록 안의 값**이어야 한다. 기업은 200개 이름표, 유형은 agent200.TYPE_RULES의 유형명,
    항목은 FIELD_RULES의 이름. 목록 밖이면 그 칸을 버린다(지어낸 기업·유형으로 답하지 않는다).
  - 투자 판단·범위 밖 거절은 이 모듈 **앞에서** 규칙으로 먼저 걸러진다(agent200.answer). 모델이 거절을 풀 수 없다.
  - 모델을 못 부르거나 형식이 틀리면 None → 규칙 라우팅 그대로.

쓰는 법
  python src/agent/interpret.py "현대차 주가에 영향 줄 만한 최근 공시 1개 알려줘"
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

INTENTS = {
    "이벤트반응": "공시 유형이 나왔을 때 과거 주가 반응(여러 사례의 분포·가운데 값). 기업을 말했으면 그 기업 사례",
    "기업공시반응": "특정 기업의 개별 공시 몇 건과 각 공시의 주가 반응(CAR). '최근 공시 반응', '영향이 컸던 공시', 'CAR 보여줘'",
    "재무위험": "기업의 재무비율·재무위험 점수·재무 상태",
    "항목조회": "공시에 적힌 특정 값(계약금액·배당금·지분율 등)",
    "최근공시": "기업의 최근 공시 목록(반응은 묻지 않음)",
    "데이터현황": "공시가 몇 건인지(전체·기업·업종·유형·연도별 건수)",
    "예측요구": "앞으로 나올 공시·주가 영향·호재를 예측해 달라는 질문(미래)",
    "지원안함": "알림·실시간 요약·뉴스·차트 그리기 등 이 에이전트에 없는 기능 요청",
    "되묻기": "기업도 공시 유형도 알 수 없어 다시 물어야 함",
}
ORDERS = ("최근순", "반응큰순", "상승큰순", "하락큰순")
# 화면에 보여 줄 쉬운 말 (내부 이름을 그대로 노출하지 않는다)
INTENT_WORDS = {"이벤트반응": "이 공시가 나왔을 때 과거 주가 반응", "기업공시반응": "이 기업의 공시별 주가 반응",
                "재무위험": "재무 상태", "항목조회": "공시에 적힌 값", "최근공시": "최근 공시 목록",
                "데이터현황": "공시 건수", "예측요구": "앞으로의 예측(답하지 않음)", "지원안함": "없는 기능",
                "되묻기": "다시 물어보기"}
ORDER_WORDS = {"최근순": "최근 순", "반응큰순": "오르내림이 컸던 순", "상승큰순": "많이 오른 순", "하락큰순": "많이 내린 순"}
EFFORT = "low"
MAX_TOKENS = 600


def _options():
    import agent200 as A
    types = list(dict.fromkeys(n for _, names, _ in A.TYPE_RULES for n in names))
    fields = [lab for _, _, lab in A.FIELD_RULES]
    return A, types, fields


def system_prompt() -> str:
    A, types, fields = _options()
    sectors = list(A.SECTORS)
    intents = "\n".join(f"  - {k}: {v}" for k, v in INTENTS.items())
    return (
        "너는 한국 상장사 공시 질문을 분류하는 파서다. 답을 쓰지 말고 JSON 한 개만 출력한다.\n"
        "숫자를 계산하거나 지어내지 않는다. 모르면 null.\n\n"
        "출력 형식:\n"
        '{"intent": 의도, "company": 기업명 또는 null, "type": 공시유형 또는 null, '
        '"detail": 유형 안의 세부(예: 증가, 감소, 주주배정, 대형) 또는 null, "field": 항목 또는 null, '
        '"sector": 업종 또는 null, "year": 연도 숫자 또는 null, "n": 보여 줄 개수(1~20) 또는 null, '
        '"order": "최근순"|"반응큰순"|"상승큰순"|"하락큰순"}\n\n'
        f"의도(intent)는 다음 중 하나:\n{intents}\n\n"
        "공시유형(type)은 다음 목록의 글자 그대로만 쓴다:\n  " + " / ".join(types) + "\n"
        "  예: '실적 발표'→잠정실적, '수주'→공급계약 체결, '자사주 매입'→자기주식 취득(직접)\n\n"
        "항목(field)은 다음 목록의 글자 그대로만 쓴다:\n  " + " / ".join(fields) + "\n\n"
        "업종(sector)은 다음 목록의 글자 그대로만 쓴다:\n  " + " / ".join(sectors) + "\n\n"
        "기업(company)은 질문에 나온 기업 이름을 정식 이름으로(예: 삼전→삼성전자, 현차→현대차). 없으면 null.\n"
        "판단 기준:\n"
        "  - 과거에 '주가에 영향이 컸던/중요한 공시' → 기업공시반응 + 반응큰순. '좋았던/긍정적' → 상승큰순, '나빴던/부정적' → 하락큰순\n"
        "  - '최근 공시의 반응·CAR' → 기업공시반응 + 최근순\n"
        "  - '앞으로', '나올', '미칠', '될 소식'처럼 미래를 묻으면 → 예측요구 (과거를 묻는 말로 바꾸지 않는다)\n"
        "  - '몇 개', '몇 건', '건수' → 데이터현황\n"
        "  - 알림·자동 요약·실시간·뉴스 → 지원안함\n"
        "  - 질문에 없는 기업·유형을 채워 넣지 않는다. 앞선 대화는 모른다."
    )


def _resolve_company(A, name) -> str | None:
    if not name:
        return None
    name = str(name).strip()
    table = A.name_table()
    if name in table:
        return table[name]
    return A.find_corp(name)


def parse(raw: str) -> dict | None:
    """모델 글자 → JSON dict. 코드 블록·앞뒤 말이 섞여도 첫 객체만 읽는다."""
    m = re.search(r"\{.*\}", raw or "", re.S)
    if not m:
        return None
    try:
        d = json.loads(m.group(0))
    except json.JSONDecodeError:
        return None
    return d if isinstance(d, dict) else None


def validate(d: dict) -> dict | None:
    """목록 밖 값은 버린다. 의도가 목록 밖이면 전체를 버린다(None)."""
    A, types, fields = _options()
    intent = d.get("intent")
    if intent not in INTENTS:
        return None
    out = {"intent": intent, "corp": _resolve_company(A, d.get("company")),
           "company_raw": d.get("company"),
           "type": d.get("type") if d.get("type") in types else None,
           "detail": str(d.get("detail") or "")[:40],
           "field": d.get("field") if d.get("field") in fields else None,
           "sector": d.get("sector") if d.get("sector") in A.SECTORS else None,
           "year": None, "n": None, "order": d.get("order") if d.get("order") in ORDERS else "최근순"}
    try:
        y = int(d.get("year")) if d.get("year") is not None else None
        out["year"] = y if y and 2022 <= y <= 2026 else None
    except (TypeError, ValueError):
        pass
    try:
        n = int(d.get("n")) if d.get("n") is not None else None
        out["n"] = max(1, min(20, n)) if n else None
    except (TypeError, ValueError):
        pass
    return out


def interpret(question: str, *, provider: str | None = None, model: str | None = None) -> dict | None:
    """질문 → 검증된 해석 dict. 모델을 못 부르거나 형식이 틀리면 None."""
    import llm as LLM
    try:
        r = LLM.generate(f"질문: {question}", system=system_prompt(), provider=provider, model=model,
                         effort=EFFORT, max_tokens=MAX_TOKENS)
    except Exception:                                    # noqa: BLE001 — 키·네트워크 문제는 규칙으로
        return None
    d = parse(r.text)
    return validate(d) if d else None


def describe(p: dict, corp_name: str | None) -> str:
    """화면에 '이렇게 이해했어요'로 보여 줄 한 줄 — 내부 이름이 아니라 쉬운 말로."""
    parts = []
    if corp_name:
        parts.append(corp_name)
    if p.get("sector"):
        parts.append(f"{p['sector']} 업종")
    if p.get("type"):
        parts.append(p["type"] + (f"({p['detail']})" if p.get("detail") else "") + " 공시")
    if p.get("field"):
        parts.append(p["field"])
    if p.get("year"):
        parts.append(f"{p['year']}년")
    parts.append(INTENT_WORDS.get(p["intent"], p["intent"]))
    if p["intent"] == "기업공시반응":
        parts.append(f"{p.get('n') or 5}건, {ORDER_WORDS.get(p['order'], p['order'])}")
    return " · ".join(parts)


def main(argv=None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:                                    # noqa: BLE001
        pass
    q = " ".join(argv if argv is not None else sys.argv[1:]) or "현대차 주가에 영향 줄 만한 최근 공시 1개 알려줘"
    print(json.dumps(interpret(q), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
