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

import pandas as pd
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
    dialogs += more_families(rng, data, names, stocks, labs, pick_type, labels)
    OUT.write_text(json.dumps(dialogs, ensure_ascii=False, indent=1), encoding="utf-8")
    n = sum(len(d) for d in dialogs)
    follow = sum(len(d) - 1 for d in dialogs)
    print(f"대화 {len(dialogs)}개 · 턴 {n}개(이어 묻기 {follow}) → {OUT.name}")
    return 0


# ── 2차(2026-11-24 화면 점검: '3개월치로 보여줘'·'7월 29일부터 10월 30일까지'가 5건·하루치로 답함) — 유형을 넓힌 가족들 ──
AS_OF = pd.Timestamp(A.AS_OF)
LIST_FIRST = ["{c} 최근 공시", "{c} 공시 보여줘", "{c} 공시 목록 알려줘", "{c} 최근 공시 뭐 있어?", "{c} 공시 5개만"]
KNUM = {1: "한", 2: "두", 3: "세"}
COMPLAIN = ["이거는 5건만 가져온거잖아. ", "왜 이것만 나와? ", "5개밖에 없네. ", "이거 너무 적은데 ", "이게 다야? "]


def _range_phrase(rng):
    """(말, 기대 기간 라벨) — 연도 없는 날짜 범위·슬래시·점·상대 기간·연도 있는 범위."""
    kind = rng.choice(["md", "slash", "dot", "ymd", "rel_m", "rel_m_k", "rel_w", "rel_lead", "iso"])
    if kind in ("md", "slash", "dot", "ymd", "iso"):
        end = AS_OF - pd.Timedelta(days=rng.randint(0, 300))
        start = end - pd.Timedelta(days=rng.randint(5, 150))
        a, b = start.date().isoformat(), end.date().isoformat()
        m1, d1, m2, d2 = start.month, start.day, end.month, end.day
        if kind == "md":
            say = rng.choice(["{a}월 {b}일부터 {c}월 {d}일까지", "{a}월{b}일~{c}월{d}일", "{a}월 {b}일에서 {c}월 {d}일까지"])
        elif kind == "slash":
            say = "{a}/{b}~{c}/{d}"
        elif kind == "dot":
            say = "{a}.{b}~{c}.{d}"
        elif kind == "ymd":
            say = f"{start.year}년 " + "{a}월 {b}일부터 " + (f"{end.year}년 " if end.year != start.year else "") + "{c}월 {d}일까지"
        else:
            say = f"{a}~{b}"
        if kind != "iso" and kind != "ymd" and (AS_OF - start).days >= 365:
            return _range_phrase(rng)                       # 연도 없는 말은 1년 안쪽만(뜻이 하나로 정해지게)
        return say.format(a=m1, b=d1, c=m2, d=d2), f"{a}~{b}"
    if kind in ("rel_m", "rel_m_k"):
        n = rng.randint(1, 6) if kind == "rel_m" else rng.randint(1, 3)
        word = f"{n}개월치" if kind == "rel_m" else f"{KNUM[n]} 달치"
        return word, f"{(AS_OF - pd.DateOffset(months=n)).date().isoformat()}~{A.AS_OF}"
    if kind == "rel_w":
        n = rng.randint(1, 4)
        return f"{n}주치", f"{(AS_OF - pd.Timedelta(days=7 * n - 1)).date().isoformat()}~{A.AS_OF}"
    n = rng.randint(2, 6)
    return rng.choice(["최근 {n}개월", "지난 {n}개월"]).format(n=n), f"{(AS_OF - pd.DateOffset(months=n)).date().isoformat()}~{A.AS_OF}"


def more_families(rng, data, names, stocks, labs, pick_type, labels):
    out = []
    fin_stocks = sorted(set(stocks) & set(data.car["stock"]))
    # L. 목록 뒤 범위·개수·불만·종류 거르기·n번째 공시 — 150개 × 4턴
    for _ in range(150):
        stock = rng.choice(stocks)
        c = names[stock]
        turns = [{"q": rng.choice(LIST_FIRST).format(c=c), "corp": c, "kinds": ["사실조회"]}]
        for _ in range(3):
            lead = rng.choice(LEADS)
            kind = rng.choice(["range", "range", "count", "all", "complain", "filter", "nth", "nth_price"])
            if kind == "range":
                say, label = _range_phrase(rng)
                q = rng.choice(["{r}로 보여줘", "{r} 공시 보여줘", "기간을 {r}로 가져와줘", "{r} 거 다 보여줘", "{r}"]).format(r=say)
                turns.append({"q": lead + q, "corp": c, "kinds": ["사실조회", "확인불가"], "any": [label]})
            elif kind == "count":
                n = rng.choice([3, 7, 10, 15, 20, 30])
                q = rng.choice(["{n}건 보여줘", "{n}개만", "{n}개 보여줘", "최근 {n}건"]).format(n=n)
                turns.append({"q": lead + q, "corp": c, "kinds": ["사실조회"], "rows": n})
            elif kind == "all":
                q = rng.choice(["전부 보여줘", "다 보여줘", "더 보여줘", "나머지도 보여줘", "전체 목록 보여줘", "빠짐없이 다 알려줘"])
                turns.append({"q": lead + q, "corp": c, "kinds": ["사실조회"], "min_rows": 6})
            elif kind == "complain":
                say, label = _range_phrase(rng)
                q = rng.choice(COMPLAIN) + rng.choice(["{r}로 가져와줘", "{r} 거 보여줘", "기간을 {r}로 해줘"]).format(r=say)
                turns.append({"q": q, "corp": c, "kinds": ["사실조회", "확인불가"], "any": [label], "parts": 1})
            elif kind == "filter":
                code, word = pick_type(stock)
                q = rng.choice(["그 중에 {t} 공시만", "{t} 공시만 보여줘", "{t} 공시만 골라줘", "그 중 {t} 관련만"]).format(t=word)
                turns.append({"q": lead + q, "corp": c, "type": labs(code),
                              "kinds": ["사실조회", "확인불가", "이벤트반응", "기업공시반응"]})
            elif kind == "nth":
                n, word = rng.choice([(1, "첫 번째"), (2, "두 번째"), (3, "세 번째"), (1, "맨 위"), (1, "제일 위")])
                q = rng.choice(["{w} 공시 내용 알려줘", "{w} 거 요약해줘", "{w} 공시는 뭐야?"]).format(w=word)
                turns.append({"q": lead + q, "corp": c, "nth": n})
            else:
                n, word = rng.choice([(1, "첫 번째"), (2, "두 번째"), (1, "맨 위")])
                turns.append({"q": lead + f"{word} 공시 뒤 주가는?", "corp": c, "nth": n})
        out.append(turns)
    # R. 반응 뒤 사건창·하위 조건 — 80개 × 4턴
    for _ in range(80):
        stock = rng.choice(fin_stocks)
        c = names[stock]
        code, word = pick_type(stock)
        turns = [{"q": f"{c} {word} 공시 뒤 주가 어땠어?", "corp": c, "kinds": REACTION_KINDS}]
        for _ in range(3):
            lead = rng.choice(LEADS)
            q = rng.choice(["3일 뒤는?", "이틀 뒤는?", "한 달 뒤는?", "일주일 기준으로는?", "공시 전에는?", "20거래일 기준으로",
                            "2025년만 보면?", "작년 것만 보면?", "그 중 가장 많이 오른 건?", "가장 최근 건은?",
                            "그 중 제일 많이 떨어진 건?", "몇 건이야?"])
            turns.append({"q": lead + q, "corp": c, "kinds": REACTION_KINDS + ["되묻기"]})
        out.append(turns)
    # F. 재무비율 되묻기에 답하기 — 60개 × 3턴
    for _ in range(60):
        c = names[rng.choice(stocks)]
        turns = [{"q": rng.choice(["{c} 재무비율 알려줘", "{c} 재무 상태 어때"]).format(c=c), "corp": c, "kinds": ["되묻기"]},
                 {"q": rng.choice(["최근", "지금", "최신 걸로", "응 최근 기준", "2026년 상반기", "작년 말", "2025-12-31", "올해",
                                   "2026-10-30", "가장 최근 걸로 보여줘"]),
                  "corp": c, "kinds": ["사실조회", "확인불가"]},
                 {"q": rng.choice(LEADS) + rng.choice(["부채비율은?", "현금은 얼마야?", "1년 전이랑 비교하면?", "영업이익률은?"]),
                  "corp": c, "kinds": ["사실조회", "확인불가", "되묻기"]}]
        out.append(turns)
    # D. 날짜 말투 — 60개 × 2턴
    for _ in range(60):
        stock = rng.choice(stocks)
        c = names[stock]
        when = AS_OF - pd.Timedelta(days=rng.randint(0, 400))
        say = rng.choice([f"{when.year}년{when.month}월{when.day}일", f"{when.year % 100}/{when.month}/{when.day}",
                          f"{when.year}.{when.month:02d}.{when.day:02d}", "어제", "그저께", "지난주", "이번 주", "지난달",
                          f"{when.month}월 초", f"{when.month}월 말", f"{when.year}년 {when.month}월 중순"])
        turns = [{"q": f"{c} {say} 공시", "corp": c, "kinds": ["사실조회", "확인불가", "기업공시반응"]},
                 {"q": rng.choice(LEADS) + rng.choice(["그 공시 뒤 주가는?", "다른 날은?", "전부 보여줘", "하나만 자세히"]),
                  "corp": c}]
        out.append(turns)
    # M. 말 걸기·짧은 대답 — 30개 × 3턴(막연한 되묻기·예외만 잡는다)
    for _ in range(30):
        c = names[rng.choice(stocks)]
        turns = [{"q": f"{c} 최근 공시", "corp": c},
                 {"q": rng.choice(["응", "ㅇㅇ", "고마워", "좋아", "음..", "그래서?", "다시 보여줘", "뭐라고?", "잘 모르겠어"])},
                 {"q": rng.choice(["처음 질문 다시", "아까 그 회사 배당은?", "그 회사 공시 몇 건이야?", "됐어 다른 거 물어볼게"])}]
        out.append(turns)
    return out


if __name__ == "__main__":
    raise SystemExit(main())
