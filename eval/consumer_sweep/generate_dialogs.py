#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""공시 EZ 연속 질문 생성기 — 실제 200개 기업·공시 종류로 '첫 질문 + 이어 묻기' 대화를 만들고 턴마다 기대 답을 붙인다.

이 스크립트가 답하는 질문: '그러면 …', '근데 …', '그 회사 …', '1달 기준으로는?'처럼 앞 질문에 기대는 말을
화면이 앞 기업·앞 주제로 제대로 이어 읽는가? (2026-11-24 '그러면'을 기업 이름으로 읽어 되묻던 문제에서 시작)

    python eval/consumer_sweep/generate_dialogs.py     # dialogs_generated.json을 다시 만든다(같은 seed면 같은 대화)
    python eval/consumer_sweep/run.py --dialogs-only   # 이 대화만 점검

대화 하나 = 턴 목록. 턴마다 {q, kinds?, corp?, type?, text?} — run.py의 generated_dialogs()가 화면과 같은 해석
(final_agent.resolve_turn)으로 돌려 맞춘다. 준비물: 최종 자료(python src/pipeline/fetch_final_data.py)
"""
from __future__ import annotations

import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from generate import A, TYPES, josa  # noqa: E402  (generate가 경로·DARTB_NO_LLM을 맞춘다)

SEED = 20261125
OUT = Path(__file__).parent / "dialogs_generated.json"
DIALOGS = 250

# 이어 묻는 말머리 — 빈 말머리도 섞는다
LEADS = ["", "", "", "그럼 ", "그러면 ", "근데 ", "그리고 ", "아니 ", "혹시 ", "그렇다면 ", "또 ", "그럼, ", "음 ",
         "그러면요 ", "그런데 ", "그래서 ", "아 그럼 ", "그럼 혹시 "]
FIRST = ["{c} {t} 공시 뒤 주가 어땠어?", "{c} {t} 공시 반응 알려줘", "{c} 최근 공시 뒤 주가", "{c} 최근 공시 보여줘",
         "{c} 재무비율 알려줘", "{c} {t} 공시 언제 나왔어?"]
TERMS = ["자사주", "유상증자", "공급계약", "잠정실적", "배당기준일", "전환사채", "정정공시", "코스피 대비"]
TITLES = {"R01": "영업(잠정)실적", "R03": "영업실적등에대한 전망", "R05": "단일판매 공급계약", "R18": "현금배당 결정",
          "R20": "자기주식 취득 결정", "R14": "유상증자 결정"}
REACTION_KINDS = ["이벤트반응", "기업공시반응", "사실조회", "확인불가"]


def main() -> int:
    rng = random.Random(SEED)
    data = A.load()
    labels = data.car.groupby("group")["label"].first().to_dict()
    have = data.car.groupby("group")["stock"].apply(set).to_dict()
    names = dict(data.companies[["stock", "name"]].itertuples(index=False, name=None))
    stocks = sorted(names)

    def labs(code):
        return TYPES[code][1] + [labels.get(code, "")]

    def pick_type(stock=None):
        codes = [k for k in TYPES if stock is None or stock in (have.get(k) or ())] or list(TYPES)
        code = rng.choice(codes)
        return code, rng.choice(TYPES[code][0])

    dialogs = []
    for _ in range(DIALOGS):
        stock = rng.choice(stocks)
        c = names[stock]
        code, word = pick_type(stock)
        first = rng.choice(FIRST)
        turns = [{"q": first.format(c=c, t=word), "corp": c}]
        reaction = "주가" in first or "반응" in first
        for _ in range(3):
            lead = rng.choice(LEADS)
            kind = rng.choice(["type", "type", "switch", "window", "ratio", "that", "correction", "correction",
                               "list", "term", "advice", "title"])
            if kind == "window" and not reaction:
                kind = "type"
            if kind == "type":
                code, word = pick_type(stock if rng.random() < .8 else None)
                q = rng.choice(["{t} 공시 반응은?", "{t} 공시는 어땠어?", "{t} 공시 뒤 주가는?", "{t} 했을 때는?"]).format(t=word)
                turns.append({"q": lead + q, "corp": c, "type": labs(code), "kinds": REACTION_KINDS})
                reaction = True
            elif kind == "switch":
                stock = rng.choice(stocks)
                c = names[stock]
                q = rng.choice(["{cn}?", "{c}도 알려줘", "{cn} 어때?", "{c}의 경우는?"]).format(c=c, cn=josa(c, "은는"))
                turns.append({"q": lead + q, "corp": c} if turns[-1].get("kinds") != ["거절"]
                             else {"q": lead + q, "kinds": ["거절"]})        # 예측을 물은 뒤 '현대차는?'은 같은 예측 → 거절
            elif kind == "window":
                q = rng.choice(["1달 기준으로는?", "일주일 뒤는?", "한 달 동안은?", "5거래일 기준으로 보면?"])
                turns.append({"q": lead + q, "corp": c, "kinds": REACTION_KINDS})
            elif kind == "ratio":
                q = rng.choice(["재무비율은?", "부채비율은?", "재무 상태는 어때?", "유동비율 알려줘"])
                turns.append({"q": lead + q, "corp": c, "kinds": ["사실조회", "되묻기", "확인불가"]})
                reaction = False
            elif kind == "that":
                q = rng.choice(["그 회사 최근 공시는?", "그 회사 배당 공시 반응은?", "그 기업 재무비율은?", "이 회사 공시 몇 건이야?"])
                turns.append({"q": lead + q, "corp": c})
            elif kind == "correction":
                code = rng.choice(list(TITLES))
                q = rng.choice(["{n} 공시에서 어떤게 기재정정 된거야?", "{n} 정정 공시 있어?", "{n} 공시 정정된 적 있어?",
                                "정정 공시 몇 건이야?"]).format(n=TITLES[code])
                turns.append({"q": lead + q, "corp": c, "kinds": ["사실조회", "확인불가"], "text": "정정"})
            elif kind == "title":
                q = rng.choice(["최근 공시 보여줘", "2025년 공시 몇 건이야?", "올해 공시 목록", "가장 최근 공시 언제야?"])
                turns.append({"q": lead + q, "corp": c, "kinds": ["사실조회", "확인불가"]})
            elif kind == "list":
                code, word = pick_type(stock)
                q = f"{word} 공시 언제 나왔어?"
                turns.append({"q": lead + q, "corp": c, "kinds": ["사실조회", "확인불가", "이벤트반응", "기업공시반응"]})
            elif kind == "term":
                t = rng.choice(TERMS)
                turns.append({"q": lead + f"{josa(t, '이가')} 뭐야?", "kinds": ["용어설명"]})
                reaction = False
            elif kind == "advice":
                q = rng.choice(["지금 사도 돼?", "앞으로 오를까?", "팔아야 할까?", "이거 호재야?"])
                turns.append({"q": lead + q, "kinds": ["거절"]})
            if kind not in ("type", "window", "switch"):        # 주가 반응이 아닌 질문 뒤의 '1달 기준으로는?'은 뜻이 모호하다
                reaction = False
        dialogs.append(turns)
    OUT.write_text(json.dumps(dialogs, ensure_ascii=False, indent=1), encoding="utf-8")
    n = sum(len(d) for d in dialogs)
    follow = sum(len(d) - 1 for d in dialogs)
    print(f"대화 {len(dialogs)}개 · 턴 {n}개(이어 묻기 {follow}) → {OUT.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
