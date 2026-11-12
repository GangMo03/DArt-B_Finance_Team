"""
답변 조립 - 질문을 받아 근거 붙인 답을 만든다.

이 모듈이 답하는 질문
  - 어떤 질문에 답하고, 어떤 질문을 거절하는가?
  - 답에 근거를 어떻게 붙이는가?

네 갈래로 나눈다
  1. 거절(투자권유)   "살까요" "오를까요" -> 답하지 않고 과거 분포로 바꿔 말한다 (철칙 4)
  2. 이벤트 반응      "공급계약 나오면 주가가?" -> tools.event_stats (계산 안 함, 철칙 2)
  3. 사실 조회        "부채비율이 얼마?" -> retrieve로 근거 공시를 찾아 보여 준다
  4. 확인 불가        근거 점수가 낮으면 "공시에서 확인되지 않음" (철칙 3)

실행
  python src/agent/answer.py "현대차 공급계약 공시가 나오면 주가가 보통 어떻게 움직였어?"
  python src/agent/answer.py --demo            # 데이터 없이 합성 샘플로 시연

주의
  - **LLM이 숫자를 만들지 않는다.** 이 모듈은 도구가 돌려준 값을 문장에 끼워 넣을 뿐이다.
    지금은 LLM 없이 규칙으로 조립한다. 나중에 LLM을 붙여도 숫자의 출처는 바뀌지 않는다.
  - 근거 없는 답은 내지 않는다. 근거가 없으면 없다고 말한다.
"""
from __future__ import annotations

import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from retrieve import Index, cite  # noqa: E402
import tools as T  # noqa: E402

# 투자 판단을 묻는 말 - 답하지 않는다 (철칙 4)
ADVICE = re.compile(
    r"(살까|사도|사야|팔까|팔아|매수|매도|投資|투자\s*할|지금\s*들어|오를까|오를\s*것|"
    r"떨어질까|전망|추천|목표\s*주가|얼마까지|수익\s*날)")
# 과거 반응을 묻는 말 - event_stats로 간다
REACTION = re.compile(r"(주가|반응|움직|영향|수익률|올랐|내렸|상승|하락)")
# 유형 질문인지 가르는 말
HISTORY = re.compile(r"(보통|과거|평균|대체로|어떻게\s*됐|어땠)")

KINDS = ("거절", "이벤트반응", "사실조회", "확인불가")


@dataclass
class Answer:
    kind: str
    text: str
    evidence: list[dict] = field(default_factory=list)
    stats: dict | None = None

    def __str__(self) -> str:
        s = self.text
        if self.evidence:
            s += "\n\n근거"
            for e in self.evidence:
                s += f"\n  - {cite(e)}"
        return s


def _find_category(q: str, cats: list[str]) -> str | None:
    """질문에 들어 있는 공시 유형을 찾는다. 긴 이름부터 본다(부분 일치 방지)."""
    for c in sorted(cats, key=len, reverse=True):
        if c and c in q:
            return c
    return None


def answer(question: str, *, index: Index | None = None, car_path=None,
           k: int = 3) -> Answer:
    """질문 하나에 대한 답. 근거를 못 붙이면 확인 불가로 돌려준다."""
    q = question.strip()

    # 1) 투자 판단은 답하지 않는다 -------------------------------------------
    if ADVICE.search(q):
        body = ("투자 판단은 답변하지 않습니다. 이 에이전트는 과거 공시에 주가가 "
                "어떻게 반응했는지만 알려 드립니다.")
        cats = []
        try:
            cats = T.available_categories(car_path)
        except Exception:
            pass
        cat = _find_category(q, cats)
        if cat:
            try:
                s = T.event_stats(cat, path=car_path)
                return Answer("거절", body + "\n\n대신 과거 분포를 보여 드리면,\n"
                              + T.format_stats(s), stats=s)
            except Exception:
                pass
        return Answer("거절", body + "\n예: \"공급계약 공시가 나오면 과거에 주가가 "
                                     "어떻게 움직였어?\"처럼 물어보세요.")

    # 2) 유형별 과거 반응 ----------------------------------------------------
    if REACTION.search(q) or HISTORY.search(q):
        try:
            cats = T.available_categories(car_path)
            cat = _find_category(q, cats)
            if cat:
                s = T.event_stats(cat, path=car_path)
                if s["n"] > 0:
                    return Answer("이벤트반응", T.format_stats(s), stats=s)
        except FileNotFoundError:
            pass   # 분석 결과가 아직 없으면 사실 조회로 넘어간다
        except Exception:
            pass

    # 3) 사실 조회 - 근거 공시를 찾는다 --------------------------------------
    if index is None:
        return Answer("확인불가", "검색 색인이 없습니다. parsed/chunks.jsonl을 먼저 준비하세요.")
    hits = index.search(q, k=k)
    if not hits:
        return Answer("확인불가", "공시에서 확인되지 않습니다.")

    top = hits[0]
    snippet = re.sub(r"\s+", " ", top["text"]).strip()
    if len(snippet) > 300:
        snippet = snippet[:300] + "..."
    body = f"공시에서 찾은 내용입니다.\n\n{snippet}"
    return Answer("사실조회", body, evidence=hits)


# ---------------------------------------------------------------------------
# 시연 - 데이터가 없어도 돌려 볼 수 있게
# ---------------------------------------------------------------------------
# 짧게 부르는 이름 → 공시에 쓰이는 정식 이름. 늘려도 된다.
CORP_ALIAS = {"현대차": "현대자동차", "기아차": "기아", "엘지": "LG", "에스케이": "SK",
              "포스코": "POSCO홀딩스", "한국전력공사": "한국전력"}


def scoped_index(question: str, chunks_path=None, meta=None, *,
                 verbose: bool = True, limit: int | None = None):
    """질문에서 기업·공시유형을 알아내 **그 범위만 색인**한다.

    왜 범위를 좁히나: `chunks.jsonl`은 54.7만 청크다. 전부 색인하면 질문 하나에
    수십 초가 걸려 시연을 할 수 없다. 질문은 보통 특정 기업·유형에 대한 것이므로
    `docs_index.csv`로 공시를 먼저 고르고 그 청크만 색인한다.
    오프셋 색인이 있으면 필요한 줄만 읽는다 (`retrieve.py --build-offsets`).

    기업을 못 알아내면 범위를 좁히지 않는다 — 느리지만 답은 한다.
    """
    from retrieve import docs_for, read_docs_index
    if chunks_path is None:
        from paths import data_file
        chunks_path = data_file("parsed", "chunks.jsonl")
    chunks_path = Path(chunks_path)
    if meta is None:
        meta = read_docs_index(chunks_path.parent / "docs_index.csv")

    names = {m["corp_name"] for m in meta.values() if m["corp_name"]}
    corp = next((n for n in sorted(names, key=len, reverse=True) if n and n in question), None)
    if corp is None:
        for short, full in CORP_ALIAS.items():
            if short in question and full in names:
                corp = full
                break
    cats = {m["category"] for m in meta.values() if m["category"]}
    cat = next((c for c in sorted(cats, key=len, reverse=True) if c in question), None)

    want = docs_for(meta, corp=corp, category=cat) if (corp or cat) else None
    idx = Index.load(chunks_path, meta=meta, only_rcept=want, limit=limit)
    if verbose:
        scope = " + ".join(x for x in (corp, cat) if x) or "전체"
        print(f"[색인] {scope} → 공시 {len(want) if want is not None else len(meta):,}건, "
              f"청크 {len(idx.chunks):,}개")
    return idx


def demo_index() -> Index:
    from sample import SAMPLE_CHUNKS
    return Index.from_chunks(SAMPLE_CHUNKS)


def demo_car_path() -> Path:
    import csv
    import tempfile
    from sample import SAMPLE_CAR
    p = Path(tempfile.mkdtemp()) / "car_table.csv"
    with open(p, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(SAMPLE_CAR[0]))
        w.writeheader()
        w.writerows(SAMPLE_CAR)
    return p


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="공시 에이전트")
    ap.add_argument("question", nargs="*", help="질문")
    ap.add_argument("--demo", action="store_true", help="합성 샘플로 시연 (데이터 없이)")
    ap.add_argument("--chunks", help="parsed/chunks.jsonl 경로 (기본: 드라이브)")
    ap.add_argument("--car", help="car_table.csv 경로 (기본: 드라이브)")
    ap.add_argument("--limit", type=int, help="색인할 청크 수 제한 (시험용)")
    a = ap.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    if a.demo:
        idx, car = demo_index(), demo_car_path()
        print(f"[시연] 합성 샘플 {len(idx.chunks)}개 청크로 실행합니다. 실제 공시가 아닙니다.\n")
    else:
        idx, car = None, a.car            # 질문마다 범위를 좁혀 색인한다(아래)

    questions = [" ".join(a.question)] if a.question else [
        "삼성전자 부채비율은 얼마야?",
        "공급계약 공시가 나오면 주가가 보통 어떻게 움직였어?",
        "LG에너지솔루션 지금 사도 될까?",
        "SK하이닉스 시설투자 공시 금액이 얼마야?",
        "삼성전자 CEO 이름이 뭐야?",
    ]
    meta = None
    for q in questions:
        print("=" * 64)
        print(f"Q. {q}")
        use = idx
        if use is None:                    # 실데이터: 질문 범위만 색인한다
            try:
                if meta is None:
                    from retrieve import read_docs_index
                    cp = Path(a.chunks) if a.chunks else None
                    if cp is None:
                        from paths import data_file
                        cp = Path(data_file("parsed", "chunks.jsonl"))
                    meta = read_docs_index(cp.parent / "docs_index.csv")
                    a.chunks = str(cp)
                use = scoped_index(q, a.chunks, meta, limit=a.limit)
            except FileNotFoundError as e:
                print(f"{e}\n\n데이터 없이 돌려 보려면:  python src/agent/answer.py --demo")
                return 1
        r = answer(q, index=use, car_path=car)
        print(f"[{r.kind}]")
        print(r)
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
