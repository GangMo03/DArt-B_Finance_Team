"""2단계 — 공시 본문 값으로 방향(셀)을 정한다. 규칙은 결과(CAR)를 보기 전에 고정했다(2026-11-21).

입력: 본문필요_목록.csv(rcept_no, firm, date, form, base), 원문캐시/<rcept_no>.txt
출력: 방향판정.csv (rcept_no, base, cell, 근거) — 겹침분리 회귀의 '셀' 열로 들어간다.

읽지 못하면 셀을 '판정 불가' 쪽(NA·MIXED·PENDING 등 유형표에 정한 곳)으로 보낸다. 다른 셀로 추측하지 않는다.
"""
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

TRAIN = ("2022-01-01", "2025-12-31")   # 공급계약 대/소 기준값 계산 기간(누수 방지)


def toks(t: str) -> list[str]:
    return [x.strip() for x in re.split(r"\||\n", t) if x.strip()]


def num(s: str | None):
    if s is None:
        return None
    s = s.replace(",", "").replace(" ", "").replace("%", "")
    neg = s.startswith("(") and s.endswith(")")
    s = s.strip("()")
    try:
        v = float(s)
    except ValueError:
        return None
    return -v if neg else v


def after(T, pred, k=1, start=0):
    for i in range(start, len(T)):
        if pred(T[i]):
            return T[i + 1:i + 1 + k] if i + k < len(T) else None
    return None


def norm(s: str) -> str:
    return re.sub(r"주식회사|\(주\)|㈜|\s|[·ㆍ.,]", "", s or "").lower()


def aliases(firm: str, text: str) -> set[str]:
    out = {norm(firm)}
    first = text.split("\n", 1)[0]
    if "/" in first:
        out.add(norm(first.split("/")[0]))
    m = re.search(r"회\s*사\s*명\s*:\s*\|?\s*\n?([^\n|]+)", text)
    if m:
        out.add(norm(m.group(1)))
    return {a for a in out if len(a) >= 2}


# ---------------------------------------------------------------------------
def earn(t, T):
    cols = []
    for x in T:
        if x in ("매출액",):
            break
        if x in ("당기실적", "전기실적", "전기대비증감율(%)", "전년동기실적", "전년동기대비증감율(%)") and x not in cols:
            cols.append(x)
    if "당기실적" not in cols or "전년동기실적" not in cols:
        return "EARN_NA", "표 머리 못 읽음"
    for i, x in enumerate(T):
        if x.startswith("영업이익"):
            j = i + 1 + (T[i + 1] == "당해실적")
            v = [num(y) for y in T[j:j + len(cols)]]
            cur, yoy = v[cols.index("당기실적")], v[cols.index("전년동기실적")]
            if cur is None:
                ms = monthly(T)
                return ms if ms else ("EARN_NA", "당기 영업이익 없음")
            if yoy is None and "전기실적" in cols and re.search(r"\(20\d\d년\)", " ".join(T[:80])):
                yoy = v[cols.index("전기실적")]            # 연간 실적: 전기 = 전년
            if cur < 0:
                return "EARN_DN", f"당기 {cur} (적자)"
            if yoy is None:
                return "EARN_NA", "전년동기 없음"
            return ("EARN_UP" if cur > yoy else "EARN_DN"), f"당기 {cur} vs 전년동기 {yoy}"
    return "EARN_NA", "영업이익 행 없음"


def monthly(T):
    """현대차·기아·HD현대중공업의 월간 판매·수주실적(영업(잠정)실적 서식): '계'·'합계' 행의 당기 vs 전년동기."""
    for i, x in enumerate(T):
        if x in ("계", "합계"):
            v = [num(y) for y in T[i + 1:i + 6]]
            if len(v) == 5 and v[0] is not None and v[3] is not None:
                return ("EARN_MSALES_UP" if v[0] > v[3] else "EARN_MSALES_DN"), f"월간 계 {v[0]} vs 전년동기 {v[3]}"
    return None


def pl30(t, T):
    for i, x in enumerate(T):
        if re.match(r"-?\s*영업이익", x):
            v = [num(y) for y in T[i + 1:i + 3]]
            if None in v:
                return "PL30_?NA", "값 없음"
            return ("PL30_UP" if v[0] > v[1] else "PL30_DN"), f"당해 {v[0]} vs 직전 {v[1]}"
    return "PL30_?NA", "영업이익 행 없음"


def guide(t, T):
    for lab in ("영업이익", "매출액"):
        for i, x in enumerate(T):
            if x == lab:
                v = num(T[i + 1]) if i + 1 < len(T) else None
                if v is not None:
                    yr = re.search(r"(20\d\d)", " ".join(T[:i]))
                    return "GUIDE_?", f"{lab}|{v}|{yr.group(1) if yr else ''}"
    return "GUIDE_NEW", "비교 가능한 전망치 없음"


def div(t, T):
    kind = after(T, lambda x: x.endswith("배당구분"))
    dps = None
    for i, x in enumerate(T):
        if "1주당 배당금" in x:
            w = T[i + 1:i + 5]
            if "보통주식" in w:
                dps = num(w[w.index("보통주식") + 1]) if w.index("보통주식") + 1 < len(w) else None
            break
    if not kind or dps is None:
        return "DIV_NA", "배당구분 또는 1주당 배당금 없음"
    return "DIV_?", f"{kind[0]}|{dps}"


def sell(t, T):
    p = after(T, lambda x: x.endswith("처분목적"))
    p = p[0] if p else ""
    block = after(T, lambda x: x.startswith("시간외대량매매"))
    blk = num(block[0]) if block else None
    if re.search(r"임직원|상여|보상|성과|우리사주|주식매수선택권|스톡옵션|ESOP|RSU|PSU|복지|경영진", p, re.I):
        return "SELL_COMP", p
    if re.search(r"교환사채|교환권", p) or (blk and blk > 0):
        return "SELL_FUND", p + " (시간외대량/교환사채)"
    if re.search(r"교환|전략|제휴|합병|인수|협력|지분", p):
        return "SELL_STRAT", p
    if re.search(r"자금|재원|확보|유동성|재무|매각|투자", p):
        return "SELL_FUND", p
    return "SELL_STRAT", p or "목적 없음"


def seo(t, T):
    m = after(T, lambda x: x.endswith("증자방식"))
    s = m[0] if m else ""
    if "주주배정" in s:
        return "SEO_RIGHTS", s
    if "제3자" in s:
        return "SEO_PRIV", s
    if "일반공모" in s:
        return "SEO_PUBLIC", s
    return "SEO_?NA", s or "증자방식 없음"


def capred(t, T):
    m = " ".join(after(T, lambda x: x.endswith("감자방법"), 3) or [])
    if re.search(r"소각|유상", m):
        return "CAPRED_RETURN", m
    if re.search(r"무상|결손|병합", m):
        return "CAPRED_LOSS", m
    return "CAPRED_?NA", m or "감자방법 없음"


def eb(t, T, firm):
    i = next((k for k, x in enumerate(T) if "교환대상" in x), None)
    if i is None:
        return "EB_OTHER", "교환대상 없음"
    w = norm(" ".join(T[i:i + 8]))
    if "자기주식" in w or any(a in w for a in aliases(firm, t)):
        return "EB_TREASURY", " ".join(T[i:i + 6])
    return "EB_OTHER", " ".join(T[i:i + 6])


def con(t, T):
    m = after(T, lambda x: x.replace(" ", "").startswith("매출액대비"))
    v = num(m[0]) if m else None
    return ("CON_?", f"{v}") if v is not None else ("CON_?NA", "매출액대비 없음")


def rel(t, T, base):
    m = after(T, lambda x: re.sub(r"[-\s]", "", x) in ("회사와의관계", "회사와관계"))
    s = m[0] if m else ""
    intra = bool(re.search(r"자회사|종속|계열|손자|최대주주|관계회사|지배", s))
    return f"{base}_{'INTRA' if intra else 'EXT'}", s or "관계 항목 없음(외부로 처리)"


def merger(t, T):
    m = after(T, lambda x: x.replace(" ", "").endswith("합병형태"))
    s = m[0] if m else ""
    return ("MERGER_SMALL" if re.search(r"소규모|간이", s) else "MERGER_OTHER"), s or "합병형태 없음"


def spin(t, T):
    i = next((k for k, x in enumerate(T) if "분할방법" in x), None)
    w = " ".join(T[i:i + 3]) if i is not None else t[:3000]
    if "물적" in w:
        return "SPIN_PHYS", "물적분할"
    if "인적" in w:
        return "SPIN_PERS", "인적분할"
    return "SPIN_PERS", "방법 미상(±로 처리)"


def lit_filed(t, T, firm):
    m = after(T, lambda x: re.sub(r"\s", "", x).startswith(("2.원고", "원고")))
    s = m[0] if m else ""
    if not s:
        return "LIT_PLT", "원고 항목 없음(±로 처리)"
    return ("LIT_PLT" if any(a in norm(s) for a in aliases(firm, t)) else "LIT_DEF"), f"원고={s}"


def lit_ruling(t, T, firm):
    m = after(T, lambda x: re.sub(r"\s", "", x).startswith(("2.원고", "원고")))
    plaintiff = m[0] if m else ""
    i = next((k for k, x in enumerate(T) if re.sub(r"\s", "", x).endswith(("판결ㆍ결정내용", "판결·결정내용", "판결결정내용"))), None)
    s = ""
    if i is not None:                                  # '[주문]' 다음 줄들까지 — 다음 번호 항목 전까지(최대 12토큰)
        w = []
        for x in T[i + 1:i + 13]:
            if re.match(r"^\d\.\s*(관할|판결ㆍ결정금액|판결·결정금액)", x):
                break
            w.append(x)
        s = " ".join(w)
    me_pl = any(a in norm(plaintiff) for a in aliases(firm, t))
    if not s or re.search(r"일부|취하|화해|합의|조정|각하|환송", s):
        return "LIT_MIXED", f"원고={plaintiff} / {s[:40]}"
    if re.search(r"기각", s):
        pl_won = False
    elif re.search(r"인용|승소|지급하라|지급한다|이행하라", s):
        pl_won = True
    else:
        return "LIT_MIXED", f"원고={plaintiff} / {s[:40]}"
    win = pl_won if me_pl else not pl_won
    return ("LIT_WIN" if win else "LIT_LOSE"), f"원고={plaintiff}({'회사' if me_pl else '상대'}) / {s[:40]}"


def answer(t, T, base):
    head = t[:400]
    if re.search(r"재공시\s*사항|의\s*재공시|재공시입니다|\(재공시\)", head):   # '재공시하겠습니다'(앞으로 할 약속)는 제외
        return "CTL_FOLLOW", "재공시(새 정보 없음)"
    if "(미확정)" in head:
        return f"{base}_PENDING", "미확정"
    if "(부인)" in head:
        return f"{base}_DENY", "부인"
    if "(확정)" in head:
        return f"{base}_CONFIRM", "확정"
    return f"{base}_PENDING", "표기 없음(미확정으로 처리)"


def classify(r, t):
    T, b, f = toks(t), r["base"], r["firm"]
    if not t.strip():
        return "", "원문 없음"
    fn = {"EARN": lambda: earn(t, T), "PL30": lambda: pl30(t, T), "GUIDE": lambda: guide(t, T),
          "DIV": lambda: div(t, T), "SELL": lambda: sell(t, T), "SEO": lambda: seo(t, T),
          "CAPRED": lambda: capred(t, T), "EB": lambda: eb(t, T, f), "CON": lambda: con(t, T),
          "STAKE_BUY": lambda: rel(t, T, "STAKE_BUY"), "LOAN": lambda: rel(t, T, "LOAN"),
          "GUAR": lambda: rel(t, T, "GUAR"), "MERGER": lambda: merger(t, T), "SPIN": lambda: spin(t, T),
          "LIT_FILED": lambda: lit_filed(t, T, f), "LIT_RULING": lambda: lit_ruling(t, T, f),
          "RUMOR": lambda: answer(t, T, "RUMOR"), "INQUIRY": lambda: answer(t, T, "INQUIRY")}.get(b)
    return fn() if fn else ("", "규칙 없음")


def main(lst, cache, out):
    L = pd.read_csv(lst, dtype=str)
    rows = []
    for r in L.to_dict("records"):
        p = Path(cache) / f"{r['rcept_no']}.txt"
        t = p.read_text(encoding="utf-8") if p.exists() else ""
        c, why = classify(r, t) if t else ("", "원문 미수집")
        rows.append({**r, "cell": c, "근거": why})
    d = pd.DataFrame(rows)
    d["date"] = pd.to_datetime(d["date"])

    # 공급계약 대/소 — 학습기간 중앙값
    m = d["base"].eq("CON") & d["cell"].eq("CON_?")
    ratio = pd.to_numeric(d.loc[m, "근거"], errors="coerce")
    tr = ratio[d.loc[m, "date"].between(*TRAIN)]
    med = float(tr.median()) if len(tr) else float("nan")
    d.loc[m, "cell"] = np.where(ratio >= med, "CON_L", "CON_S")
    d.loc[m, "근거"] = "매출액대비 " + ratio.astype(str) + f" (학습기간 중앙값 {med:.2f})"
    d.loc[d["cell"].eq("CON_?NA"), "cell"] = ""            # 판정 불가 → 회귀에서 CON_? 로 남김

    # 배당 — 같은 기업·같은 배당구분 직전 공시(400일 이내) 대비
    m = d["cell"].eq("DIV_?")
    dv = d[m].copy()
    dv["kind"] = dv["근거"].str.split("|").str[0]
    dv["dps"] = pd.to_numeric(dv["근거"].str.split("|").str[1], errors="coerce")
    dv = dv.sort_values(["date", "rcept_no"], kind="stable")  # 같은 날 두 건이면 접수 순서로(입력 순서와 무관하게)
    out_c = {}
    for (_, _), g in dv.groupby(["firm", "kind"]):
        prev = None
        for i, x in g.iterrows():
            if prev is None or (x["date"] - prev["date"]).days > 400:
                out_c[i] = ("DIV_INIT", f"{x['kind']} {x['dps']} · 직전 없음")
            else:
                c = "DIV_UP" if x["dps"] > prev["dps"] else "DIV_DN" if x["dps"] < prev["dps"] else "DIV_SAME"
                out_c[i] = (c, f"{x['kind']} {x['dps']} vs 직전 {prev['dps']}")
            prev = x
    for i, (c, w) in out_c.items():
        d.loc[i, ["cell", "근거"]] = [c, w]

    # 실적 전망 — 같은 기업·같은 대상연도·같은 항목 직전 전망 대비
    m = d["cell"].eq("GUIDE_?")
    gd = d[m].copy()
    parts = gd["근거"].str.split("|", expand=True).reindex(columns=[0, 1, 2])
    gd["item"], gd["val"], gd["yr"] = parts[0], pd.to_numeric(parts[1], errors="coerce"), parts[2]
    gd = gd.sort_values(["date", "rcept_no"], kind="stable")  # 같은 날 두 건이면 접수 순서로(입력 순서와 무관하게)
    for _, g in gd.groupby(["firm", "item", "yr"]):
        prev = None
        for i, x in g.iterrows():
            if prev is None:
                d.loc[i, ["cell", "근거"]] = ["GUIDE_NEW", f"{x['item']} {x['val']} ({x['yr']}) 첫 전망"]
            else:
                c = "GUIDE_UP" if x["val"] > prev["val"] else "GUIDE_DN" if x["val"] < prev["val"] else "GUIDE_NEW"
                d.loc[i, ["cell", "근거"]] = [c, f"{x['item']} {x['val']} vs 직전 {prev['val']} ({x['yr']})"]
            prev = x

    # 판정 불가 표기 정리: '_?NA' → 유형표의 판정불가 셀
    na = {"PL30_?NA": "", "SEO_?NA": "", "CAPRED_?NA": ""}   # 해당 유형표에 NA 셀이 없으면 비워 둔다(회귀에서 '_?')
    d["cell"] = d["cell"].replace(na)
    d["date"] = d["date"].dt.strftime("%Y-%m-%d")
    d.to_csv(out, index=False, encoding="utf-8-sig")
    s = d.groupby(["base", "cell"]).size().rename("건수").reset_index()
    print(s.to_string(index=False))
    print("원문 미수집:", int(d["근거"].eq("원문 미수집").sum()), "/", len(d))


if __name__ == "__main__":
    main(*sys.argv[1:4])
