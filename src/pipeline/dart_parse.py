#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
DArt-B 학술제 공시 원문 파서

dart_collect.py 로 받은 원문 ZIP(raw/docs/...)을 읽어서 분석·검색에 쓸 수 있는 형태로 바꿉니다.

단계
  parse     : ZIP 안의 XML/HTML → 섹션 본문, 표, 검색용 청크 추출 (중단 후 이어서 가능)
  validate  : 사업·반기·분기보고서 표에서 뽑은 주요 재무 수치를 재무제표 API 값과 대조
  inspect   : 공시 한 건의 섹션 구조와 표를 화면에 출력 (파싱 확인용)
  all       : parse → validate

사용 예
  python dart_parse.py parse    --data "G:/내 드라이브/DArtB_공시데이터"
  python dart_parse.py validate --data "G:/내 드라이브/DArtB_공시데이터"
  python dart_parse.py inspect  --data "G:/내 드라이브/DArtB_공시데이터" --rcept 20250311001085

결과 (data/parsed/)
  docs_index.csv     공시별 파싱 결과 요약 (섹션 수, 표 수, 글자 수, 상태)
  sections.jsonl     섹션별 본문 (표 자리에는 [[TABLE 표ID]] 표시)
  tables.jsonl       표 (병합 셀 펼친 2차원 배열, 마크다운, 단위·배수)
  chunks.jsonl       검색(RAG)용 청크 (본문 약 1,200자 단위 + 표 단위)
  validation.csv     재무 수치 대조 결과 (validate 단계)
"""
from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys
import zipfile
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

import pandas as pd
from lxml import etree
from lxml import html as lhtml

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

CSV_ENC = "utf-8-sig"
XML5 = {"amp", "lt", "gt", "quot", "apos"}
SECTION_RE = re.compile(r"^SECTION-(\d+)$")
WS = re.compile(r"[ \t\r\f\v\u00a0\u3000]+")
UNIT_RE = re.compile(r"단\s*위\s*[:：]?\s*([^)\]\n,]+)")
# 부분문자열로 찾으므로 반드시 '긴 이름부터' 확인해야 한다.
# 예전에는 목록이 길이순이 아니어서 '천억원'이 '억원'에 먼저 걸려 1000배 작게 읽혔다.
# 아래 _UNIT_SPEC은 사람이 읽기 좋은 순서로 두고, UNIT_MULT에서 길이 내림차순으로 정렬한다.
_UNIT_SPEC = [
    ("조원", 1e12), ("천억원", 1e11), ("백억원", 1e10), ("십억원", 1e9), ("억원", 1e8),
    ("천만원", 1e7), ("백만원", 1e6), ("십만원", 1e5), ("만원", 1e4), ("천원", 1e3), ("원", 1.0),
    ("백만달러", 1e6), ("천달러", 1e3), ("USD", 1.0), ("달러", 1.0),
    ("%", None), ("주", None), ("명", None), ("배", None),
]
UNIT_MULT = sorted(_UNIT_SPEC, key=lambda x: -len(x[0]))
SKIP_TAGS = {"TOC", "COLGROUP", "COL", "IMG", "IMAGE", "PGBRK", "SCRIPT", "STYLE", "HEAD", "META"}
TEXT_TAGS = {"P", "PARAGRAPH", "PRE", "LI", "H1", "H2", "H3", "H4", "H5", "H6", "COVER-TITLE"}
CHUNK_CHARS = 1200
TABLE_CHUNK_ROWS = 30


# --------------------------------------------------------------------------
# 공통 유틸
# --------------------------------------------------------------------------
def clean(s: str | None) -> str:
    if not s:
        return ""
    s = WS.sub(" ", s)
    s = re.sub(r"\s*\n\s*", "\n", s)
    return s.strip()


def comma_groups_ok(t: str) -> bool:
    """천 단위 쉼표 묶음이 올바른지 본다. 깨져 있으면 원문이 잘린 것이다.

    쉼표를 그냥 떼면 자릿수가 틀린 값이 **조용히** 들어간다. 실제 사례:
    대한항공 반기보고서(20250814004301) 요약연결재무정보의 자본총계가
    원문에 `11,531,36`으로 적혀 있었다(마지막 자리 누락, 공시 자체의 오타).
    쉼표를 떼면 1,153,136이 되어 참값 11,531,367의 10분의 1이 된다.
    같은 표에서 자산 47,337,999 = 부채 35,806,632 + 자본 11,531,367이
    성립하므로 마지막 한 자리가 빠진 것이 맞다.

    쉼표가 없으면 검사하지 않는다(판단 근거가 없다). 쉼표가 있으면
    첫 묶음은 1~3자리, 나머지는 정확히 3자리여야 한다.
    """
    head = re.sub(r"^[(\s+\-−–△▲]+", "", t.split(".")[0])
    head = re.sub(r"[)\s]+$", "", head)
    if "," not in head:
        return True
    g = head.split(",")
    return 1 <= len(g[0]) <= 3 and all(len(x) == 3 for x in g[1:])


def to_number(s) -> float | None:
    """'1,234' '(1,234)' '△1,234' '-1,234.5' → 숫자. 숫자가 아니면 None."""
    if s is None:
        return None
    t = str(s).strip()
    # 셀에 붙어 오는 주석·강조 표시와 단위 꼬리를 떼낸다. 예: '1,234 (주1)', '＊1,234', '1,234원'
    t = re.sub(r"\((?:주|주석)\s*\d*\)|\(단위[^)]*\)", "", t)
    t = re.sub(r"[*＊※†‡]", "", t)
    t = re.sub(r"(?<=\d)\s*(?:원|주|명|배|백만원|천원|억원)\s*$", "", t)
    # 숫자 **안쪽**의 줄바꿈·공백을 먼저 없앤다. 원문 HTML이 긴 숫자를 줄바꿈으로
    # 끊어 놓는 경우가 있다. 예: 한화오션 20240813001552의 부채총계 셀이
    # '11,890,72\n5'였다. 이대로는 숫자로 안 읽혀 전기 값 9,632,616이 들어갔다.
    # 붙이면 11,890,725가 되어 API값 11,890,725,149,507과 맞는다.
    # 두 숫자가 한 칸에 들어 있어 잘못 붙는 경우는 아래 쉼표 묶음 검사가 잡는다.
    t = re.sub(r"(?<=[\d,])[\s 　]+(?=[\d,])", "", t)
    if not comma_groups_ok(t):     # '11,531,36' 같은 잘린 숫자는 쓰지 않는다
        return None
    t = t.replace(",", "").replace(" ", "").replace(" ", "")
    if t in ("", "-", "−", "–", "0-", "N/A", "해당사항없음"):
        return None
    neg = False
    if t.startswith("(") and t.endswith(")"):
        neg, t = True, t[1:-1]
    if t[:1] in ("△", "▲", "-", "−", "–"):
        neg, t = True, t[1:]
    if not re.fullmatch(r"\d+(\.\d+)?", t):
        return None
    v = float(t)
    return -v if neg else v


def detect_unit(*texts: str) -> tuple[str, float | None]:
    for t in texts:
        if not t:
            continue
        m = UNIT_RE.search(t)
        if m:
            u = m.group(1).replace(" ", "")
            for name, mult in UNIT_MULT:
                if name in u:
                    return u, mult
            return u, None
    return "", None


def decode_bytes(raw: bytes) -> str:
    head = raw[:300].decode("ascii", errors="ignore")
    m = re.search(r'encoding=["\']([\w-]+)["\']', head) or re.search(r'charset=["\']?([\w-]+)', raw[:3000].decode("ascii", errors="ignore"))
    encs = ([m.group(1)] if m else []) + ["utf-8", "cp949", "euc-kr"]
    for e in encs:
        try:
            return raw.decode(e)
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode("utf-8", errors="replace")


def fix_entities(text: str) -> str:
    """XML에 없는 HTML 엔티티(&nbsp; 등)와 이스케이프 안 된 & 처리"""
    def rep(m):
        name = m.group(1)
        if name in XML5:
            return m.group(0)
        u = html.unescape(m.group(0))
        return u if u != m.group(0) else "&amp;" + name + ";"
    text = re.sub(r"&([A-Za-z][A-Za-z0-9]*);", rep, text)
    return re.sub(r"&(?!(?:amp|lt|gt|quot|apos|#\d+|#x[0-9A-Fa-f]+);)", "&amp;", text)


def parse_tree(raw: bytes, filename: str):
    text = decode_bytes(raw)
    is_html = filename.lower().endswith((".htm", ".html")) or re.search(r"<html", text[:3000], re.I)
    if is_html:
        return lhtml.fromstring(text), "html"
    text = re.sub(r"^\s*<\?xml[^>]*\?>", "", text)
    text = fix_entities(text)
    parser = etree.XMLParser(recover=True, huge_tree=True, resolve_entities=False)
    root = etree.fromstring(text.encode("utf-8"), parser)
    if root is None:
        raise ValueError("XML 파싱 실패")
    return root, "xml"


def tag_of(el) -> str:
    t = el.tag
    if not isinstance(t, str):
        return ""
    return t.split("}")[-1].upper()


def text_of(el) -> str:
    parts = []
    for node in el.iter():
        if not isinstance(node.tag, str):
            continue
        if tag_of(node) == "BR":
            parts.append("\n")
        if node.text:
            parts.append(node.text)
        if node is not el and node.tail:
            parts.append(node.tail)
    return clean("".join(parts))


# --------------------------------------------------------------------------
# 표 처리
# --------------------------------------------------------------------------
CELL_TAGS = {"TD", "TH", "TE", "TU"}


def table_grid(tbl) -> tuple[list[list[str]], int]:
    """병합 셀(ROWSPAN/COLSPAN)을 펼친 2차원 표와 헤더 행 수"""
    rows = []
    header_rows = 0
    for tr in tbl.iter():
        if tag_of(tr) != "TR":
            continue
        cells = [c for c in tr if tag_of(c) in CELL_TAGS]
        in_head = any(tag_of(a) == "THEAD" for a in tr.iterancestors())
        all_th = cells and all(tag_of(c) == "TH" for c in cells)
        rows.append((cells, in_head or all_th))
    grid: list[list[str]] = []
    pending: dict[tuple[int, int], str] = {}
    first_span = max((int(re.sub(r"\D", "", c.get("ROWSPAN", c.get("rowspan", "1"))) or 1) for c in rows[0][0]), default=1) if rows else 1
    for r, (cells, is_head) in enumerate(rows):
        line: list[str] = []
        c = 0
        it = iter(cells)
        cell = next(it, None)
        while cell is not None or any(k[0] == r and k[1] >= c for k in pending):
            if (r, c) in pending:
                line.append(pending.pop((r, c)))
                c += 1
                continue
            if cell is None:
                c += 1
                if c > 500:
                    break
                continue
            txt = text_of(cell)
            rs = int(re.sub(r"\D", "", cell.get("ROWSPAN", cell.get("rowspan", "1"))) or 1)
            cs = int(re.sub(r"\D", "", cell.get("COLSPAN", cell.get("colspan", "1"))) or 1)
            for dc in range(cs):
                line.append(txt)
                for dr in range(1, rs):
                    pending[(r + dr, c + dc)] = txt
            c += cs
            cell = next(it, None)
        grid.append(line)
        if is_head and r == header_rows:
            header_rows += 1
    width = max((len(x) for x in grid), default=0)
    grid = [x + [""] * (width - len(x)) for x in grid]
    if header_rows == 0 and len(grid) > 1:
        first = grid[0]
        if first and sum(to_number(x) is not None for x in first) == 0 and any(first):
            header_rows = min(first_span, len(grid) - 1)   # 첫 행의 세로 병합만큼 헤더로
    return grid, header_rows


def grid_to_markdown(grid: list[list[str]], header_rows: int, max_rows: int | None = None) -> str:
    if not grid:
        return ""
    width = len(grid[0])
    esc = lambda s: s.replace("|", "/").replace("\n", " ")
    if header_rows:
        head = []
        for ci in range(width):
            parts = []
            for r in range(header_rows):
                v = grid[r][ci]
                if v and (not parts or parts[-1] != v):
                    parts.append(v)
            head.append(" / ".join(parts))
        body = grid[header_rows:]
    else:
        head, body = [f"열{i + 1}" for i in range(width)], grid
    if max_rows:
        body = body[:max_rows]
    lines = ["| " + " | ".join(esc(h) for h in head) + " |", "|" + "---|" * width]
    lines += ["| " + " | ".join(esc(x) for x in row) + " |" for row in body]
    return "\n".join(lines)


def is_unit_only(grid: list[list[str]]) -> bool:
    flat = " ".join(x for row in grid for x in row if x).strip()
    return bool(flat) and len(grid) <= 2 and len(flat) < 80 and bool(UNIT_RE.search(flat))


# --------------------------------------------------------------------------
# 문서 파싱
# --------------------------------------------------------------------------
class DocParser:
    def __init__(self, rcept_no: str, file: str, file_no: int = 0):
        self.rcept_no, self.file, self.file_no = rcept_no, file, file_no
        self.sections: list[dict] = []
        self.tables: list[dict] = []
        self.stack: list[str] = []
        self.pending_unit: tuple[str, float | None] = ("", None)
        self.last_text = ""

    def new_section(self, level: int, title: str):
        sid = f"{self.file}#s{len(self.sections):04d}"
        sec = {"section_id": sid, "file": self.file, "level": level, "title": title,
               "path": " > ".join(self.stack + ([title] if title else [])), "parts": []}
        self.sections.append(sec)
        return sec

    def add_table(self, el, sec, caption: str):
        grid, hdr = table_grid(el)
        if not grid or not any(any(x for x in row) for row in grid):
            return
        if is_unit_only(grid):
            self.pending_unit = detect_unit(" ".join(" ".join(r) for r in grid))
            return
        first_rows = " ".join(" ".join(r) for r in grid[:2])
        unit, mult = detect_unit(caption, first_rows, self.last_text[-120:])
        if not unit and self.pending_unit[0]:
            unit, mult = self.pending_unit
        self.pending_unit = ("", None)
        tid = f"{self.rcept_no}_{self.file_no:02d}_t{len(self.tables):04d}"   # 파일번호_표번호
        self.tables.append({
            "table_id": tid, "rcept_no": self.rcept_no, "file": self.file,
            "section_id": sec["section_id"], "section_path": sec["path"],
            "caption": caption or (self.last_text[-120:] if len(self.last_text) < 300 else ""),
            "unit": unit, "unit_mult": mult, "n_rows": len(grid), "n_cols": len(grid[0]),
            "header_rows": hdr, "cells": grid, "markdown": grid_to_markdown(grid, hdr),
        })
        sec["parts"].append(f"[[TABLE {tid}]]")

    def walk(self, children, sec, caption="", in_section=False):
        for child in children:
            t = tag_of(child)
            if not t or t in SKIP_TAGS:
                continue
            m = SECTION_RE.match(t)
            if m:
                level = int(m.group(1))
                title_el = next((c for c in child if tag_of(c) == "TITLE"), None)
                title = text_of(title_el) if title_el is not None else ""
                self.stack = self.stack[: level - 1]
                new = self.new_section(level, title)
                self.stack.append(title)
                self.walk(child, new, in_section=True)
                self.stack = self.stack[: level - 1]
                continue
            if t == "TITLE":
                if in_section:          # 섹션 제목은 new_section에서 이미 사용
                    in_section = False
                    continue
                txt = text_of(child)
                if txt:
                    sec["parts"].append(txt)
                    self.last_text = txt
                continue
            if t == "TABLE-GROUP":
                cap_el = next((c for c in child if tag_of(c) == "TITLE"), None)
                cap = text_of(cap_el) if cap_el is not None else ""
                if cap:
                    sec["parts"].append(cap)
                    self.last_text = cap
                self.walk([c for c in child if c is not cap_el], sec, cap)
                continue
            if t == "TABLE":
                self.add_table(child, sec, caption)
                continue
            if t in TEXT_TAGS:
                txt = text_of(child)
                if txt:
                    sec["parts"].append(txt)
                    self.last_text = txt
                    u = detect_unit(txt) if len(txt) < 60 else ("", None)
                    if u[0]:
                        self.pending_unit = u
                continue
            if child.text and clean(child.text):      # DIV 등에 바로 들어있는 글
                sec["parts"].append(clean(child.text))
                self.last_text = clean(child.text)
            self.walk(child, sec, caption)
            if child.tail and clean(child.tail):
                sec["parts"].append(clean(child.tail))

    def run(self, root, kind: str) -> dict:
        doc_name = company = ""
        for el in root.iter():
            t = tag_of(el)
            if t == "DOCUMENT-NAME" and not doc_name:
                doc_name = text_of(el)
            elif t == "COMPANY-NAME" and not company:
                company = text_of(el)
            if doc_name and company:
                break
        body = None
        for el in root.iter():
            if tag_of(el) == "BODY":
                body = el
                break
        body = body if body is not None else root
        top = self.new_section(0, "(문서 시작)")
        self.walk(body, top)
        if kind == "html" and not doc_name:
            title = root.find(".//title")
            doc_name = clean(title.text) if title is not None and title.text else ""
        secs = []
        for s in self.sections:
            txt = "\n".join(p for p in s.pop("parts") if p)
            if s["level"] == 0 and not txt:
                continue
            s["text"] = txt
            secs.append(s)
        self.sections = secs
        return {"doc_name": doc_name, "company": company}


def parse_zip(path: Path, rcept_no: str) -> dict:
    out = {"rcept_no": rcept_no, "sections": [], "tables": [], "files": [], "status": "ok", "error": ""}
    try:
        with zipfile.ZipFile(path) as z:
            names = sorted(n for n in z.namelist() if n.lower().endswith((".xml", ".htm", ".html")))
            # 본문(접수번호.xml)을 먼저, 첨부(접수번호_xxxxx.xml)를 뒤에
            names.sort(key=lambda n: (0 if Path(n).stem == rcept_no else 1, n))
            for k, n in enumerate(names):
                raw = z.read(n)
                try:
                    root, kind = parse_tree(raw, n)
                    p = DocParser(rcept_no, Path(n).name, k)
                    meta = p.run(root, kind)
                    out["files"].append({"file": Path(n).name, "kind": kind, "is_main": Path(n).stem == rcept_no, **meta,
                                         "n_sections": len(p.sections), "n_tables": len(p.tables)})
                    out["sections"] += p.sections
                    out["tables"] += p.tables
                except Exception as e:
                    out["files"].append({"file": Path(n).name, "error": str(e)[:200]})
                    out["status"] = "partial"
        if not out["files"]:
            out["status"], out["error"] = "empty", "ZIP 안에 XML/HTML 없음"
    except zipfile.BadZipFile as e:
        out["status"], out["error"] = "bad_zip", str(e)[:200]
    except Exception as e:
        out["status"], out["error"] = "error", str(e)[:200]
    return out


SMALL_TABLE_ROWS = 3        # 본문 행 수가 이 이하이거나
SMALL_TABLE_CHARS = 600     # 마크다운이 이 길이 이하인 표는 본문에 합친다
SKIP_LARGE_ATTACHMENT_TABLES = True   # 첨부서류(감사보고서 등)의 큰 표(주석)는 청크에서 제외
CHUNK_OVERLAP = 150


def _is_small(t: dict) -> bool:
    return (t["n_rows"] - t["header_rows"]) <= SMALL_TABLE_ROWS or len(t["markdown"]) <= SMALL_TABLE_CHARS


def _table_label(t: dict) -> str:
    return (f"[표] {t['caption']}".strip() + (f" (단위: {t['unit']})" if t.get("unit") else "")).strip()


def _split_text(text: str) -> list[str]:
    out, buf = [], ""
    for para in text.split("\n"):
        while len(para) > CHUNK_CHARS:
            if buf:
                out.append(buf); buf = ""
            out.append(para[:CHUNK_CHARS]); para = para[CHUNK_CHARS - CHUNK_OVERLAP:]
        if buf and len(buf) + len(para) + 1 > CHUNK_CHARS:
            out.append(buf); buf = buf[-CHUNK_OVERLAP:]
        buf = (buf + "\n" + para).strip()
    if buf:
        out.append(buf)
    return out


def make_chunks(meta: dict, sections: list[dict], tables: list[dict]) -> list[dict]:
    """검색용 청크 (정책 v2, CHUNK_POLICY_V2).
    - 작은 표는 따로 떼지 않고 원래 위치의 본문에 합친다 (표 수백 개가 각각 청크가 되던 문제)
    - 큰 표는 30행 단위 청크, 첨부서류의 큰 표(감사보고서 주석 등)는 제외
    - 청크에는 최소 필드만: 기업명·공시명·공시일은 rcept_no로 docs_index/filings_selected와 조인"""
    rno = meta["rcept_no"]
    by_id = {t["table_id"]: t for t in tables}
    chunks = []
    for s in sections:
        def repl(m):
            t = by_id.get(m.group(1))
            return ("\n" + _table_label(t) + "\n" + t["markdown"] + "\n") if t is not None and _is_small(t) else ""
        text = re.sub(r"\[\[TABLE ([^\]]+)\]\]", repl, s["text"]).strip()
        if len(text) < 5:
            continue
        for piece in _split_text(text):
            chunks.append({"kind": "text", "section_path": s["path"], "text": piece})
    for t in tables:
        if _is_small(t):
            continue
        if SKIP_LARGE_ATTACHMENT_TABLES and not t["file"].startswith(rno + "."):
            continue
        grid, hdr = t["cells"], t["header_rows"]
        for start in range(0, max(len(grid) - hdr, 1), TABLE_CHUNK_ROWS):
            sub = grid[:hdr] + grid[hdr + start: hdr + start + TABLE_CHUNK_ROWS]
            chunks.append({"kind": "table", "section_path": t["section_path"], "table_id": t["table_id"],
                           "text": _table_label(t) + "\n" + grid_to_markdown(sub, hdr)})
    return [{"chunk_id": f"{rno}_c{i:05d}", "rcept_no": rno, **c} for i, c in enumerate(chunks)]


# --------------------------------------------------------------------------
# 단계: parse
# --------------------------------------------------------------------------
def _job(args):
    path, rcept_no = args
    return parse_zip(Path(path), rcept_no)


def stage_parse(data: Path, a):
    sel_p = data / "meta" / "filings_selected.csv"
    if not sel_p.exists():
        raise SystemExit("meta/filings_selected.csv가 없어요. dart_collect.py로 먼저 수집하세요.")
    sel = pd.read_csv(sel_p, dtype=str, encoding=CSV_ENC).fillna("")
    if a.category:
        sel = sel[sel["category"].isin(a.category)]
    if a.corp:
        sel = sel[sel["corp_code"].isin(a.corp) | sel["stock_code"].isin(a.corp)]
    sel["zip"] = sel.apply(lambda r: str(data / "raw" / "docs" / r["corp_code"] / f"{r['rcept_no']}.zip"), axis=1)
    sel = sel[sel["zip"].map(lambda p: Path(p).exists())]
    out = data / "parsed"
    out.mkdir(parents=True, exist_ok=True)
    idx_p = out / "docs_index.csv"
    done = set()
    if idx_p.exists() and not a.redo:
        done = set(pd.read_csv(idx_p, dtype=str, encoding=CSV_ENC)["rcept_no"])
    if a.redo:
        for f in ("docs_index.csv", "sections.jsonl", "tables.jsonl", "chunks.jsonl"):
            (out / f).unlink(missing_ok=True)
    todo = sel[~sel["rcept_no"].isin(done)]
    if a.limit:
        todo = todo.head(a.limit)
    print(f"[parse] 원문 {len(sel):,}건 / 완료 {len(sel) - len(sel[~sel['rcept_no'].isin(done)]):,}건 / 이번에 {len(todo):,}건")
    if todo.empty:
        return
    meta_by = {r["rcept_no"]: r for r in todo.to_dict("records")}
    new_idx = not idx_p.exists()
    fs = open(out / "sections.jsonl", "a", encoding="utf-8")
    ft = open(out / "tables.jsonl", "a", encoding="utf-8")
    fc = open(out / "chunks.jsonl", "a", encoding="utf-8")
    fi = open(idx_p, "a", encoding=CSV_ENC, newline="")
    cols = ["rcept_no", "corp_code", "corp_name", "report_nm", "category", "rcept_dt", "status",
            "n_files", "n_sections", "n_tables", "n_chunks", "n_chars", "doc_name", "error", "parsed_at"]
    if new_idx:
        fi.write(",".join(cols) + "\n")
    jobs = [(r["zip"], r["rcept_no"]) for r in todo.to_dict("records")]

    def handle(res, i):
        m = meta_by[res["rcept_no"]]
        for s in res["sections"]:
            s.update(rcept_no=res["rcept_no"], corp_code=m["corp_code"])
            fs.write(json.dumps(s, ensure_ascii=False) + "\n")
        for t in res["tables"]:
            t["corp_code"] = m["corp_code"]
            ft.write(json.dumps(t, ensure_ascii=False) + "\n")
        chunks = make_chunks(m, res["sections"], res["tables"])
        for c in chunks:
            fc.write(json.dumps(c, ensure_ascii=False) + "\n")
        main = next((f for f in res["files"] if f.get("is_main")), res["files"][0] if res["files"] else {})
        errs = "; ".join(f"{f['file']}: {f['error']}" for f in res["files"] if f.get("error")) or res["error"]
        row = [res["rcept_no"], m["corp_code"], m.get("corp_name", ""), m.get("report_nm", ""), m.get("category", ""),
               m.get("rcept_dt", ""), res["status"], len(res["files"]), len(res["sections"]), len(res["tables"]),
               len(chunks), sum(len(s["text"]) for s in res["sections"]), main.get("doc_name", ""), errs,
               f"{datetime.now():%Y-%m-%d %H:%M:%S}"]
        fi.write(",".join('"' + str(x).replace('"', "'").replace("\n", " ") + '"' for x in row) + "\n")
        if i % 25 == 0 or i == len(jobs):
            for f in (fs, ft, fc, fi):
                f.flush()
            print(f"[parse] {i:,}/{len(jobs):,}  {m.get('corp_name', '')} {m.get('report_nm', '')[:30]}")

    try:
        if a.workers and a.workers > 1:
            with ProcessPoolExecutor(max_workers=a.workers) as ex:
                futs = [ex.submit(_job, j) for j in jobs]
                for i, fu in enumerate(as_completed(futs), 1):
                    handle(fu.result(), i)
        else:
            for i, j in enumerate(jobs, 1):
                handle(_job(j), i)
    finally:
        for f in (fs, ft, fc, fi):
            f.close()
    idx = pd.read_csv(idx_p, dtype=str, encoding=CSV_ENC)
    bad = idx[idx["status"] != "ok"]
    print(f"[parse] 누적 {len(idx):,}건 파싱 / 문제 {len(bad):,}건 (docs_index.csv의 status 확인)")


# --------------------------------------------------------------------------
# 단계: validate  (표에서 뽑은 재무 수치 vs 재무제표 API)
# --------------------------------------------------------------------------
ACCOUNTS = {
    # 자산 합계를 '자산총계'라고 쓰지 않고 '부채와자본총계'·'자본과부채총계'로 쓰는
    # 양식이 있다. 재무상태표 항등식(자산 = 부채 + 자본)상 **같은 값**이라 별칭으로 묶는다.
    # 기열·혁진 확인(2026-11-19): `_workspace/p2_기열혁진_파싱불일치_회계판단_답변.md`, ADR-019.
    # **`자산총액`은 기열·혁진 답변에 없던 추가 별칭이다 — 확인 요청 중**(다음 회의 안건).
    # 실측: 자산총계 `파싱_없음` 203건 중 14건이 케이티앤지 정기보고서 요약연결재무정보이고,
    # 그 표의 행 이름이 `자산총액`(총계가 아니라 총액)이다. 부채총계·자본총계는 그대로라
    # 같은 표에서 자산만 빠졌다. 같은 자리의 같은 합계라 별칭으로 넣되, 승인 전까지
    # 이 주석을 지우지 않는다.
    "자산총계": [r"^(연결)?자산총계$", r"^(연결)?자산총액$",
                 r"^(연결)?부채와자본총계$", r"^(연결)?자본과부채총계$",
                 r"^(연결)?부채및자본총계$", r"^(연결)?자본및부채총계$"],
    "부채총계": [r"^(연결)?부채총계$"],
    "자본총계": [r"^(연결)?자본총계$"],
    "매출액": [r"^(연결)?매출액$", r"^(연결)?수익\(?매출액\)?$", r"^(연결)?영업수익$", r"^(연결)?매출$"],
    "영업이익": [r"^(연결)?영업이익(\(손실\))?$", r"^(연결)?영업손익$"],
    # 요약 '연결'재무정보는 행 이름을 '연결당기순이익'·'연결총당기순이익'으로 쓴다.
    # 접두어를 허용하지 않으면 연결 표에서 순이익을 못 찾고 별도 표 값이 들어온다(2026-11-12 확인).
    # 단, '지배기업소유주지분순이익'·'비지배지분순이익'·'법인세비용차감전순이익'·'주당순이익'은
    # 총 당기순이익이 아니므로 fullmatch로 걸러져야 한다.
    "당기순이익": [r"^(연결)?(총)?(당기|분기|반기)?순이익(\(손실\))?$", r"^(연결)?(당기|분기|반기)순손익$"],
}
STATEMENT_HINT = re.compile(
    r"연결\s*재무\s*제표|요약\s*재무\s*정보|요약\s*연결\s*재무\s*정보"
    r"|연결\s*재무상태표|연결\s*(포괄)?손익계산서"
)
# 재무제표가 아닌 섹션. 캡션에 '연결재무제표' 같은 말이 섞여 들어오는 표를 막는다.
# '기타 재무에 관한 사항'은 'III. 재무에 관한 사항' 아래에 있지만 본 재무제표가 아니다
# (대손충당금·재고자산·공정가치, 그리고 소급적용 조정내역 같은 부속 표가 들어간다).
NON_FINANCIAL_SECTION = re.compile(
    r"주주에\s*관한|주식의\s*총수|임원|직원|계열회사|감사(인|위원)|이해관계자|대주주|배당에\s*관한"
    r"|기타\s*재무에\s*관한"
)

# 재작성·소급적용 조정 표. 열이 '소급적용전 | 조정 | 소급적용후'라서 첫 숫자를 집으면
# **재작성 전 값**이 들어간다. 게다가 비교 기간이 그 보고서의 당기가 아닐 수 있다.
# 실제 사례: 현대건설 20260515002899_00_t0552 캡션
#   '- 2025년 1월 1일에서 2025년 12월 31일까지 연결포괄손익계산서 조정내역'
# 에서 2025년 연간 소급적용전 당기순이익 559,068(백만원)을 2026년 1분기 값으로 집었다.
ADJUSTMENT_TABLE = re.compile(r"조정\s*내역|소급\s*적용|재작성|수정\s*전후")

# [기재정정] 공시의 **"정정 전 | 정정 후" 비교표**. 열이 정정 전·후로 나뉘어 있어
# 계정명 오른쪽 첫 숫자를 집으면 **정정 전 값**이 들어온다. 비교 기간도 그 보고서의
# 당기가 아닐 수 있다.
#   실제 사례: 두산에너빌리티 20240327001230 [기재정정]사업보고서(2018.12)의
#   당기순이익으로 −109,688,000,000(정정 전 2017년 값)이 들어갔다.
#   정답은 정정 후 2018년 연결당기순이익 −430,071,231,297이다 (기열·혁진 2026-11-19).
# **"정정 후" 열을 골라 쓰지 않는다** — 열 머리글 표기와 열 수가 공시마다 달라서
# 잘못 고르면 조용히 정정 전 값이 들어온다. 본 재무제표가 같은 공시에 있으므로
# 비교표를 쓸 이유가 없다 (ADR-019).
#
# `정정신고`·`정정공시`처럼 **표가 아니라 공시 자체를 가리키는 말은 걸지 않는다** —
# 걸면 기재정정 공시의 본 재무제표까지 통째로 빠진다. 그래서 '전/후' 짝과
# '정정사항·정정내용'만 본다.
CORRECTION_TABLE = re.compile(
    r"(?:정정|변경|수정)\s*(?:전|후)(?:\s|$|[^\w가-힣]|내용|금액|사항)"
    r"|정정\s*(?:사항|내용|내역)"
    r"|이전\s*보고\s*금액|정정\s*금액|오류\s*수정")


def is_correction_table(t: dict) -> bool:
    """[기재정정]·오류수정 비교표인가 — 캡션·섹션 경로·**머리행**을 본다.

    머리행까지 보는 이유: 캡션에 아무 표시가 없고 열 머리글만 비교 열인 표가 있다.
      실제 사례: 삼성물산 20241220000371_00_t0266. 캡션은
      `(2) 오류수정의 영향을 받는 재무제표1) 연결재무상태표`이고, 열이
      `이전 보고금액 | 정정금액 | 재작성 금액`이다. 첫 숫자를 집으면 **정정 전 값**이다.
      (이 표는 '주석' 섹션이라 지금도 걸러지지만, 캡션·섹션에 기대지 않고 **표 자체로**
      막아 둔다.)

    `ADJUSTMENT_TABLE`(소급적용·재작성·조정내역)도 머리행에서 같이 본다 — 지금까지는
    캡션만 봤다.
    """
    cells = t.get("cells") or []
    hdr = int(t.get("header_rows") or 1)
    head = " ".join(str(c) for row in cells[:max(1, hdr)] for c in (row or []))
    for text in (t.get("caption") or "", t.get("section_path") or "", head):
        if CORRECTION_TABLE.search(text):
            return True
    return bool(ADJUSTMENT_TABLE.search(head))

# 각주로 시작하는 캡션 — 기준(연결/별도) 판정에 쓰지 않는다.
# '*', '※' 등으로 시작하거나 '상기'(= 위에 있는 표를 가리키는 말)를 포함하면 각주로 본다.
FOOTNOTE_CAPTION = re.compile(r"^\s*(?:[*＊※†‡]|주\s*\d*\))|상기")

# 표 제목으로 볼 수 있는 길이의 상한. 이보다 길면 제목이 아니라 문장으로 본다.
# 실제 제목은 '가. 요약 연결재무정보'(11자)·'2-1. 연결 재무상태표'(13자) 수준이다.
CAPTION_TITLE_MAX = 60

# '(단위 : 백만원)'처럼 단위만 적은 줄. 제목이 아니므로 제목을 고를 때 건너뛴다.
UNIT_NOTE_LINE = re.compile(r"^[(\[【]?\s*단위\s*[:：]")


def caption_title(caption: str) -> str:
    """캡션에서 **표 제목**만 남긴다.

    캡션에는 앞 표의 각주 본문이 함께 끌려 들어오는 일이 있다. 이때 진짜 제목은
    줄바꿈 뒤 **마지막 줄**이다 — 표에 가장 가까운 줄이기 때문이다.

    실제 사례 1: 효성중공업 20230308000776_00_t0063(별도 요약재무정보)의 캡션이
      '익은 연결재무제표상 지배기업 소유주지분 기준 당기순이익을 ...
       (2) 요약재무정보(별도재무제표 기준)'
    였다. 전체를 보면 '연결'과 '별도'가 다 들어 있어 '혼재'로 판정됐고, 연결 표에
    없던 영업이익이 이 별도 표에서 채워졌다. 마지막 줄만 보면 '별도'로 바르게 잡힌다.

    단, **단위 표기 줄은 제목이 아니다.** 아주 흔한 양식이라 이걸 빼지 않으면
    제목을 통째로 잃는다.
    실제 사례 2: LIG디펜스앤에어로스페이스 20230515000336_00_t0048의 캡션이
      '가. 요약연결재무정보
       (단위 : 백만원)'
    인데 마지막 줄만 쓰면 '연결' 신호가 사라져 '불명'이 되고, 짝이 되는 별도 표도
    같이 '불명'이 되어 걸러지지 않는다. 그 바람에 단위가 잘못 붙은 본 재무제표 표가
    뽑혀 값이 10⁶배로 튀었다.

    마지막 줄도 제목이라 보기 힘들게 길면(= 문장이면) 기준 판정에 쓰지 않는다.
    """
    lines = [x.strip() for x in (caption or "").split("\n") if x.strip()]
    lines = [x for x in lines if not UNIT_NOTE_LINE.match(x)]
    if not lines:
        return ""
    title = lines[-1]
    return "" if len(title) > CAPTION_TITLE_MAX else title


def norm_label(s: str) -> str:
    s = re.sub(r"^\s*(?:(?:[ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩ]+|[IVX]+|\d+|[가나다라마바사아자차카타파하])[\.\)]|\((?:\d+|[가나다라마바사아자차카타파하])\))\s*", "", s or "")
    s = re.sub(r"\s+", "", s)
    s = re.sub(r"\(주\d*\)|\(주석\d*\)|\[.*?\]", "", s)
    return s


# 계정명 안에 괄호로 끼워 넣은 기간·손실 표기. '당(분)기순이익'은 '당기순이익 또는
# 분기순이익'을 한 줄에 쓴 것이다. 괄호를 떼면 '당기순이익'이 되어 제대로 매칭된다.
# 실제 사례: 현대건설 20260515002899_00_t0045의 '당(분)기순이익'이 매칭에 실패해,
# 대신 '기타 재무에 관한 사항'의 조정내역 표 값이 들어갔다.
# **괄호 안을 아무거나 떼면 안 된다** — '당기순이익(지배)'를 떼면 총 순이익으로 오인한다.
# 그래서 기간·손익 표기만 화이트리스트로 떼낸다.
#   '영업이익(영업손실)'처럼 반대쪽 부호 표기를 괄호에 적는 경우도 포함한다
#   (한화에어로스페이스 20260814003198_00_t0092).
PERIOD_PAREN = re.compile(
    r"\((?:당|전|분|반|기|당기|전기|분기|반기|누적|손실|손익|이익"
    r"|영업손실|영업손익|당기순손실|분기순손실|반기순손실|순손실)\)")


def match_account(label: str) -> str | None:
    lab = norm_label(label)
    for cand in (lab, PERIOD_PAREN.sub("", lab)):
        for acc, pats in ACCOUNTS.items():
            if any(re.fullmatch(p, cand) for p in pats):
                return acc
    return None


def statement_basis(section_path: str, caption: str) -> str:
    """표가 연결 기준인지 별도 기준인지 판정한다.

    표 바로 위 제목(caption)이 섹션 경로보다 그 표에 가깝다. 그래서 caption을 먼저 본다.
    단, 각주는 caption으로 쓰지 않는다 (아래 FOOTNOTE_CAPTION 참고).
    """
    # 표 바로 위에 붙은 각주가 caption으로 잡히는 일이 있다. 각주는 그 표가 아니라
    # 앞의 다른 표를 설명하는 문장이라 기준 판정에 쓰면 안 된다.
    #   POSCO홀딩스 별도 요약재무정보 표 위에 '* 상기 연결에 포함된 회사수...' 각주가
    #   붙어서 별도 표를 연결로 오판했다 (2026-11-12 재파싱에서 확인).
    # caption을 버리면 섹션 경로로 판정하거나 '요약재무정보' 양식 규칙이 받는다.
    caption = caption_title(caption)
    if FOOTNOTE_CAPTION.search(caption):
        caption = ""
    cap = caption.replace(" ", "")
    # 사업보고서 'III. 재무에 관한 사항 > 1. 요약재무정보'는 양식이 정해져 있다.
    #   가. 요약 연결재무정보  → 연결
    #   나. 요약 재무정보      → 별도 ('별도'라는 말을 쓰지 않는다)
    # 이 규칙이 없으면 '나.' 표를 연결로 오인해 별도 값이 들어온다(삼성물산·카카오 사례).
    if re.search(r"요약재무정보", cap) and "연결" not in cap:
        return "별도"
    for text in (caption, section_path):
        if not text:
            continue
        sep = ("별도" in text) or ("개별" in text)
        con = "연결" in text
        if sep and not con:
            return "별도"
        if con and not sep:
            return "연결"
        if sep and con:
            return "혼재"
    return "불명"


def has_account_row(t: dict) -> bool:
    """표에 우리가 찾는 계정 행이 하나라도 있는지 본다 (= 재무제표 표인가)."""
    for row in t.get("cells", [])[t.get("header_rows", 1):]:
        if row and any(match_account(row[i]) for i in range(min(2, len(row)))):
            return True
    return False


def first_period_value(cells: list) -> float | None:
    """계정명 오른쪽 첫 **당기** 값을 찾는다. 읽을 수 없으면 None (다음 열로 넘어가지 않는다).

    표의 열 순서는 당기 → 전기 → 전전기다. 그래서 계정명 다음의 **첫 숫자 칸**이
    당기 값이다. 그 칸을 못 읽었다고 다음 칸을 쓰면 **전기 값이 당기 값으로 들어간다.**

    실제 사례: 대한항공 20250814004301 요약연결재무정보의 자본총계 행이
      ['자본총계', '11,531,36', '10,963,192', '9,815,208']
    인데 첫 칸이 원문 오타로 잘려 있다(`comma_groups_ok` 참고). 첫 칸을 버리고
    다음 칸을 쓰면 전기(2024년 12월말) 10,963,192가 당기 값이 된다.

    빈 칸은 건너뛴다 — 병합 셀을 펼치면서 생긴 빈 칸이나 구분용 칸이 섞인다.
    숫자가 들어 있는데 읽히지 않는 칸은 **거기서 멈춘다.**
    """
    for c in cells:
        v = to_number(c)
        if v is not None:
            return v
        if re.search(r"\d", str(c or "")):   # 숫자가 있는데 못 읽었다 = 깨진 칸 → 포기
            return None
    return None


def extract_key_figures(tables: list[dict]) -> dict:
    """연결재무제표·요약재무정보 표에서 주요 계정의 첫 번째 숫자(당기)를 찾는다.

    연결 기준 표를 먼저 고르고, **고른 기준의 표에서만** 값을 뽑는다.
    예전에는 표를 순서대로 훑으며 비어 있는 계정을 다음 표에서 채웠다. 그래서
    '가. 요약 연결재무정보'의 순이익 행 이름('연결당기순이익')이 매칭에 실패하면
    바로 뒤 '나. 요약 재무정보'(별도, 제목에 '별도'라는 말이 없다)의 값이 들어갔다.
    당기순이익 불일치 89건 중 46건이 이 경로였다(2026-11-12 확인).
    """
    kept: list[tuple[str, dict]] = []
    for t in tables:
        sp, cap = t.get("section_path", ""), t.get("caption", "")
        if "주석" in f"{sp} {cap}" or NON_FINANCIAL_SECTION.search(sp):
            continue
        if ADJUSTMENT_TABLE.search(cap):     # 소급적용 조정내역 표 — 첫 숫자가 재작성 전 값이다
            continue
        if is_correction_table(t):           # [기재정정] 정정 전/후 비교표 (ADR-019)
            continue
        # 재무제표 표인지는 섹션 경로로 판단한다. 캡션만 걸릴 때는 섹션이
        # '재무에 관한 사항'일 때만 인정한다 — 주주 섹션의 표가 통과하던 문제를 막는다.
        in_fin_section = "재무에관한사항" in sp.replace(" ", "")
        if not (STATEMENT_HINT.search(sp) or (STATEMENT_HINT.search(cap) and in_fin_section)):
            continue
        basis = statement_basis(sp, cap)
        if basis == "별도":
            continue
        kept.append((basis, t))
    # 같은 섹션에 '연결' 표가 있으면, 그 섹션의 '불명' 표는 짝이 되는 별도 표로 본다.
    # DART 양식이 '가. 요약 연결재무정보' / '나. 요약 재무정보(=별도)'로 나란히 쓰기 때문이다.
    # 연결 짝이 없는 '불명' 표는 그 자체가 연결 기준인 경우가 많아 살려 둔다.
    #
    # **짝으로 세는 '연결' 표는 계정 행이 실제로 있는 표만이다.** 같은 섹션에 있는
    # 비재무 표가 제목에 '연결'을 달고 있으면 짝 규칙이 오염된다.
    #   포스코퓨처엠 20240315000859: '1. 요약재무정보' 섹션의
    #   '나. 연결재무제표의 연결에 포함된 회사'(= 종속회사 목록)가 연결로 판정돼,
    #   정작 수치가 든 '불명' 표(t0059, 캡션이 '(단위 : 원)'뿐)가 전량 탈락했다.
    sections_with_con = {t.get("section_path", "") for b, t in kept
                         if b == "연결" and has_account_row(t)}
    chosen = [t for b, t in kept
              if b != "불명" or t.get("section_path", "") not in sections_with_con]
    chosen.sort(key=lambda x: 0 if statement_basis(x.get("section_path", ""), x.get("caption", "")) == "연결" else 1)
    found: dict[str, tuple[float, str]] = {}
    for t in chosen:
        mult = t.get("unit_mult")
        if not mult:        # 단위를 못 읽은 표는 값을 쓰지 않는다 (배수를 모르면 자릿수가 틀린다)
            continue
        for row in t["cells"][t["header_rows"]:]:
            if not row:
                continue
            li, acc = next(((i, match_account(row[i])) for i in range(min(2, len(row))) if match_account(row[i])), (0, None))
            if not acc or acc in found:
                continue
            v = first_period_value(row[li + 1:])
            if v is not None:
                found[acc] = (v * mult, t["table_id"])
    return found


# API 쪽 계정은 **계정명이 아니라 account_id로 고른다** (ADR-019).
# 계산 모듈(`src/analysis/risk_metrics.py`)이 쓰는 기준을 그대로 가져온다 — 기준이
# 두 곳에 갈라지면 "검증은 통과했는데 지표는 다른 값"이 된다. 자세한 이유는
# `risk_metrics.NET_INCOME_IDS` 위의 주석과 ADR-019.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "analysis"))
from risk_metrics import ACCOUNTS as RM_ACCOUNTS         # noqa: E402
from risk_metrics import pick_account_rows               # noqa: E402

# 검증에서 보는 계정 6개 → risk_metrics의 표준 이름
API_ACCOUNT_OF = {"자산총계": "total_assets", "부채총계": "total_liabilities",
                  "자본총계": "total_equity", "매출액": "revenue",
                  "영업이익": "op_income", "당기순이익": "net_income"}
API_SPEC = {ko: next((a for a in RM_ACCOUNTS if a[0] == std))
            for ko, std in API_ACCOUNT_OF.items()}


PERIOD = re.compile(r"\((\d{4})\.(\d{2})\)")


def reprt_code_for(report_nm: str):
    """'사업보고서 (2025.12)' → (2025, '11011'). 12월 결산 기준."""
    m = PERIOD.search(report_nm or "")
    if not m:
        return None, None
    y, mo = int(m.group(1)), int(m.group(2))
    base = re.sub(r"^(\[[^\]]+\]\s*)+", "", report_nm).strip()
    for prefix, month, code in (("사업보고서", 12, "11011"), ("반기보고서", 6, "11012"),
                                ("분기보고서", 3, "11013"), ("분기보고서", 9, "11014")):
        if base.startswith(prefix) and mo == month:
            return y, code
    return None, None


def stage_validate(data: Path, a):
    out = data / "parsed"
    fin_p = data / "meta" / "financials_api.csv"
    if not fin_p.exists():
        raise SystemExit("meta/financials_api.csv가 없어요. dart_collect.py fin 단계를 먼저 실행하세요.")
    fin = pd.read_csv(fin_p, dtype=str, encoding=CSV_ENC).fillna("")
    fin = fin[fin["fs_div"] == "CFS"]
    fin["acc_nm"] = fin["account_nm"].str.replace(r"\s", "", regex=True)
    idx = pd.read_csv(out / "docs_index.csv", dtype=str, encoding=CSV_ENC).fillna("")
    meta = {r["rcept_no"]: r for r in idx.to_dict("records")}
    targets = set(idx.loc[idx["category"].isin(["사업보고서", "반기보고서", "분기보고서"]), "rcept_no"])
    by_doc: dict[str, list[dict]] = {}
    with open(out / "tables.jsonl", encoding="utf-8") as f:
        for line in f:
            t = json.loads(line)
            if t["rcept_no"] in targets:
                by_doc.setdefault(t["rcept_no"], []).append(t)
    rows = []
    for rno in sorted(targets):
        figs = extract_key_figures(by_doc.get(rno, []))
        api = fin[fin["rcept_no"] == rno]
        basis, api_rno = "같은공시", rno
        if api.empty:        # 정정 등으로 접수번호가 다르면 사업연도·보고서코드로 찾기
            m = meta.get(rno, {})
            y, code = reprt_code_for(m.get("report_nm", ""))
            if y:
                api = fin[(fin["corp_code"] == m.get("corp_code")) & (fin["bsns_year"] == str(y)) & (fin["reprt_code"] == code)]
            # 대체 조회로 찾았다면 **다른 공시의 수치**와 비교하는 것이다.
            # API는 한 사업연도·보고서에 대해 마지막 정정 수치만 주므로, 원문 표(공시 시점)와
            # 재작성본(정정 시점)을 비교하게 된다. 값이 달라도 파서 잘못이 아니다.
            # 예: 고려아연 20230309000731(2023-03 공시)의 API 상대는 20260813001663(2026-08 정정).
            #     양쪽 모두 자산=부채+자본이 성립했다 — 시점이 다른 두 재무상태표다.
            basis = "정정비교" if not api.empty else "api없음"
            api_rno = "|".join(sorted(api["rcept_no"].unique())) if not api.empty else ""
        for acc, (_, sj, ids, pats) in API_SPEC.items():
            cand = pick_account_rows(api, sj, ids, pats)
            api_vals = []
            for col in ("thstrm_amount", "thstrm_add_amount"):
                if col in cand:
                    api_vals += [to_number(v) for v in cand[col] if to_number(v) is not None]
            api_vals = sorted(set(api_vals), key=api_vals.index)   # 같은 값이 여러 행에 있다
            parsed = figs.get(acc)
            if parsed is None and not api_vals:
                continue
            status = "api_없음" if not api_vals else "파싱_없음" if parsed is None else "불일치"
            if parsed is not None and api_vals:
                tol = max(abs(parsed[0]) * 0.001, 1e6)    # 0.1% 또는 100만원(단위 반올림 고려)
                if any(abs(parsed[0] - v) <= tol for v in api_vals):
                    status = "일치"
            rows.append({"rcept_no": rno, "account": acc, "parsed_value": parsed[0] if parsed else None,
                         "api_values": "|".join(f"{v:.0f}" for v in api_vals), "status": status,
                         "table_id": parsed[1] if parsed else "",
                         "대조기준": basis, "api_rcept_no": api_rno})
    res = pd.DataFrame(rows)
    if res.empty:
        print("[validate] 대조할 데이터가 없어요.")
        return
    res = res.merge(idx[["rcept_no", "corp_name", "report_nm"]], on="rcept_no", how="left")
    res.to_csv(out / "validation.csv", index=False, encoding=CSV_ENC)
    both = res[res["status"].isin(["일치", "불일치"])]
    rate = (both["status"] == "일치").mean() if len(both) else float("nan")
    print(f"[validate] 대조 {len(res):,}건 → 일치율 {rate:.1%} (양쪽 값이 다 있는 {len(both):,}건 기준)")
    print(res.pivot_table(index="account", columns="status", values="rcept_no", aggfunc="count", fill_value=0).to_string())
    # 같은 공시끼리 비교한 것과 정정 재작성본과 비교한 것을 나눠서 본다.
    # 둘을 섞으면 파서 정확도와 재작성 효과가 한 숫자에 뒤섞인다.
    # **한쪽만 분모에서 빼면 안 된다** — 정정비교 중에도 값이 맞는 건이 훨씬 많다.
    if "대조기준" in both:
        print()
        for b, grp in both.groupby("대조기준"):
            r = (grp["status"] == "일치").mean()
            lab = {"같은공시": "같은 공시끼리 비교 (= 파서 정확도)",
                   "정정비교": "정정 재작성본과 비교 (값이 달라도 파서 잘못 아님)"}.get(b, b)
            print(f"  {lab}: {len(grp):,}건 중 {int((grp['status']=='일치').sum()):,}건 일치 → {r:.1%}")
    print("           상세: parsed/validation.csv  (불일치·파싱_없음 건부터 inspect로 확인)")


# --------------------------------------------------------------------------
# 단계: inspect
# --------------------------------------------------------------------------
def stage_inspect(data: Path, a):
    if not a.rcept:
        raise SystemExit("--rcept 접수번호를 지정하세요.")
    hits = list((data / "raw" / "docs").glob(f"*/{a.rcept}.zip"))
    if not hits:
        raise SystemExit(f"{a.rcept}.zip을 찾지 못했어요.")
    res = parse_zip(hits[0], a.rcept)
    print(f"상태: {res['status']} {res['error']}")
    for f in res["files"]:
        print(f"- 파일 {f}")
    print("\n[섹션 구조]")
    for s in res["sections"][: a.max_items]:
        print(f"{'  ' * max(s['level'] - 1, 0)}{s['title'] or '(제목 없음)'}  ({len(s['text']):,}자)")
    print(f"\n[표] 총 {len(res['tables'])}개 중 앞 {min(a.max_tables, len(res['tables']))}개")
    for t in res["tables"][: a.max_tables]:
        print(f"\n# {t['table_id']} | {t['section_path']} | 캡션: {t['caption'][:40]} | 단위: {t['unit'] or '-'}")
        print(grid_to_markdown(t["cells"], t["header_rows"], max_rows=6))
    figs = extract_key_figures(res["tables"])
    if figs:
        print("\n[주요 재무 수치 추출 결과]")
        for k, (v, tid) in figs.items():
            print(f"  {k}: {v:,.0f}원  ({tid})")


# --------------------------------------------------------------------------
def main(argv=None):
    ap = argparse.ArgumentParser(description="DArt-B 공시 원문 파서")
    ap.add_argument("stage", choices=["parse", "validate", "inspect", "all"])
    ap.add_argument("--data", default=os.environ.get("DARTB_DATA", "./dart_data"),
                    help="dart_collect.py 저장 폴더 (기본: 환경변수 DARTB_DATA, 없으면 ./dart_data)")
    ap.add_argument("--category", nargs="*", help="특정 유형만 (예: 사업보고서 공급계약)")
    ap.add_argument("--corp", nargs="*", help="특정 기업만 (corp_code 또는 종목코드)")
    ap.add_argument("--limit", type=int, help="시험용: N건만 파싱")
    ap.add_argument("--workers", type=int, default=1, help="병렬 프로세스 수 (예: 4)")
    ap.add_argument("--redo", action="store_true", help="기존 파싱 결과를 지우고 처음부터")
    ap.add_argument("--rcept", help="inspect할 접수번호")
    ap.add_argument("--max-items", type=int, default=80)
    ap.add_argument("--max-tables", type=int, default=5)
    a = ap.parse_args(argv)
    data = Path(a.data)
    if a.stage in ("parse", "all"):
        stage_parse(data, a)
    if a.stage in ("validate", "all"):
        stage_validate(data, a)
    if a.stage == "inspect":
        stage_inspect(data, a)


# ===== 청크 정책 v3 (DArtB, 2026-11-07) — 표 청크 과생성 수정. 위의 make_chunks 를 대체함 =====
CHUNK_POLICY = "v3"
TABLE_CHUNK_CHARS_V3 = 2000      # 표 청크 목표 글자 수 (30행 대신)
TABLE_HEADER_MAX_V3 = 300        # 반복 헤더 최대 글자 수
TABLE_CELL_MAX_V3 = 200          # 표 칸 하나 최대 글자 수
TABLE_LABEL_MAX_V3 = 200


def _v3_cut(s, n):
    s = (s or "").replace("|", "/").replace("\n", " ")
    return s if len(s) <= n else s[: n - 1] + "…"


def _v3_row(row):
    line = "| " + " | ".join(_v3_cut(x, TABLE_CELL_MAX_V3) for x in row) + " |"
    lim = TABLE_CHUNK_CHARS_V3 * 2
    return line if len(line) <= lim else line[: lim - 1] + "…"


def _v3_header(grid, hdr):
    """(헤더 두 줄, 본문 시작 행). 헤더가 길면 첫 행만 쓰고 나머지 헤더 행은 본문으로 돌림."""
    width = len(grid[0]) if grid else 0
    sep = "|" + "---|" * min(width, 60)
    for use in ([hdr] if hdr else []) + ([1] if hdr > 1 else []):
        head = []
        for ci in range(width):
            parts = []
            for r in range(use):
                v = grid[r][ci]
                if v and (not parts or parts[-1] != v):
                    parts.append(v)
            head.append(_v3_cut(" / ".join(parts), TABLE_CELL_MAX_V3))
        line = "| " + " | ".join(head) + " |"
        if len(line) <= TABLE_HEADER_MAX_V3:
            return line + "\n" + sep, use
    line = "| " + " | ".join(f"열{i + 1}" for i in range(width)) + " |"
    return _v3_cut(line, TABLE_HEADER_MAX_V3) + "\n" + sep, 0


def _v3_table_texts(t):
    grid = t.get("cells") or []
    if not grid:
        return []
    label = _v3_cut(_table_label(t), TABLE_LABEL_MAX_V3)
    head, start = _v3_header(grid, t.get("header_rows") or 0)
    base = len(label) + len(head) + 2
    out, buf, size = [], [], 0
    for row in grid[start:]:
        if not any((x or "").strip() for x in row):
            continue
        line = _v3_row(row)
        if buf and base + size + len(line) + 1 > TABLE_CHUNK_CHARS_V3:
            out.append(label + "\n" + head + "\n" + "\n".join(buf))
            buf, size = [], 0
        buf.append(line)
        size += len(line) + 1
    if buf or not out:
        out.append(label + "\n" + head + ("\n" + "\n".join(buf) if buf else ""))
    return out


def make_chunks(meta: dict, sections: list[dict], tables: list[dict]) -> list[dict]:
    rno = meta["rcept_no"]
    by_id = {t["table_id"]: t for t in tables}
    chunks, seen = [], set()

    def add(c):
        if c["text"] in seen:
            return
        seen.add(c["text"])
        chunks.append(c)

    for s in sections:
        def repl(m):
            t = by_id.get(m.group(1))
            if t is None or not _is_small(t):
                return ""
            return "\n" + "\n".join(_v3_table_texts(t)) + "\n"
        text = re.sub(r"\[\[TABLE ([^\]]+)\]\]", repl, s["text"]).strip()
        if len(text) < 5:
            continue
        for piece in _split_text(text):
            add({"kind": "text", "section_path": s["path"], "text": piece})
    for t in tables:
        if _is_small(t):
            continue
        if SKIP_LARGE_ATTACHMENT_TABLES and not t["file"].startswith(rno + "."):
            continue
        for piece in _v3_table_texts(t):
            add({"kind": "table", "section_path": t["section_path"], "table_id": t["table_id"], "text": piece})
    return [{"chunk_id": f"{rno}_c{i:05d}", "rcept_no": rno, **c} for i, c in enumerate(chunks)]
# ===== 청크 정책 v3 끝 =====


if __name__ == "__main__":
    main()
