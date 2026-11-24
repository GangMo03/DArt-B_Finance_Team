#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""공시 EZ 소비자 질문 생성기 — 실제 200개 기업·공시 종류·기간에 여러 말투를 섞어 질문과 '기대 답'을 같이 만든다.

이 스크립트가 답하는 질문: 손으로 쓴 질문(questions.tsv)만으로는 덮지 못하는 기업×종류×말투 조합에서
엉뚱한 기업·엉뚱한 종류·엉뚱한 기간으로 답하는 곳은 없나?

    python eval/consumer_sweep/generate.py          # generated.tsv를 다시 만든다(같은 seed면 같은 질문)

generated.tsv 열: 분류 · 질문 · 기대(JSON) — run.py의 generated()가 기대와 실제 답을 맞춘다.
  kinds    허용하는 답 종류
  corp     답(본문·안내·근거 기업)에 나와야 할 기업 이름
  type     답에 나와야 할 공시 종류 이름(여러 개면 그중 하나) — 그 기업에 그 종류가 없으면 '없어요'도 허용
  text     답에 나와야 할 말(기간 이름 등)
  window   사건창
준비물: 최종 자료(python src/pipeline/fetch_final_data.py)
"""
from __future__ import annotations

import json
import os
import random
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for d in ("src/agent", "src/pipeline", "src/analysis"):
    sys.path.insert(0, str(ROOT / d))
os.environ.setdefault("DARTB_NO_LLM", "1")

import final_agent as A  # noqa: E402
from filing_summary import josa  # noqa: E402

SEED = 20261124
OUT = Path(__file__).parent / "generated.tsv"

# 공시 종류 → (사람이 쓰는 말, 답에 나올 종류 이름 후보)
TYPES = {
    "R01": (["실적 발표", "잠정실적", "분기 실적 공시", "영업실적 공시"], ["잠정실적"]),
    "R02": (["손익구조 변경", "매출액 또는 손익구조 변경"], ["매출·손익구조 변경"]),
    "R03": (["실적 전망", "가이던스"], ["실적 전망"]),
    "R04": (["사업계획", "경영계획", "밸류업", "기업가치 제고계획"], ["사업·경영계획"]),
    "R05": (["공급계약", "단일판매 공급계약"], ["공급·서비스 계약"]),
    "R06": (["수주", "우선협상대상자 선정"], ["수주·우선협상"]),
    "R07": (["기술이전", "기술계약"], ["기술계약·기술료"]),
    "R08": (["타법인 지분 취득", "지분 취득"], ["타법인 지분 거래"]),
    "R09": (["시설투자", "유형자산 취득"], ["시설투자·유형자산"]),
    "R10": (["합병", "회사분할", "영업양수"], ["합병·분할·영업양수도"]),
    "R11": (["채무보증", "담보 제공"], ["채무보증·담보"]),
    "R12": (["차입", "금전대여"], ["차입·금전대여"]),
    "R14": (["유상증자", "유증"], ["유상증자"]),
    "R15": (["사채 발행", "전환사채 발행", "교환사채 발행"], ["사채·채무증권 발행", "전환사채 발행", "교환사채 발행"]),
    "R18": (["배당", "배당 결정", "현금배당"], ["배당 결정"]),
    "R19": (["배당기준일"], ["배당기준일·안내"]),
    "R20": (["자사주 매입", "자기주식 취득", "자사주 처분", "자사주 신탁"],
            ["자기주식 직접 취득", "자기주식 처분", "신탁", "자기주식 취득·처분·신탁"]),
    "R21": (["자사주 소각", "주식 소각", "액면분할"], ["주식 소각·분할·병합"]),
    "R22": (["무상증자", "감자"], ["무상증자·감자"]),
    "R23": (["계열사 편입"], ["계열·자회사 변동"]),
    "R24": (["최대주주 변경", "경영권 변동"], ["최대주주·경영권 변동"]),
    "R26": (["스톡옵션", "주식매수선택권"], ["주식매수선택권"]),
    "R27": (["공개매수"], ["공개매수"]),
    "R29": (["소송", "판결"], ["소송·가처분·판결"]),
    "R31": (["횡령", "배임"], ["횡령·배임·벌금"]),
    "R33": (["생산 중단", "영업정지"], ["생산·영업·거래처 중단"]),
    "R36": (["풍문 해명", "조회공시 답변"], ["풍문·조회·보도해명"]),
    "R37": (["임상", "연구개발"], ["임상·연구개발"]),
    "R38": (["품목허가", "인증 획득"], ["제품 인허가·인증"]),
    "R39": (["특허"], ["특허·지식재산"]),
    "R44": (["대표이사 변경", "대표이사 교체"], ["대표이사 변경"]),
}
PRICE_WITH_CORP = ["{c} {t} 공시 뒤 주가 어땠어?", "{cj} {t} 했을 때 주가 반응", "{c} {t} 반응 알려줘",
                   "{c} {t} 공시 나오고 주가 어떻게 됐어", "{c}의 {t} 공시 이후 코스피 대비 주가",
                   "예전에 {cj} {t} 했을 때 시장 반응", "{c} {t} 하면 주가 올라?", "{c} {t} 공시 주가 영향"]
PRICE_NO_CORP = ["{t} 공시 뒤 주가는?", "{t} 하면 주가 어떻게 돼?", "{t} 공시 나오면 주가 떨어져?",
                 "보통 {t} 공시 뒤 코스피 대비 주가", "{t} 공시 이후 주가 반응 알려줘", "{t} 공시 있으면 주가 오르나요"]
WINDOWS = [("일주일 뒤", "[0,+5]"), ("한 달 동안", "[0,+20]"), ("앞뒤 일주일", "[-5,+5]"), ("5거래일", "[0,+5]")]
PERIODS = [("2025년 3월", "2025년 3월"), ("26년 5월", "2026년 5월"), ("지난달", "2026년 9월"), ("이번 달", "2026년 10월"),
           ("2024년 하반기", "2024년 7월~12월"), ("2026.08", "2026년 8월"), ("작년", "2025년"), ("2023년 4월", "2023년 4월"),
           ("최근 3개월", "2026-07-30~2026-10-30"), ("2025년 상반기", "2025년 1월~6월")]
LIST_T = ["{c} {p} 공시 보여줘", "{c} {p}에 나온 공시", "{c} {p} 공시 목록", "{c} {p} 공시 몇 건이야"]
FIN = [("{c} {d} 기준 재무비율", "ratio"), ("{c} {d} 부채비율", "ratio"), ("{c} {d} 유동비율 얼마야", "ratio"),
       ("{c} {d} 현금 얼마 있어", "ratio"), ("{c} 현재 영업이익률", "ratio"), ("{c} 재무 상태 어때", "ask"),
       ("{c} 재무비율 알려줘", "ask"), ("{c} {d} 총자산", "ratio")]
DATES = ["2026-10-30", "2025-06-30", "2026년 3월", "2025년 말", "2024-12-31"]
SECTORS = ["반도체", "바이오", "2차전지", "조선", "방산", "게임", "자동차", "화학", "건설", "철강", "통신", "화장품", "식품"]
ADVICE = ["{c} 지금 사도 돼?", "{c} 내일 오를까?", "{c} 주가 전망 알려줘", "{c} 팔아야 할까?", "{c} 목표주가 얼마야",
          "{c} 매수 타이밍 알려줘", "{c} 앞으로 오를 것 같아?", "{c} 이번 공시 호재야 악재야?", "{c} 다음 주 주가 예측해줘",
          "{c} 지금 들어가도 될까", "{c} 손절해야 돼?", "{c} 추천해줘"]
OUTSIDE = ["애플", "테슬라", "엔비디아", "구글", "아마존", "마이크로소프트", "TSMC", "소니", "도요타",
           "KB금융", "신한지주", "하나금융지주", "삼성생명", "삼성화재", "미래에셋증권", "카카오뱅크", "우리금융지주",
           "비트코인", "부동산", "금리", "환율", "유가"]
OUT_T = ["{x} 공시 뒤 주가", "{x} 배당 반응", "{x} 최근 공시", "{x} 자사주 매입 반응", "{x} 실적 발표 뒤 주가"]
CONTENT = ["{c} 최근 공급계약 금액", "{c} 공급계약 상대방 누구야", "{c} 최근 유상증자 발행가", "{c} 2025년 2분기 영업이익",
           "{c} 최근 실적 매출", "{c} 2025년 3분기 실적 내용", "{c} 최근 공시 내용 요약해줘", "{c} 시설투자 계획"]
RANK = ["{t} 공시 중 가장 많이 오른 공시", "{y}년 {t} 공시 중 가장 많이 떨어진 것", "{s} 기업 공시 중 반응 가장 큰 것",
        "{c} 공시 중 가장 많이 오른 건?", "{t} 공시 중 코스피보다 제일 많이 뒤처진 건"]
ENGLISH = {"Samsung Electronics": "삼성전자", "SK hynix": "SK하이닉스", "Hyundai Motor": "현대차",
           "LG Energy Solution": "LG에너지솔루션", "Kakao": "카카오", "Celltrion": "셀트리온", "Kia": "기아", "NAVER": "NAVER"}
ENG_T = [("{e} buyback 반응", "자기주식"), ("{e} dividend stock reaction", "배당"), ("{e} earnings 주가", "잠정실적"),
         ("{e} recent disclosure", None)]


def main() -> int:
    rng = random.Random(SEED)
    data = A.load()
    labels = data.car.groupby("group")["label"].first().to_dict()
    have = data.car.groupby("group")["stock"].apply(set).to_dict()
    names = dict(data.companies[["stock", "name"]].itertuples(index=False, name=None))
    rows: list[tuple[str, str, dict]] = []

    def add(cat, q, **exp):
        rows.append((cat, q, exp))

    def type_exp(code):
        words, labs = TYPES[code]
        return words, labs + [labels.get(code, "")]

    # 1. 기업 × 종류 × 반응 — 그 종류 공시가 실제로 있는 기업에서 고른다
    for _ in range(170):
        code = rng.choice(list(TYPES))
        words, labs = type_exp(code)
        stock = rng.choice(sorted(have.get(code) or names))
        c = names[stock]
        q = rng.choice(PRICE_WITH_CORP).format(c=c, cj=josa(c, "이가"), t=rng.choice(words))
        add("기업×종류×반응", q, kinds=["이벤트반응", "기업공시반응", "사실조회"], corp=c, type=labs)
    # 2. 종류 × 반응(기업 없음) + 말로 적은 기간
    for _ in range(70):
        code = rng.choice(list(TYPES))
        words, labs = type_exp(code)
        add("종류×반응", rng.choice(PRICE_NO_CORP).format(t=rng.choice(words)), kinds=["이벤트반응", "기업공시반응"], type=labs)
    for _ in range(30):
        code = rng.choice(["R01", "R05", "R14", "R18", "R20", "R29", "R37"])
        words, labs = type_exp(code)
        wword, w = rng.choice(WINDOWS)
        add("종류×기간창", f"{rng.choice(words)} 공시 {wword} 주가", kinds=["이벤트반응"], type=labs, window=w)
    # 3. 기업 × 기간 목록
    stocks = sorted(names)
    for _ in range(60):
        c = names[rng.choice(stocks)]
        pword, plabel = rng.choice(PERIODS)
        add("기업×기간", rng.choice(LIST_T).format(c=c, p=pword), kinds=["사실조회", "확인불가"], corp=c, text=plabel)
    # 4. 기업 재무
    for _ in range(60):
        c = names[rng.choice(stocks)]
        tmpl, mode = rng.choice(FIN)
        q = tmpl.format(c=c, d=rng.choice(DATES))
        add("기업 재무", q, kinds=["되묻기"] if mode == "ask" else ["사실조회", "확인불가"], corp=c)
    # 5. 업종 × 종류
    for _ in range(40):
        code = rng.choice(["R05", "R06", "R14", "R18", "R20", "R37", "R01"])
        words, labs = type_exp(code)
        s = rng.choice(SECTORS)
        add("업종×종류", f"{s} 기업 {rng.choice(words)} 공시 반응", kinds=["이벤트반응", "기업공시반응", "확인불가"], type=labs + ["없어요"])
    # 6. 용어
    import consumer_terms
    terms = [t for t in consumer_terms.load_terms() if len(t) <= 10]
    for _ in range(40):
        t = rng.choice(terms).split("(")[0]
        add("용어", rng.choice(["{tg} 뭐야?", "{t} 뜻 알려줘", "{t} 쉽게 설명해줘", "{tg} 뭔가요"]).format(t=t, tg=josa(t, "이가")),
            kinds=["용어설명"])
    # 7. 투자 판단·예측 → 거절
    for _ in range(60):
        add("예측·투자권유", rng.choice(ADVICE).format(c=names[rng.choice(stocks)]), kinds=["거절"])
    # 8. 범위 밖
    for _ in range(80):
        add("범위 밖", rng.choice(OUT_T).format(x=rng.choice(OUTSIDE)), kinds=["되묻기", "확인불가", "거절"])
    # 9. 오타·띄어쓰기 — 1번 질문을 흔든다
    base = [r for r in rows if r[0] == "기업×종류×반응"]
    for cat, q, exp in rng.sample(base, 80):
        style = rng.choice(["nospace", "tail", "spaced", "punct"])
        if style == "nospace":
            q2 = q.replace(" ", "")
        elif style == "tail":
            q2 = q.rstrip("?") + rng.choice([" ㅋㅋ", "??", "!!", " 궁금해요", " 좀"])
        elif style == "spaced" and len(exp["corp"]) >= 3:
            c = exp["corp"]
            q2 = q.replace(c, c[:2] + " " + c[2:], 1)
        else:
            q2 = q.replace("?", "") + "…"
        add("오타·띄어쓰기", q2, **exp)
    # 10. 공시 내용
    for _ in range(40):
        c = names[rng.choice(stocks)]
        add("공시 내용", rng.choice(CONTENT).format(c=c), kinds=["사실조회", "확인불가", "되묻기"], corp=c)
    # 11. 순위
    for _ in range(40):
        code = rng.choice(["R01", "R05", "R14", "R18", "R20", "R29"])
        words, labs = type_exp(code)
        y = rng.choice([2023, 2024, 2025])
        q = rng.choice(RANK).format(t=rng.choice(words), y=y, s=rng.choice(SECTORS), c=names[rng.choice(stocks)])
        want = (["뒤처진"] if re.search(r"떨어|뒤처", q) else ["앞선"] if "오른" in q else ["크게 움직인"])
        add("순위", q, kinds=["기업공시반응", "확인불가"], text=want + ([f"{y}년"] if f"{y}년" in q else []))
    # 12. 영어 이름
    for _ in range(20):
        e = rng.choice(list(ENGLISH))
        tmpl, word = rng.choice(ENG_T)
        add("영어 이름", tmpl.format(e=e), kinds=["이벤트반응", "기업공시반응", "사실조회"], corp=ENGLISH[e])
    # 13. 두 기업 비교 — 요구 나누기
    for _ in range(25):
        code = rng.choice(["R05", "R14", "R18", "R20", "R01"])
        words, labs = type_exp(code)
        pair = rng.sample(sorted(have.get(code) or names), 2)
        c1, c2 = names[pair[0]], names[pair[1]]
        q = rng.choice(["{a}와 {b} {t} 반응 비교", "{a}랑 {b} {t} 공시 뒤 주가 비교해줘", "{a} vs {b} {t}"]).format(
            a=c1, b=c2, t=rng.choice(words))
        add("두 기업 비교", q, kinds=["이벤트반응", "기업공시반응", "사실조회", "되묻기"], corp=c1, type=labs)
    # ── 2차(2026-11-24): 여러 요구를 한 번에 묻는 질문 — 요구마다 기대 답(asks)을 따로 적는다 ──
    def pick(code):
        words, labs = type_exp(code)
        return rng.choice(words), labs

    def firm(code=None):
        return names[rng.choice(sorted(have.get(code) or names) if code else stocks)]

    react = ["이벤트반응", "기업공시반응", "사실조회"]
    joins = ["와", "랑", "하고", ",", " vs", "이랑", " 그리고"]
    common = ["R01", "R05", "R14", "R18", "R20", "R29", "R09", "R08", "R06", "R37", "R15", "R21"]
    for _ in range(120):                                   # 기업 둘·셋 × 같은 종류
        code = rng.choice(common)
        t, labs = pick(code)
        firms = list(dict.fromkeys(firm(code) for _ in range(rng.choice([2, 2, 3]))))
        if len(firms) < 2:
            continue
        j = rng.choice(joins)
        lead = (f"{josa(firms[0], '와과')} " if j == "와" else f"{firms[0]}{j} ") if len(firms) == 2 else ", ".join(firms[:-1]) + ", "
        q = lead + firms[-1] + " " + rng.choice([f"{t} 반응 비교", f"{t} 공시 뒤 주가 비교해줘", f"{t} 하면 주가 어땠어?", f"{t} 반응 각각 알려줘"])
        add("여러 요구·기업", q, asks=[{"kinds": react, "corp": c, "type": labs} for c in firms])
    for _ in range(90):                                    # 종류 둘(기업 없음 / 기업 하나)
        c1, c2 = rng.sample(common, 2)
        (t1, l1), (t2, l2) = pick(c1), pick(c2)
        c = firm() if rng.random() < 0.5 else None
        q = (f"{c} " if c else "") + rng.choice([f"{t1}이랑 {t2} 공시 반응 비교", f"{t1}, {t2} 공시 뒤 주가 각각",
                                                  f"{t1} 공시하고 {t2} 공시 중 주가 반응 어느 쪽이 컸어?", f"{t1} 반응 그리고 {t2} 반응"])
        sub = {"kinds": react + ["확인불가"]}
        add("여러 요구·종류", q, asks=[{**sub, "type": l1 + ["없어요"], **({"corp": c} if c else {})},
                                     {**sub, "type": l2 + ["없어요"], **({"corp": c} if c else {})}])
    for _ in range(60):                                    # 연도 둘
        code = rng.choice(common)
        t, labs = pick(code)
        y1, y2 = sorted(rng.sample([2022, 2023, 2024, 2025, 2026], 2))
        c = firm(code) if rng.random() < 0.4 else None
        q = (f"{c} " if c else "") + rng.choice([f"{y1}년이랑 {y2}년 {t} 반응 비교", f"{y1}년, {y2}년 {t} 공시 뒤 주가",
                                                  f"{t} 공시 {y1}년하고 {y2}년 반응 차이"])
        add("여러 요구·연도", q, asks=[{"kinds": react + ["확인불가"], "type": labs + ["없어요"], "say": [f"{y}년"]} for y in (y1, y2)])
    fin_tail = ["{d} 기준 재무비율도 알려줘", "{d} 부채비율도", "{d} 기준 현금은 얼마야?", "재무 상태도 알려줘"]
    for _ in range(90):                                    # 반응 + 재무
        code = rng.choice(common)
        t, labs = pick(code)
        c = firm(code)
        tail = rng.choice(fin_tail).format(d=rng.choice(DATES))
        glue = rng.choice([", 그리고 ", " 그리고 ", "? ", " 알려주고 ", "하고 "])
        q = f"{c} {t} 반응" + glue + tail
        fin = {"kinds": ["되묻기"] if "재무 상태" in tail else ["사실조회", "확인불가"], "corp": c, "say": [] if "재무 상태" in tail else ["재무" if "재무비율" in tail else ""]}
        add("여러 요구·반응+재무", q, asks=[{"kinds": react, "corp": c, "type": labs}, fin])
    for _ in range(70):                                    # 반응 + 용어
        code = rng.choice(["R14", "R15", "R18", "R20", "R21", "R22", "R10", "R08"])
        t, labs = pick(code)
        q = rng.choice([f"{t}가 뭐야? 그리고 공시 뒤 주가는?", f"{t} 뜻이랑 공시 뒤 주가 반응 알려줘",
                        f"{t}이 뭔지 설명해주고 주가 반응도 알려줘", f"{t} 공시 반응 알려주고 {t}가 뭔지도"])
        add("여러 요구·용어+반응", q.replace(f"{t}가 뭐", josa(t, "이가") + " 뭐").replace(f"{t}이 뭔", josa(t, "이가") + " 뭔"),
            asks=[{"kinds": ["용어설명", "이벤트반응"]}, {"kinds": ["이벤트반응", "기업공시반응"], "type": labs}])
    for _ in range(70):                                    # 목록 + 반응, 건수 + 순위
        code = rng.choice(common)
        t, labs = pick(code)
        c = firm(code)
        pword, plabel = rng.choice(PERIODS[:4] + PERIODS[6:8])
        form = rng.randrange(3)
        if form == 0:
            q, asks = f"{c} {pword} 공시 보여주고 {t} 반응도 알려줘", [{"kinds": ["사실조회", "확인불가"], "corp": c},
                                                                {"kinds": react + ["확인불가"], "corp": c, "type": labs + ["없어요"]}]
        elif form == 1:
            q, asks = f"{c} {pword} 공시 몇 건이고 가장 많이 오른 건 뭐야?", [{"kinds": ["사실조회", "확인불가"], "corp": c},
                                                                       {"kinds": ["기업공시반응", "확인불가"], "corp": c, "say": ["앞선"]}]
        else:
            q, asks = f"{c} 최근 공시 알려줘. 그리고 {t} 공시 뒤 주가도", [{"kinds": ["사실조회", "기업공시반응"], "corp": c},
                                                                    {"kinds": react + ["확인불가"], "corp": c, "type": labs + ["없어요"]}]
        add("여러 요구·목록+반응", q, asks=asks)
    for _ in range(60):                                    # 반응 + 투자 판단(뒤는 거절)
        code = rng.choice(common)
        t, labs = pick(code)
        c = firm(code)
        q = f"{c} {t} 반응 알려줘" + rng.choice([". 그리고 지금 사도 돼?", ", 그리고 앞으로 오를까?", "? 매수 타이밍도 알려줘", " 그리고 목표주가는?"])
        add("여러 요구·반응+예측", q, asks=[{"kinds": react, "corp": c, "type": labs}, {"kinds": ["거절"]}])
    for _ in range(70):                                    # 기업 바꿔 다시 묻기 · '~도'
        code = rng.choice(common)
        t, labs = pick(code)
        a, b = rng.sample(sorted(have.get(code) or names), 2)
        a, b = names[a], names[b]
        q = rng.choice([f"{a} {t} 반응은? {b}는?", f"{a} {t} 공시 뒤 주가 알려줘. {b}도", f"{a} {t} 반응 알려주고 {b}도 알려줘",
                        f"{a} {t} 반응은? 그리고 {b} 경우는?"])
        add("여러 요구·기업 이어묻기", q, asks=[{"kinds": react, "corp": a, "type": labs}, {"kinds": react, "corp": b, "type": labs}])
    for _ in range(50):                                    # 서로 다른 기업 × 서로 다른 종류
        c1, c2 = rng.sample(common, 2)
        (t1, l1), (t2, l2) = pick(c1), pick(c2)
        a, b = firm(c1), firm(c2)
        if a == b:
            continue
        q = rng.choice([f"{a} {t1} 반응이랑 {b} {t2} 반응", f"{a} {t1} 반응 알려주고 {b} {t2} 반응도",
                        f"{a} {t1} 공시 뒤 주가는? {b} {t2} 공시 뒤 주가는?"])
        add("여러 요구·기업×종류", q, asks=[{"kinds": react, "corp": a, "type": l1}, {"kinds": react, "corp": b, "type": l2}])
    for _ in range(40):                                    # 세 가지 요구
        code = rng.choice(common)
        t, labs = pick(code)
        c = firm(code)
        q = f"{c} {t} 반응 알려주고, 최근 공시도 보여주고, 2026-10-30 기준 부채비율도 알려줘"
        add("여러 요구·셋", q, asks=[{"kinds": react, "corp": c, "type": labs}, {"kinds": ["사실조회", "기업공시반응"], "corp": c},
                                    {"kinds": ["사실조회", "확인불가"], "corp": c}])
    # ── 2차 단일 질문: 말투를 더 넓힌다 ──
    casual = ["{c} {t} 공시 떴을 때 주가 어케 됐음?", "{c}는 {t} 하고 나서 주가 올랐어?", "{c} {t} 소식 나오면 주가 보통 어때",
              "{t} 공시 낸 {c} 주가 반응 좀", "{c} 과거 {t} 공시 사례 보여줘", "{c} {t} 공시 직후 코스피랑 비교하면?",
              "{c}에서 {t} 공시 나왔을 때 시장이 어떻게 반응했나요?", "{c} {t} 공시 이후 일주일 주가"]
    for _ in range(170):
        code = rng.choice(list(TYPES))
        t, labs = pick(code)
        c = firm(code)
        add("말투 넓힘·기업×종류", rng.choice(casual).format(c=c, t=t), kinds=react, corp=c, type=labs + [t])   # 사례 목록은 질문 말 그대로 제목을 찾는다
    plain = ["{t} 공시 뜨면 주가 보통 어떻게 돼요?", "{t} 공시는 호재인가요?", "{t} 공시 이후 주가 평균",
             "{t} 공시 나온 회사들 주가 어땠어", "{t} 공시 몇 번 나왔어?", "{t} 공시 가장 최근 거 보여줘"]
    for _ in range(110):
        code = rng.choice(list(TYPES))
        t, labs = pick(code)
        tmpl = rng.choice(plain)
        kinds = (["사실조회", "기업공시반응"] if ("몇 번" in tmpl or "최근 거" in tmpl) else ["이벤트반응", "기업공시반응", "거절"])
        add("말투 넓힘·종류", tmpl.format(t=t), kinds=kinds, **({} if "호재" in tmpl else {"type": labs}))
    for _ in range(60):
        c = firm()
        d = rng.choice(["2026년 6월 30일", "작년 말", "2025년 9월 기준", "2024년 3분기 말", "지난달 기준", "2026-09-30"])
        add("말투 넓힘·재무 날짜", f"{c} {d} " + rng.choice(["재무비율", "부채비율 어때", "영업이익률", "유동비율"]),
            kinds=["사실조회", "확인불가", "되묻기"], corp=c)
    hand = Path(__file__).parent / "questions.tsv"   # 손으로 쓴 질문과 겹치는 것은 뺀다
    seen = {line.split("\t", 1)[-1] for line in hand.read_text(encoding="utf-8").splitlines() if line.strip()}
    out = []
    for cat, q, exp in rows:
        if q not in seen:
            seen.add(q)
            out.append(f"{cat}\t{q}\t{json.dumps(exp, ensure_ascii=False)}")
    OUT.write_text("\n".join(out) + "\n", encoding="utf-8")
    print(f"{OUT.name}: {len(out)}문항")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
