"""쉬운 말로 바꾸는 규칙 — **판정 기준과 문장 틀만** 둔다. 계산은 하지 않는다.

이 모듈이 답하는 질문
  - 금융을 모르는 사람에게 "이 반응이 큰가 작은가"를 **무슨 기준으로** 말하는가?
  - 그 기준은 어디에 적혀 있고, 결과를 보고 바꾸지 않았다고 어떻게 보이는가?

**판정 기준은 아래 상수에 고정돼 있다(2026-11-19 사전 고정).** 결과를 보고 고치지
않는다. 고치려면 기준을 먼저 바꾸고, 바꿨다는 사실을 README와 발표에 적는다.

  SIZE_BINS  비교 집단 안 순위 — 하위 25% "작은 편" / 25~75% "평범한 편" / 상위 25% "큰 편"
  Z_BINS     평소 변동폭 대비 — |z|<1 "평소 변동 범위 안" / 1~2 "평소보다 큰 편" / 2 이상 "이례적으로 큰"
  표본 부족   비교 집단이 MIN_N(30) 미만이면 **판정 문장을 쓰지 않는다.**
             "참고용 — 비슷한 공시가 적습니다"로 대신한다.

여기서 만드는 문장은 전부 `report.check_banned`를 통과해야 한다(철칙 4).
"""
from __future__ import annotations

SIZE_BINS = (0.25, 0.75)          # 비교 집단 안 순위 경계 (하위 25% / 상위 25%)
Z_BINS = (1.0, 2.0)               # 평소 변동폭(σ) 대비 경계
SIZE_LABELS = ("작은 편", "평범한 편", "큰 편")
Z_LABELS = ("평소 변동 범위 안", "평소보다 큰 편", "이례적으로 큰")
SMALL_SAMPLE = "참고용 — 비슷한 공시가 적습니다"

# 원래 용어 -> 화면에 쓰는 쉬운 말. 원래 용어는 툴팁과 "자세히 보기"에 남긴다.
TERMS = {
    "CAR": ("시장 대비 초과 수익률",
            "CAR(누적 비정상수익률) — 같은 기간 시장(KOSPI) 수익률을 뺀 값입니다. "
            "시장이 2% 오른 날 주가가 3% 올랐다면 초과분은 1%입니다 (ADR-015 시장조정모형)"),
    "sigma": ("평소 변동폭 대비",
              "사건 직전 [-60,-11]거래일 잔차 표준편차(σ)로 나눈 값입니다. "
              "이 회사가 평소 하루에 움직이던 폭의 몇 배인지를 뜻합니다 (ADR-017)"),
    "하위유형": ("같은 종류의 공시",
                 "같은 유형 안의 세부 구분입니다 (예: 자기주식 → 취득 결정/처분 결정)"),
    "사건 가족": ("비슷한 성격의 공시 묶음",
                  "유형을 7개 묶음으로 모은 것입니다 (자본조달·주주환원·영업·투자 등)"),
    "단독 사건": ("같은 날 다른 공시가 없는 경우",
                  "같은 기업이 같은 날 낸 공시는 한 사건으로 묶습니다. "
                  "묶인 사건은 어느 공시의 반응인지 가를 수 없습니다 (ADR-016)"),
    "부채비율": ("빚 부담 정도",
                 "부채총계 ÷ 자본총계. 학습 기간(2023-01~2025-12) 분포를 3등분해 "
                 "낮은 편/중간/높은 편으로 나눕니다 (ADR-018)"),
    "95% 구간": ("평균이 흔들리는 범위",
                 "비슷한 공시들의 평균이 어디까지 달라질 수 있는지의 범위입니다. "
                 "개별 공시가 흩어지는 범위가 아닙니다"),
    "10~90% 범위": ("비슷한 공시 10건 중 8건이 들어오는 범위",
                    "개별 사건 경로의 10분위~90분위입니다"),
}

# 유형 코드 -> 사람이 읽는 이름
CATEGORY_PLAIN = {
    "공급계약": "제품·서비스 공급계약 체결", "자기주식": "자기주식 관련 결정",
    "증자감자": "유상증자 등 자본 조달 결정", "실적": "분기·연간 실적 발표",
    "배당": "배당 결정", "합병분할": "합병·분할 결정", "타법인주식": "다른 회사 주식 취득·처분",
    "시설투자": "시설 투자 결정", "사채발행": "회사채 발행 결정", "소송": "소송 제기·판결",
    "대량보유": "지분 5% 이상 보유 변동", "최대주주변동": "최대주주 변경",
}
DEBT_Q_PLAIN = {"하(낮은위험)": "빚 부담이 낮은 편", "중": "빚 부담이 중간",
                "상(높은위험)": "빚 부담이 높은 편"}
LEVEL_PLAIN = {"하위유형×재무위험": "같은 종류 + 빚 부담이 비슷한 공시",
               "하위유형": "같은 종류의 공시", "사건 가족": "비슷한 성격의 공시"}


def particle(word: str, with_jong: str, without_jong: str) -> str:
    """받침에 맞는 조사. "한화시스템이(가)" 같은 어색한 표기를 쓰지 않으려고 쓴다."""
    w = str(word or "").rstrip()
    if not w:
        return without_jong
    ch = w[-1]
    if "가" <= ch <= "힣":
        return with_jong if (ord(ch) - 0xAC00) % 28 else without_jong
    if ch.isdigit():                     # 숫자는 읽는 소리로 — 0·1·3·6·7·8은 받침이 있다
        return with_jong if ch in "01367 8" else without_jong
    return without_jong


Z_SENTENCE = {Z_LABELS[0]: "평소 변동 범위 안입니다",
              Z_LABELS[1]: "평소보다 큰 편입니다",
              Z_LABELS[2]: "이례적으로 큰 움직임입니다"}


def plain_category(category: str | None) -> str:
    return CATEGORY_PLAIN.get(str(category), str(category or "공시"))


def plain_level(level: str | None) -> str:
    return LEVEL_PLAIN.get(str(level), str(level or "비슷한 공시"))


def plain_debt_q(q: str | None) -> str | None:
    return DEBT_Q_PLAIN.get(str(q)) if q else None


def size_label(pct_rank: float | None) -> str | None:
    """비교 집단 안 순위(0~1)를 말로. 기준은 SIZE_BINS — 결과를 보고 바꾸지 않는다."""
    if pct_rank is None:
        return None
    lo, hi = SIZE_BINS
    if pct_rank < lo:
        return SIZE_LABELS[0]
    if pct_rank > hi:
        return SIZE_LABELS[2]
    return SIZE_LABELS[1]


def z_label(z: float | None) -> str | None:
    """평소 변동폭 대비 몇 배인지를 말로. 기준은 Z_BINS."""
    if z is None:
        return None
    a = abs(z)
    if a < Z_BINS[0]:
        return Z_LABELS[0]
    if a < Z_BINS[1]:
        return Z_LABELS[1]
    return Z_LABELS[2]


def money(v) -> str:
    """금액을 조·억·만원으로. 1,420억 6,200만원처럼 읽히게."""
    if v is None:
        return "—"
    n = int(round(float(v)))
    if abs(n) < 10_000:
        return f"{n:,}원"
    parts, rest, total = [], abs(n), abs(n)
    for unit, name in ((10**12, "조"), (10**8, "억"), (10**4, "만")):
        q, rest = divmod(rest, unit)
        if q:
            # 두 번째 자리는 전체의 1%가 안 되면 버린다 — "500억 9만원"처럼 읽히지 않게.
            # 정확한 값은 표의 '공시 원문 표기' 칸에 그대로 있다.
            if parts and q * unit < total * 0.01:
                break
            parts.append(f"{q:,}{name}")
        if len(parts) == 2:
            break
    return ("-" if n < 0 else "") + " ".join(parts) + "원"


def amount_text(items: list[dict]) -> str | None:
    """② 원문 수치에서 **핵심 한 개**를 골라 문장에 넣을 말로 만든다."""
    if not items:
        return None
    first = items[0]
    val, unit, name = first.get("값"), str(first.get("단위", "")), str(first.get("항목", ""))
    if unit == "원":
        text = f"{name} {money(val)}"
    elif unit == "%":
        text = f"{name} {val}%"
    elif unit:
        text = f"{name} {val:,.0f}{unit}" if isinstance(val, (int, float)) else f"{name} {val}{unit}"
    else:
        text = f"{name} {val}"
    ratio = next((i for i in items if "매출액대비" in str(i.get("항목", ""))), None)
    if ratio is not None and ratio is not first:
        text += f"(최근 매출액의 {ratio['값']}%)"
    return text


def pct(v, digits: int = 2) -> str:
    return "—" if v is None else f"{v * 100:+.{digits}f}%"


def rank_text(n_calc: int, n_above: int) -> str:
    """순위 한 줄. **세기만 한다** — 비교 집단의 CAR 값에서 센 결과를 받는다."""
    return f"비슷한 공시 {n_calc:,}건 중 이번보다 많이 오른 공시는 {n_above:,}건입니다."


def summary_lines(*, corp: str, event_date: str, category: str | None,
                  items: list[dict], car_0_1: float | None, z: float | None,
                  n_calc: int | None, pct_rank: float | None, small_sample: bool,
                  car_0_20: float | None = None, car20_in_range: bool | None = None,
                  ) -> list[str]:
    """맨 위 "쉬운 요약" 4문장. **틀만 있고 숫자는 받아 쓴다**(계산하지 않는다).

    4문장: 무슨 공시(원문 수치 1개) / 다음 날까지 시장 대비 / 비교 집단·평소 변동폭 판정
    / 20일 값(다른 요인 포함 가능 문구와 함께만).
    """
    what = plain_category(category)
    amt = amount_text(items)
    ga = particle(corp, "이", "가")
    eul = particle(what, "을", "를")
    s1 = f"{corp}{ga} {event_date}에 {what}{eul} 공시했습니다."
    if amt:
        s1 = f"{corp}{ga} {event_date}에 {what}{eul} 공시했습니다 — {amt}."
    s2 = (f"공시 당일과 다음 거래일까지 주가는 시장 흐름을 뺀 기준으로 "
          f"{pct(car_0_1)} 움직였습니다." if car_0_1 is not None else
          "공시 당일과 다음 거래일까지의 주가 반응은 계산되지 않았습니다.")

    zl = z_label(z)
    if small_sample or not n_calc:
        s3 = (f"비슷한 공시가 {n_calc or 0}건뿐이라 '보통 이렇다'를 말할 수 없습니다 "
              f"({SMALL_SAMPLE}).")
        if zl:
            s3 = s3[:-1] + (f". 다만 이 회사가 평소 하루에 움직이던 폭과 견주면 "
                            f"{Z_SENTENCE[zl]}.")
    else:
        sl = size_label(pct_rank)
        s3 = f"과거 비슷한 공시 {n_calc:,}건과 견주면 {sl}"
        if pct_rank is not None:
            # 위에서 몇 %인지, 아래에서 몇 %인지를 **말이 되는 쪽으로** 적는다.
            # "작은 편(상위 85%)"은 읽는 사람을 헷갈리게 한다.
            if sl == SIZE_LABELS[2]:
                s3 += f"(위에서 {100 - pct_rank * 100:.0f}% 안)"
            elif sl == SIZE_LABELS[0]:
                s3 += f"(아래에서 {pct_rank * 100:.0f}% 안)"
        s3 += (f"이고, 이 회사가 평소 하루에 움직이던 폭과 견주면 {Z_SENTENCE[zl]}."
               if zl else "입니다.")

    if car_0_20 is None:
        s4 = ("20거래일 뒤까지의 값은 아직 관측 기간이 모자라 계산되지 않았습니다.")
    else:
        s4 = (f"20거래일 뒤까지는 {pct(car_0_20)}인데, 이 구간에는 다른 공시·업황 같은 "
              f"요인이 섞일 수 있어 이 공시만의 효과로 읽지 않습니다.")
        if car20_in_range is False:
            s4 += " 특히 비슷한 공시 10건 중 8건이 들어오는 범위를 벗어났습니다."
    return [s1, s2, s3, s4]
