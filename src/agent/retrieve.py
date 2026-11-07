"""
공시 검색 - 질문으로 근거 공시를 찾는다.

이 모듈이 답하는 질문
  - 질문에 답할 근거가 될 공시 조각(chunk)은 무엇인가?
  - 찾은 근거가 쓸 만한가, 아니면 "공시에서 확인되지 않음"이라고 해야 하나?

쓰는 법
  from retrieve import Index
  idx = Index.load()                      # 드라이브의 parsed/chunks.jsonl
  for hit in idx.search("삼성전자 부채비율", k=5):
      print(hit["score"], hit["report_nm"], hit["rcept_no"])

설계
  - 1차는 **BM25만** 쓴다. 벡터 검색은 색인 구축 비용이 크고, 공시는 고유명사·숫자가
    많아 어휘 일치가 잘 먹는다. 벡터는 BM25의 실패 문항을 보고 나서 붙인다.
  - 외부 라이브러리를 쓰지 않는다(rank_bm25 등). 40줄이면 되고, 팀원 6명의 설치
    단계를 늘리지 않는다.
  - 한국어는 형태소 분석기 없이 **어절 + 글자 2-gram**으로 자른다. "부채비율"로 물어도
    "부채비율은"이 걸리게 하려는 것이다. 정확도는 떨어지지만 의존성이 없고 충분히 쓸 만하다.

주의
  - 반환 항목에는 항상 `rcept_no`·`report_nm`·`rcept_dt`가 들어간다. 근거 표기(철칙 3)에
    그대로 쓰기 위해서다. 근거를 못 붙일 답은 하지 않는다.
  - `score`가 `MIN_SCORE` 미만이면 근거로 쓰지 않는다. 억지로 답하는 것보다
    "확인되지 않음"이 낫다.
"""
from __future__ import annotations

import json
import math
import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "analysis"))

# 이 점수 미만은 근거로 쓰지 않는다. 골든셋으로 조정한다.
MIN_SCORE = 1.0
_TOKEN = re.compile(r"[가-힣]+|[a-zA-Z]+|[0-9][0-9,.]*")


def tokens(s: str) -> list[str]:
    """한국어는 어절과 글자 2-gram을 함께 낸다. 조사가 붙어도 걸리게 하려는 것."""
    out: list[str] = []
    for m in _TOKEN.finditer(s.lower()):
        w = m.group()
        out.append(w)
        if "가" <= w[0] <= "힣" and len(w) > 1:
            out.extend(w[i:i + 2] for i in range(len(w) - 1))
    return out


class BM25:
    """Okapi BM25. k1은 단어 빈도 포화, b는 문서 길이 보정."""

    def __init__(self, docs: list[list[str]], k1: float = 1.5, b: float = 0.75):
        self.k1, self.b, self.N = k1, b, len(docs)
        self.len = [len(d) for d in docs]
        self.avg = (sum(self.len) / self.N) if self.N else 0.0
        self.tf: list[Counter] = [Counter(d) for d in docs]
        df: Counter = Counter()
        for t in self.tf:
            df.update(t.keys())
        # +0.5 평활화. 모든 문서에 있는 단어의 가중치가 음수가 되지 않게 max(…, 1e-9)
        self.idf = {w: max(math.log((self.N - n + 0.5) / (n + 0.5) + 1.0), 1e-9)
                    for w, n in df.items()}
        self.post: dict[str, list[int]] = {}
        for i, t in enumerate(self.tf):
            for w in t:
                self.post.setdefault(w, []).append(i)

    def search(self, q: list[str], k: int = 5) -> list[tuple[int, float]]:
        scores: dict[int, float] = {}
        for w in set(q):
            idf = self.idf.get(w)
            if idf is None:
                continue
            for i in self.post[w]:
                f = self.tf[i][w]
                norm = f + self.k1 * (1 - self.b + self.b * self.len[i] / (self.avg or 1))
                scores[i] = scores.get(i, 0.0) + idf * f * (self.k1 + 1) / norm
        return sorted(scores.items(), key=lambda x: -x[1])[:k]


@dataclass
class Index:
    """공시 청크 검색 색인."""
    chunks: list[dict] = field(default_factory=list)
    bm25: BM25 | None = None

    # ---- 만들기 ----------------------------------------------------------
    @classmethod
    def from_chunks(cls, chunks: list[dict]) -> "Index":
        if not chunks:
            raise ValueError("색인할 청크가 없습니다")
        docs = [tokens(" ".join(str(c.get(f, "")) for f in
                                ("corp_name", "report_nm", "section", "text")))
                for c in chunks]
        return cls(chunks=chunks, bm25=BM25(docs))

    @classmethod
    def load(cls, path=None, limit: int | None = None) -> "Index":
        """`parsed/chunks.jsonl`에서 읽는다. 경로를 주지 않으면 드라이브에서 찾는다."""
        if path is None:
            from paths import data_file          # 드라이브 경로 해석 (ADR-008)
            path = data_file("parsed", "chunks.jsonl")
        rows = []
        with open(path, encoding="utf-8") as f:
            for i, line in enumerate(f):
                if limit and i >= limit:
                    break
                line = line.strip()
                if line:
                    rows.append(json.loads(line))
        return cls.from_chunks(rows)

    # ---- 찾기 ------------------------------------------------------------
    def search(self, query: str, k: int = 5, *, corp: str | None = None,
               category: str | None = None, min_score: float = MIN_SCORE,
               require_content: int = 1) -> list[dict]:
        """질문 → 근거 후보. 점수가 낮거나 **내용이 안 맞는** 것은 걸러서 돌려준다.

        corp·category를 주면 먼저 좁힌 뒤 점수를 매긴다. 좁히면 표본이 줄어 BM25의
        idf가 흔들리므로, 색인은 그대로 두고 **결과를 거르는** 방식으로 한다.

        require_content: 회사명을 뺀 질문의 내용어가 본문에 최소 몇 개 나와야 근거로
        인정할지. 0이면 끄는 것인데, 끄면 회사명만 맞는 엉뚱한 공시가 근거로 붙는다."""
        if self.bm25 is None:
            raise ValueError("색인이 비어 있습니다")
        # 좁힐 게 있으면 더 넉넉히 뽑아 놓고 거른다
        raw = self.bm25.search(tokens(query), k=k * 8 if (corp or category) else k * 2)
        out = []
        for i, score in raw:
            c = self.chunks[i]
            if corp and corp not in (str(c.get("corp_name", "")), str(c.get("corp_code", "")),
                                     str(c.get("stock_code", ""))):
                continue
            if category and str(c.get("category", "")) != category:
                continue
            if score < min_score:
                continue
            if require_content and content_matches(c, query) < require_content:
                continue
            out.append({"score": round(float(score), 3),
                        "rcept_no": str(c.get("rcept_no", "")),
                        "report_nm": str(c.get("report_nm", "")),
                        "rcept_dt": str(c.get("rcept_dt", "")),
                        "corp_name": str(c.get("corp_name", "")),
                        "category": str(c.get("category", "")),
                        "section": str(c.get("section", "")),
                        "text": str(c.get("text", ""))})
            if len(out) >= k:
                break
        return out


def content_matches(hit: dict, query: str, min_len: int = 2) -> int:
    """질문의 **내용어**가 본문에 몇 개나 실제로 나오는지 센다.

    왜 필요한가: BM25는 "삼성전자 CEO 이름이 뭐야?"에서 회사명만 맞아도 높은 점수를
    준다. 그러면 엉뚱한 배당 공시를 근거랍시고 붙이게 된다. 회사명은 빼고 **나머지
    말이 본문에 실제로 있는지**를 따로 본다. 하나도 없으면 근거가 아니다(철칙 3).

    한국어 조사를 떼려고 끝에서 두 글자까지 잘라 가며 부분 문자열로 찾는다.
    형태소 분석기 없이 "시설투자"가 "신규 시설투자를"에 걸리게 하는 최소한의 처리다."""
    ent = set(_TOKEN.findall(
        f"{hit.get('corp_name', '')} {hit.get('stock_code', '')}".lower()))
    hay = re.sub(r"\s+", "", " ".join(str(hit.get(f, "")) for f in
                                      ("text", "section", "report_nm", "category")).lower())
    n = 0
    for w in _TOKEN.findall(query.lower()):
        if w in ent or len(w) < min_len:
            continue
        for cut in (0, 1, 2):                       # 원형 -> 조사 1글자 -> 2글자
            stem = w[:len(w) - cut] if cut else w
            if len(stem) >= min_len and stem in hay:
                n += 1
                break
    return n


def cite(hit: dict) -> str:
    """근거 한 줄. 공시명·공시일·접수번호를 반드시 넣는다(철칙 3)."""
    nm = hit.get("report_nm") or "공시"
    corp = hit.get("corp_name")
    head = f"{corp} {nm}" if corp else nm
    return f"{head}({hit.get('rcept_dt', '날짜미상')}, 접수번호 {hit.get('rcept_no', '미상')})"
