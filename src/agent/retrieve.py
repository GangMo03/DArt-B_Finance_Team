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

import datetime as _dt
import hashlib
import json
import math
import pickle
import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "analysis"))

# 이 점수 미만은 근거로 쓰지 않는다. 골든셋으로 조정한다.
MIN_SCORE = 1.0
_TOKEN = re.compile(r"[가-힣]+|[a-zA-Z]+|[0-9][0-9,.]*")
# chunks.jsonl 한 줄에서 접수번호만 싸게 뽑는다 (전체 json 파싱을 피하려고).
_RCEPT_IN_LINE = re.compile(r'"rcept_no"\s*:\s*"(\d{14})"')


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


OFFSETS_META = "__meta__"     # 접수번호는 14자리 숫자라 이 키와 겹치지 않는다
_REBUILD_CMD = "python src/agent/retrieve.py --build-offsets"


def offsets_status(chunks_path, offs_path=None) -> dict:
    """오프셋 색인이 `chunks.jsonl`과 **같은 파일에서 만들어진 것인지** 본다.

    왜 필요한가: `chunks.jsonl`을 다시 받거나 재파싱하면 줄 위치가 전부 바뀐다.
    색인은 그대로 남아 있어서, 엉뚱한 바이트 구간을 읽고 **청크 0개**로 조용히
    떨어진다(실제로 리포트 ② 블록이 빈칸이 됐다). 읽기 전에 **크기와 수정시각**을
    비교해 먼저 말해 준다.

    돌려주는 것 — `state`가 판정이다.
      `ok`        색인이 지금 chunks.jsonl에서 만들어졌다
      `stale`     크기 또는 수정시각이 다르다 → 다시 만들어야 한다
      `unknown`   색인에 기록이 없다(옛 형식) → 비교할 수 없다. 읽다가 깨지면 되돌린다
      `missing`   색인이 없다
    """
    chunks_path = Path(chunks_path)
    offs_path = Path(offs_path) if offs_path else chunks_path.with_suffix(".offsets.json")
    out = {"offsets_path": offs_path, "chunks_path": chunks_path, "reason": ""}
    if not offs_path.exists():
        return {**out, "state": "missing", "reason": "오프셋 색인 파일이 없습니다"}
    try:
        st = chunks_path.stat()
    except OSError as e:
        return {**out, "state": "unknown", "reason": f"chunks.jsonl을 볼 수 없습니다 ({e})"}
    try:
        meta = json.loads(offs_path.read_text(encoding="utf-8")).get(OFFSETS_META) or {}
    except (OSError, ValueError) as e:
        return {**out, "state": "stale", "reason": f"색인을 읽을 수 없습니다 ({e})"}
    if not meta.get("chunks_size"):
        return {**out, "state": "unknown",
                "reason": "색인에 원본 기록이 없습니다(2026-11-19 이전 형식)"}
    out["built"] = meta.get("built")
    if int(meta["chunks_size"]) != st.st_size:
        return {**out, "state": "stale",
                "reason": (f"크기가 다릅니다 — 색인 {int(meta['chunks_size']):,}바이트 / "
                           f"지금 {st.st_size:,}바이트")}
    # 수정시각은 다시 받으면 바뀌지만 내용은 같을 수 있다. 크기가 같으면 경고만 한다.
    if abs(float(meta.get("chunks_mtime", 0)) - st.st_mtime) > 2:
        return {**out, "state": "ok", "reason": "크기는 같고 수정시각만 다릅니다(다시 받은 파일)"}
    return {**out, "state": "ok", "reason": "색인이 지금 chunks.jsonl과 맞습니다"}


def build_offsets(chunks_path, out_path=None) -> dict:
    """`chunks.jsonl`을 한 번 훑어 **접수번호 → 줄 위치** 표를 만든다.

    왜 필요한가: `chunks.jsonl`은 1.27GB·54.7만 줄이다. 질문마다 전체를 훑으면
    범위를 좁혀도 15초가 걸린다. 줄 위치를 미리 적어 두면 **필요한 줄만 읽어서**
    1초 안에 끝난다. 시연에서 질문마다 15초를 기다릴 수는 없다.

    한 번만 만들면 되고, 재파싱하면 다시 만들어야 한다(줄 위치가 바뀐다).
        python src/agent/retrieve.py --build-offsets

    만든 원본의 **크기·수정시각을 `__meta__`에 같이 적는다** — 다음에 읽을 때
    `offsets_status`가 이 기록으로 낡았는지 먼저 판정한다.
    """
    chunks_path = Path(chunks_path)
    out_path = Path(out_path) if out_path else chunks_path.with_suffix(".offsets.json")
    off: dict[str, list] = {}
    with open(chunks_path, "rb") as f:
        pos = 0
        for raw in f:
            n = len(raw)
            m = _RCEPT_IN_LINE.search(raw[:140].decode("utf-8", "ignore"))
            if m:
                off.setdefault(m.group(1), []).append([pos, n])
            pos += n
    st = chunks_path.stat()
    payload = dict(off)
    payload[OFFSETS_META] = {"chunks_size": st.st_size, "chunks_mtime": st.st_mtime,
                             "built": _dt.datetime.now().isoformat(timespec="seconds")}
    out_path.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    total = sum(len(v) for v in off.values())
    print(f"[retrieve] 오프셋 색인: 공시 {len(off):,}건 · 청크 {total:,}개 → {out_path}")
    return off


def read_docs_index(path) -> dict:
    """`parsed/docs_index.csv` → `{rcept_no: {회사명·공시명·공시일·유형}}`.

    `rcept_no`는 14자리 문자열이다 — 숫자로 읽으면 앞자리 0이 사라져 조인이 조용히 깨진다.
    """
    import csv
    out = {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            rno = str(row.get("rcept_no", "")).strip()
            if not rno:
                continue
            out[rno] = {
                "corp_code": str(row.get("corp_code", "")).strip(),
                "corp_name": str(row.get("corp_name", "")).strip(),
                "report_nm": str(row.get("report_nm", "")).strip(),
                "rcept_dt": str(row.get("rcept_dt", "")).strip(),
                "category": str(row.get("category", "")).strip(),
            }
    return out


def docs_for(meta: dict, *, corp: str | None = None, category: str | None = None,
             since: str | None = None, until: str | None = None) -> set:
    """조건에 맞는 공시의 `rcept_no` 집합. 색인 범위를 먼저 좁히는 데 쓴다."""
    out = set()
    for rno, m in meta.items():
        if corp and corp not in m["corp_name"]:
            continue
        if category and category != m["category"]:
            continue
        if since and m["rcept_dt"] < since:
            continue
        if until and m["rcept_dt"] > until:
            continue
        out.add(rno)
    return out


def names_from_meta(meta) -> set[str]:
    """`docs_index.csv`(경로 또는 `read_docs_index()` 결과)가 아는 기업명 전체.

    색인에 일부 청크만 담겨 있어도 이 목록으로 "질문이 어느 기업을 묻는지"를
    판단한다. 실패하면 빈 집합을 돌려준다 — 그 경우 호출부가 청크 기업명으로
    내려간다."""
    try:
        if isinstance(meta, (str, Path)):
            meta = read_docs_index(meta) if Path(meta).exists() else {}
        return {str(m.get("corp_name", "")) for m in (meta or {}).values()
                if m.get("corp_name")}
    except Exception:
        return set()


def attach_meta(chunks: list[dict], meta) -> list[dict]:
    """청크에 회사명·공시명·공시일·유형을 붙인다. `section_path`를 `section`으로도 둔다.

    `chunks.jsonl`에는 이 정보가 없다(`chunk_id·rcept_no·kind·section_path·text`뿐).
    근거 표기(철칙 3)와 `content_matches`의 회사명 제외 처리가 이 필드를 쓴다.
    `meta`는 `docs_index.csv` 경로이거나 `read_docs_index()` 결과다.
    붙일 수 없으면 조용히 넘어가지 않고 **몇 건을 못 붙였는지 돌려준다.**
    """
    if chunks and isinstance(meta, (str, Path)):
        meta = read_docs_index(meta) if Path(meta).exists() else {}
    meta = meta or {}
    missing = 0
    for c in chunks:
        m = meta.get(str(c.get("rcept_no", "")))
        if m:
            c.update(m)
        else:
            missing += 1
        c.setdefault("section", c.get("section_path", ""))
    if missing:
        print(f"[retrieve] 공시 메타를 못 붙인 청크 {missing:,}건 "
              f"— docs_index.csv가 chunks.jsonl과 같은 재파싱분인지 확인하세요", file=sys.stderr)
    return chunks


@dataclass
class Index:
    """공시 청크 검색 색인."""
    chunks: list[dict] = field(default_factory=list)
    bm25: BM25 | None = None
    # **이 색인이 아는 기업명 전체.** 색인에 담긴 청크의 기업이 아니라
    # `docs_index.csv`가 아는 50개 기업이다. `limit`으로 앞부분만 색인해도
    # "질문이 어느 기업을 묻는지"는 알아야 한다 — 모르면 `verify`의 기업명
    # 검사가 조용히 꺼지고 **다른 기업 공시를 근거로 답한다**(철칙 3 위반).
    corp_names: set[str] = field(default_factory=set)

    # ---- 만들기 ----------------------------------------------------------
    @classmethod
    def from_chunks(cls, chunks: list[dict], corp_names=None) -> "Index":
        """청크로 색인을 만든다.

        `corp_names`를 주면 그것을 "아는 기업" 목록으로 쓴다(보통 `docs_index.csv`
        전체의 기업명). 주지 않으면 담긴 청크의 기업명만 안다."""
        if not chunks:
            raise ValueError("색인할 청크가 없습니다")
        docs = [tokens(" ".join(str(c.get(f, "")) for f in
                                ("corp_name", "report_nm", "section", "text")))
                for c in chunks]
        names = set(corp_names) if corp_names else {
            str(c.get("corp_name", "")) for c in chunks if c.get("corp_name")}
        return cls(chunks=chunks, bm25=BM25(docs), corp_names=names)

    @classmethod
    def load(cls, path=None, limit: int | None = None, *, meta=None,
             only_rcept=None, kinds=None, keep=None) -> "Index":
        """`parsed/chunks.jsonl`에서 읽는다. 경로를 주지 않으면 드라이브에서 찾는다.

        **`chunks.jsonl`에는 회사명·공시명이 없다.** 들어 있는 것은
        `chunk_id · rcept_no · kind · section_path · text (· table_id)`뿐이다.
        근거 표기(철칙 3)에 필요한 회사명·공시명·공시일은 `parsed/docs_index.csv`에
        있으므로 `rcept_no`로 붙인다. `meta`에 그 경로를 주거나, 주지 않으면 같은
        `parsed/` 폴더에서 찾는다.

        `only_rcept`로 특정 공시만, `kinds`로 `text`/`table`만 골라 색인할 수 있다.
        전체 54.7만 청크를 매번 색인하면 느리므로, 질문이 특정 기업·유형에 대한
        것이면 **먼저 공시를 좁힌 뒤 색인**하는 쪽이 빠르다(`docs_for()` 참고).

        `keep(chunk)`를 주면 그 함수가 True를 돌려준 청크만 색인한다. 색인 비용의
        대부분이 **토큰화**(기업 하나 1.1만 청크 = 14초)라 색인에 넣기 전에 거르는
        것이 중요하다. 정기보고서에서 "재무에 관한 사항" 섹션만 보는 식으로 쓴다.
        """
        if path is None:
            from paths import data_file          # 드라이브 경로 해석 (ADR-010)
            path = data_file("parsed", "chunks.jsonl")
        path = Path(path)
        want = set(map(str, only_rcept)) if only_rcept is not None else None
        kinds = set(kinds) if kinds else None
        rows = []

        # 오프셋 색인이 있고 범위를 좁혔으면 **필요한 줄만 읽는다** (전체 훑기 15초 → 1초 미만)
        offs_path = path.with_suffix(".offsets.json")
        if want is not None and offs_path.exists():
            # **읽기 전에** 색인이 지금 chunks.jsonl에서 만들어진 것인지 본다(크기·수정시각).
            st = offsets_status(path, offs_path)
            if st["state"] == "stale":
                print(f"[retrieve] ⚠ 오프셋 색인이 낡았습니다 — {st['reason']}. "
                      f"전체 훑기로 돌립니다(느립니다). 다시 만들려면: {_REBUILD_CMD}")
                offs_path = None
        if want is not None and offs_path is not None and offs_path.exists():
            offs = json.loads(offs_path.read_text(encoding="utf-8"))
            offs.pop(OFFSETS_META, None)
            stale = False
            with open(path, "rb") as f:
                for rno in want:
                    for pos, n in offs.get(str(rno), []):
                        if limit and len(rows) >= limit:
                            break
                        f.seek(pos)
                        try:
                            c = json.loads(f.read(n).decode("utf-8"))
                        except (UnicodeDecodeError, ValueError):
                            # **낡은 오프셋 색인이다.** chunks.jsonl을 다시 받거나
                            # 재파싱하면 줄 위치가 바뀌는데 색인은 그대로 남는다.
                            # 여기서 죽으면 호출부가 "청크 0개"로 조용히 떨어지므로
                            # (실제로 리포트 ② 블록이 빈칸이 됐다) 전체 훑기로 되돌린다.
                            stale = True
                            break
                        if kinds and c.get("kind") not in kinds:
                            continue
                        if keep is not None and not keep(c):
                            continue
                        rows.append(c)
                    if stale:
                        break
            if stale:
                print(f"[retrieve] ⚠ 오프셋 색인이 낡았습니다 ({offs_path.name}) — "
                      f"줄 위치가 맞지 않습니다. 전체 훑기로 돌립니다. "
                      f"다시 만들려면: {_REBUILD_CMD}")
                rows = []
            else:
                meta_src = meta if meta is not None else path.parent / "docs_index.csv"
                attach_meta(rows, meta_src)
                known = names_from_meta(meta_src)
                return (cls(chunks=[], bm25=None, corp_names=known) if not rows
                        else cls.from_chunks(rows, corp_names=known))

        with open(path, encoding="utf-8") as f:
            for line in f:
                if limit and len(rows) >= limit:
                    break
                if not line.strip():
                    continue
                # **파싱 전에 거른다.** chunks.jsonl은 1.27GB·54.7만 줄이라
                # 줄마다 json.loads를 하면 범위를 좁혀도 27초가 걸린다. 접수번호는
                # 줄 앞머리에 있으니 정규식으로 먼저 뽑아 보고, 원하는 공시가 아니면
                # 파싱하지 않는다. (키 순서가 바뀌면 아래 fallback이 받는다.)
                if want is not None:
                    m = _RCEPT_IN_LINE.search(line, 0, 140)
                    if m is not None:
                        if m.group(1) not in want:
                            continue
                    elif str(json.loads(line).get("rcept_no")) not in want:
                        continue
                c = json.loads(line)
                if kinds and c.get("kind") not in kinds:
                    continue
                if keep is not None and not keep(c):
                    continue
                rows.append(c)
        meta_src = meta if meta is not None else path.parent / "docs_index.csv"
        attach_meta(rows, meta_src)
        known = names_from_meta(meta_src)
        if not rows:
            # 조건에 맞는 청크가 없으면 **빈 색인**을 돌려준다. 예외를 던지면
            # 에이전트가 "공시에서 확인되지 않음"으로 답할 기회를 잃는다(철칙 3).
            return cls(chunks=[], bm25=None, corp_names=known)
        return cls.from_chunks(rows, corp_names=known)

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
            # `kind`·`table_id`·`chunk_id`도 함께 돌려준다 — 수치 구조화 출력(values.py)이
            # "이 숫자는 어느 표에서 왔나"를 적어야 하고, 근거 검증(verify.py)이 표의
            # 행·열 제목을 보려면 표 청크인지 알아야 한다.
            out.append({"score": round(float(score), 3),
                        "rcept_no": str(c.get("rcept_no", "")),
                        "report_nm": str(c.get("report_nm", "")),
                        "rcept_dt": str(c.get("rcept_dt", "")),
                        "corp_name": str(c.get("corp_name", "")),
                        "corp_code": str(c.get("corp_code", "")),
                        "stock_code": str(c.get("stock_code", "")),
                        "category": str(c.get("category", "")),
                        "section": str(c.get("section", "")),
                        "kind": str(c.get("kind", "")),
                        "chunk_id": str(c.get("chunk_id", "")),
                        "table_id": str(c.get("table_id", "")),
                        "text": str(c.get("text", ""))})
            if len(out) >= k:
                break
        return out


# ---------------------------------------------------------------------------
# 색인 캐시 - 같은 범위를 두 번 색인하지 않는다 (개선 ④)
# ---------------------------------------------------------------------------
CACHE_DIR = "agent_cache"
# 이보다 큰 캐시는 저장하지 않는다. 디스크를 채우는 대신 다시 만든다
CACHE_MAX_MB = 60


def cache_dir(chunks_path) -> Path:
    """캐시를 둘 곳. 데이터 루트의 `agent_cache/` — 원본(parsed/)은 건드리지 않는다."""
    p = Path(chunks_path).resolve().parent.parent / CACHE_DIR
    p.mkdir(parents=True, exist_ok=True)
    return p


def cache_key(chunks_path, scope: dict) -> str:
    """캐시 이름. **chunks.jsonl의 크기·수정시각을 섞는다** — 재파싱하면 캐시가
    자동으로 무효가 되게 하려는 것이다(옛 색인으로 답하면 근거가 틀어진다)."""
    st = Path(chunks_path).stat()
    raw = json.dumps({"scope": scope, "size": st.st_size, "mtime": int(st.st_mtime)},
                     ensure_ascii=False, sort_keys=True)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def cached_index(chunks_path, scope: dict, build, *, verbose: bool = False) -> "Index":
    """캐시에 있으면 읽고, 없으면 `build()`로 만들어 저장한다.

    왜 필요한가: 기업 하나의 청크를 색인하는 데 토큰화 14초 + BM25 5초가 든다.
    시연에서 질문마다 18초를 기다릴 수 없다. 캐시를 읽으면 1초 미만이다.
    미리 만들어 두려면 `python src/agent/retrieve.py --build-cache`.

    왜 pickle인가 (보안 메모): BM25의 postings/Counter를 JSON으로 적으면 파일이
    몇 배 커지고 읽는 데 더 오래 걸린다. 여기서 읽는 pickle은 **이 함수가 직접 만들어
    데이터 루트의 `agent_cache/`에 넣은 파일뿐**이고, 외부에서 받은 파일을 읽지 않는다.
    `chunks.jsonl`의 크기·수정시각이 이름에 섞여 있어 재파싱하면 저절로 버려진다.
    남이 준 캐시 파일을 이 폴더에 넣지 말 것 — pickle은 코드 실행이 가능하다.
    """
    d = cache_dir(chunks_path)
    f = d / f"idx_{cache_key(chunks_path, scope)}.pkl"
    if f.exists():
        try:
            with open(f, "rb") as fh:
                idx = pickle.load(fh)
            if isinstance(idx, Index):
                if verbose:
                    print(f"[색인] 캐시 사용 {f.name} (청크 {len(idx.chunks):,}개)")
                return idx
        except Exception as e:                  # 깨진 캐시는 버리고 다시 만든다
            print(f"[색인] 캐시를 못 읽어 다시 만듭니다: {e}", file=sys.stderr)
    idx = build()
    try:
        tmp = f.with_suffix(".tmp")
        with open(tmp, "wb") as fh:
            pickle.dump(idx, fh, protocol=pickle.HIGHEST_PROTOCOL)
        if tmp.stat().st_size > CACHE_MAX_MB * 1_000_000:
            tmp.unlink()
            if verbose:
                print(f"[색인] 캐시가 {CACHE_MAX_MB}MB를 넘어 저장하지 않았습니다")
        else:
            tmp.replace(f)
    except Exception as e:
        print(f"[색인] 캐시 저장 실패(동작에는 영향 없음): {e}", file=sys.stderr)
    return idx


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


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="공시 검색 색인 도구")
    ap.add_argument("--chunks", help="parsed/chunks.jsonl 경로 (기본: 드라이브)")
    ap.add_argument("--build-offsets", action="store_true",
                    help="접수번호 → 줄 위치 표를 만든다. 재파싱하면 다시 만들어야 한다")
    ap.add_argument("--check-offsets", action="store_true",
                    help="오프셋 색인이 지금 chunks.jsonl과 맞는지 본다(크기·수정시각)")
    a = ap.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    path = a.chunks
    if path is None:
        from paths import data_file
        path = data_file("parsed", "chunks.jsonl")
    if a.build_offsets:
        build_offsets(path)
        return 0
    if a.check_offsets:
        st = offsets_status(path)
        mark = {"ok": "✓", "stale": "✗", "unknown": "?", "missing": "✗"}[st["state"]]
        print(f"[retrieve] {mark} {st['state']} — {st['reason']}")
        if st.get("built"):
            print(f"           색인 만든 때: {st['built']}")
        if st["state"] in ("stale", "missing"):
            print(f"           다시 만들기: {_REBUILD_CMD}")
            return 1
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
