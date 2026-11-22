#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
DArt-B 학술제 공시 데이터 수집기 (OpenDART)

범위 (기본값)
  - 기업: 기준일 종가 기준 코스피 시가총액 상위 50개 비금융 기업 (보통주)
  - 기간: 2023-01-01 ~ 2026-10-31
  - 공시: 정기공시 + 선별 수시공시 + 지분공시(대량보유·최대주주 변동)

단계 (각 단계는 중단 후 다시 실행해도 이어서 진행됨)
  universe  : 시총 상위 기업 선정 (우선주 제거, 금융업 제외)
  filings   : 기업별 공시 목록(메타데이터) 전체 수집 + 수집 대상 분류
  docs      : 수집 대상 공시 원문 ZIP 다운로드
  fin       : 재무제표 API (파싱 결과 검증용 정답지)
  major     : 대량보유 상황보고 API
  summary   : 건수·용량 요약, manifest 작성
  all       : 위 단계를 순서대로 전부 실행

사용 예
  set DART_API_KEY=발급받은키            (PowerShell: $env:DART_API_KEY="발급받은키")
  python dart_collect.py all --out "G:/내 드라이브/DArtB_공시데이터"
  python dart_collect.py all --limit-corps 2      # 처음엔 2개 기업으로 시험
"""
from __future__ import annotations

import argparse
import io
import json
import os
import re
import sys
import time
import zipfile
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path

import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

DART = "https://opendart.fss.or.kr/api"
LISTING_CACHE_URL = (
    "https://raw.githubusercontent.com/FinanceData/fdr_krx_data_cache/"
    "refs/heads/master/data/listing/krx/{date}.csv"
)
DAILY_LIMIT = 20000          # OpenDART 키당 일일 호출 한도
CSV_ENC = "utf-8-sig"        # 엑셀에서 한글 안 깨지게

# --------------------------------------------------------------------------
# 공시 분류 규칙  (공시명에서 공백·가운뎃점을 지운 뒤 정규식으로 판별)
# --------------------------------------------------------------------------
CATEGORY_RULES: list[tuple[str, str, str]] = [
    # (그룹, 카테고리, 정규식)
    ("정기", "사업보고서", r"^사업보고서"),
    ("정기", "반기보고서", r"^반기보고서"),
    ("정기", "분기보고서", r"^분기보고서"),
    ("수시", "공급계약", r"단일판매공급계약"),
    ("수시", "시설투자", r"신규시설투자"),
    ("수시", "증자감자", r"(유상|무상|유무상)증자결정|감자결정"),
    ("수시", "사채발행", r"(전환사채권|신주인수권부사채권|교환사채권|조건부자본증권).*발행결정"),
    ("수시", "자기주식", r"자기주식(취득|처분)|자기주식.*신탁계약|주식소각결정"),
    ("수시", "배당", r"현금현물배당결정|현금배당결정|중간배당|분기배당"),
    ("수시", "타법인주식", r"타법인주식및출자증권(취득|처분)결정"),
    ("수시", "유형자산", r"유형자산(취득|처분)결정"),
    ("수시", "합병분할", r"회사(분할합병|합병|분할)결정|주식교환|주식이전결정|영업(양수|양도)결정"),
    ("수시", "실적", r"영업\(잠정\)실적|매출액또는손익구조"),
    ("수시", "소송", r"소송등의(제기|판결|결정)"),
    ("지분", "대량보유", r"주식등의대량보유상황보고서"),
    ("지분", "최대주주변동", r"최대주주등소유주식변동|최대주주변경"),
]
# 명시적으로 제외 (건수만 많고 질의 가치 낮음)
EXCLUDE_RULES = [r"임원주요주주특정증권등소유상황보고서", r"기업설명회", r"증권신고서", r"투자설명서"]

FIN_NAME_HINT = re.compile(r"금융|은행|보험|증권|카드|캐피탈|생명|화재|손해|지주")
DOTS = re.compile(r"[\sㆍ·•・‧∙]")
TAGS = re.compile(r"^((?:\[[^\]]+\]\s*)+)")
PERIOD = re.compile(r"\((\d{4})\.(\d{2})\)")


def normalize_name(name: str) -> tuple[str, list[str]]:
    """공시명 → (접두 태그 제거·정규화된 이름, 태그 목록)"""
    name = (name or "").strip()
    tags: list[str] = []
    m = TAGS.match(name)
    if m:
        tags = re.findall(r"\[([^\]]+)\]", m.group(1))
        name = name[m.end():]
    return DOTS.sub("", name), tags


def classify_filing(report_nm: str) -> dict:
    base, tags = normalize_name(report_nm)
    out = {
        "base_name": base,
        "tags": "|".join(tags),
        "is_correction": any("정정" in t for t in tags),
        "group": "기타",
        "category": "",
        "selected": False,
    }
    if any(re.search(p, base) for p in EXCLUDE_RULES):
        out["group"] = "제외"
        return out
    for group, cat, pat in CATEGORY_RULES:
        if re.search(pat, base):
            out.update(group=group, category=cat, selected=True)
            break
    return out


def parse_rm(rm: str) -> dict:
    """list.json 의 비고(rm) 플래그 해석"""
    rm = rm or ""
    return {
        "later_corrected": "정" in rm,   # 제출 후 정정공시가 있음
        "withdrawn": "철" in rm,         # 철회(간주)됨
        "consolidated": "연" in rm,      # 연결부분 포함
    }


FIN_HOLDING_CODES = ["055550", "105560", "086790", "316140", "138040", "071050", "175330", "138930", "139130"]
FIN_WORDS = re.compile(r"금융|은행|보험|증권|카드|캐피탈|생명|화재|손해")


def classify_industry(induty_code: str, corp_name: str, stock_code: str = "") -> tuple[str, str]:
    """KSIC 업종코드로 금융업(64~66) 제외. 비금융지주(64992)는 포함하되,
    DART에 64992로 등록된 금융지주(신한·KB 등)는 종목코드 목록과 이름 규칙으로 제외 (ADR-006)."""
    c = (induty_code or "").strip()
    name = corp_name or ""
    if str(stock_code) in FIN_HOLDING_CODES:
        return "exclude", f"금융지주(종목코드 목록, DART 업종 {c})"
    if c.startswith("64992"):
        if FIN_WORDS.search(name):
            return "exclude", f"금융지주 추정(DART 64992 등록, 이름 기준) - 확인 필요"
        return "include", "비금융지주(64992)"
    if c.startswith("64991"):
        return "exclude", "금융지주(64991)"
    if c[:2] in ("64", "65", "66"):
        if len(c) < 5 and c.startswith("649"):
            if FIN_NAME_HINT.search(name):
                return "exclude", f"금융 추정(업종 {c}, 이름 기준) - 확인 필요"
            return "include", f"비금융지주 추정(업종 {c}) - 확인 필요"
        return "exclude", f"금융·보험업({c})"
    if not c:
        return "review", "업종코드 없음 - 확인 필요"
    return "include", ""


def reprt_code_for(report_nm: str, acc_mt: str = "12") -> tuple[int | None, str | None]:
    """정기보고서명 → (사업연도, 보고서코드). 12월 결산만 자동 처리."""
    base, _ = normalize_name(report_nm)
    m = PERIOD.search(report_nm or "")
    if not m or str(acc_mt).lstrip("0") != "12":
        return None, None
    year, month = int(m.group(1)), int(m.group(2))
    if base.startswith("사업보고서") and month == 12:
        return year, "11011"
    if base.startswith("반기보고서") and month == 6:
        return year, "11012"
    if base.startswith("분기보고서") and month == 3:
        return year, "11013"
    if base.startswith("분기보고서") and month == 9:
        return year, "11014"
    return None, None


# --------------------------------------------------------------------------
# HTTP 클라이언트
# --------------------------------------------------------------------------
class DartLimitReached(Exception):
    pass


class DartClient:
    def __init__(self, key: str, out: Path, sleep: float = 0.15, session=None):
        self.key = key
        self.sleep = sleep
        self.calls = 0
        self.counter_file = out / "logs" / f"api_calls_{datetime.now():%Y%m%d}.txt"
        self.counter_file.parent.mkdir(parents=True, exist_ok=True)
        if self.counter_file.exists():
            self.calls = int(self.counter_file.read_text() or 0)
        if session is None:
            session = requests.Session()
            retry = Retry(total=5, backoff_factor=1.5,
                          status_forcelist=(429, 500, 502, 503, 504),
                          allowed_methods=("GET",))
            session.mount("https://", HTTPAdapter(max_retries=retry))
            session.headers["User-Agent"] = "DArtB-academic-collector/1.0"
        self.s = session

    def redact(self, text: str) -> str:
        """에러 메시지·로그에 API 키가 찍히지 않게 가림"""
        return str(text).replace(self.key, "***") if self.key else str(text)

    def _tick(self):
        self.calls += 1
        self.counter_file.write_text(str(self.calls))
        if self.calls >= DAILY_LIMIT - 200:
            raise DartLimitReached(f"오늘 호출 {self.calls}회 - 일일 한도 근접. 내일 같은 명령으로 이어서 실행하세요.")
        time.sleep(self.sleep)

    def get_json(self, endpoint: str, **params) -> dict:
        params["crtfc_key"] = self.key
        r = self.s.get(f"{DART}/{endpoint}", params=params, timeout=30)
        self._tick()
        r.raise_for_status()
        j = r.json()
        if j.get("status") == "020":
            raise DartLimitReached("OpenDART 사용한도 초과(020). 내일 이어서 실행하세요.")
        if j.get("status") in ("010", "011", "012", "901"):
            raise SystemExit(f"API 키 문제({j.get('status')}): {j.get('message')}")
        return j

    def get_bytes(self, endpoint: str, **params) -> bytes:
        params["crtfc_key"] = self.key
        r = self.s.get(f"{DART}/{endpoint}", params=params, timeout=120)
        self._tick()
        r.raise_for_status()
        return r.content


def dart_error_of(content: bytes) -> tuple[str, str]:
    """ZIP 대신 온 에러 응답(XML/JSON)에서 상태코드 추출"""
    text = content[:2000].decode("utf-8", errors="ignore")
    st = re.search(r"<status>(\d+)</status>|\"status\"\s*:\s*\"(\d+)\"", text)
    msg = re.search(r"<message>(.*?)</message>|\"message\"\s*:\s*\"(.*?)\"", text)
    code = next((g for g in (st.groups() if st else ()) if g), "unknown")
    message = next((g for g in (msg.groups() if msg else ()) if g), text[:120])
    return code, message


# --------------------------------------------------------------------------
# 단계 1. universe
# --------------------------------------------------------------------------
def load_listing(base_date: str, listing_csv: str | None) -> pd.DataFrame:
    """기준일 전종목 시가총액. 기본: FinanceDataReader의 KRX 일자별 캐시(GitHub).
    대안: KRX 정보데이터시스템 [12001] 전종목 시세 CSV를 --listing-csv 로 지정."""
    if listing_csv:
        try:
            df = pd.read_csv(listing_csv, encoding="utf-8-sig", dtype=str)
        except UnicodeDecodeError:
            df = pd.read_csv(listing_csv, encoding="cp949", dtype=str)   # KRX 다운로드 CSV
        df = df.rename(columns={"종목코드": "Code", "종목명": "Name", "시장구분": "Market",
                                "소속부": "Dept", "시가총액": "Marcap"})
    else:
        d = datetime.strptime(base_date, "%Y%m%d").strftime("%Y-%m-%d")
        url = LISTING_CACHE_URL.format(date=d)
        try:
            df = pd.read_csv(url, index_col=0, dtype={"Code": str, "Dept": str})
        except Exception as e:
            raise SystemExit(
                f"{d} 시가총액 데이터를 못 받았어요 ({e}).\n"
                "- 기준일이 거래일인지(주말·휴일 아님), 장 마감 후 반나절 이상 지났는지 확인하세요.\n"
                "- 또는 KRX 정보데이터시스템 [12001] 전종목 시세 CSV를 받아 --listing-csv 로 지정하세요.")
    df["Code"] = df["Code"].astype(str).str.zfill(6)
    df["Marcap"] = pd.to_numeric(df["Marcap"].astype(str).str.replace(",", ""), errors="coerce")
    if "Dept" not in df.columns:
        df["Dept"] = ""
    df["Dept"] = df["Dept"].fillna("")
    return df


def load_corp_codes(client: DartClient, out: Path) -> pd.DataFrame:
    path = out / "meta" / "corp_codes.csv"
    if path.exists():
        return pd.read_csv(path, dtype=str, encoding=CSV_ENC).fillna("")
    raw = client.get_bytes("corpCode.xml")
    if raw[:2] != b"PK":
        code, msg = dart_error_of(raw)
        raise SystemExit(f"corpCode.xml 실패({code}): {msg}")
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        root = ET.fromstring(z.read(z.namelist()[0]))
    rows = [{k: (el.findtext(k) or "").strip() for k in ("corp_code", "corp_name", "stock_code", "modify_date")}
            for el in root.iter("list")]
    df = pd.DataFrame(rows)
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path, index=False, encoding=CSV_ENC)
    return df


def stage_universe(client: DartClient, out: Path, a) -> pd.DataFrame:
    listing = load_listing(a.base_date, a.listing_csv)
    listing = listing[listing["Market"].isin(a.markets)]
    listing = listing[~listing["Dept"].str.contains("SPAC")]
    listing = listing[~listing["Name"].str.contains(r"스팩|리츠$", regex=True)]
    listing = listing.sort_values("Marcap", ascending=False).head(a.pool)

    cc = load_corp_codes(client, out)
    cc = cc[cc["stock_code"] != ""].drop_duplicates("stock_code")
    m = listing.merge(cc[["stock_code", "corp_code"]], left_on="Code", right_on="stock_code", how="left")

    inc = set(a.include_codes or [])
    exc = set(a.exclude_codes or [])
    rows, kept = [], 0
    comp_dir = out / "raw" / "company"
    comp_dir.mkdir(parents=True, exist_ok=True)
    for rank, r in enumerate(m.itertuples(index=False), 1):
        row = {"mcap_rank": rank, "stock_code": r.Code, "name": r.Name, "market": r.Market,
               "marcap": r.Marcap, "corp_code": r.corp_code if isinstance(r.corp_code, str) else "",
               "induty_code": "", "acc_mt": "", "decision": "", "reason": ""}
        if not row["corp_code"]:
            row.update(decision="exclude", reason="우선주 또는 DART 고유번호 없음")
        elif kept >= a.n_corps and r.Code not in inc:
            row.update(decision="not_needed", reason=f"상위 {a.n_corps}개 확보 후 순위")
        else:
            cpath = comp_dir / f"{row['corp_code']}.json"
            if cpath.exists():
                comp = json.loads(cpath.read_text(encoding="utf-8"))
            else:
                comp = client.get_json("company.json", corp_code=row["corp_code"])
                cpath.write_text(json.dumps(comp, ensure_ascii=False), encoding="utf-8")
            row["induty_code"] = comp.get("induty_code", "")
            row["acc_mt"] = comp.get("acc_mt", "")
            dec, why = classify_industry(row["induty_code"], r.Name, r.Code)
            if r.Code in exc:
                dec, why = "exclude", "수동 제외(--exclude-codes)"
            if r.Code in inc:
                dec, why = "include", "수동 포함(--include-codes)"
            if dec == "review":
                dec = "exclude"
            row.update(decision=dec, reason=why)
            if dec == "include":
                kept += 1
        rows.append(row)

    cand = pd.DataFrame(rows)
    cand.to_csv(out / "meta" / "universe_candidates.csv", index=False, encoding=CSV_ENC)
    uni = cand[cand["decision"] == "include"].head(a.n_corps).copy()
    uni.insert(0, "no", range(1, len(uni) + 1))
    uni.to_csv(out / "meta" / "universe.csv", index=False, encoding=CSV_ENC)

    print(f"[universe] 기준일 {a.base_date} / 후보 {len(cand)}개 중 {len(uni)}개 선정")
    print(f"           금융업 등 제외: {(cand.decision == 'exclude').sum()}개 → meta/universe_candidates.csv 확인")
    chk = cand[cand["reason"].str.contains("확인 필요", na=False)]
    if len(chk):
        print("  ⚠ 업종 판정을 사람이 확인해야 하는 기업 (틀렸으면 --include-codes/--exclude-codes로 고정):")
        for r in chk.itertuples(index=False):
            print(f"     - {r.name}({r.stock_code}) → {r.decision}: {r.reason}")
    if (uni["acc_mt"].astype(str).str.lstrip("0") != "12").any():
        print("  ⚠ 12월 결산이 아닌 기업이 있어 재무 API는 건너뜀:",
              ", ".join(uni.loc[uni["acc_mt"].astype(str).str.lstrip("0") != "12", "name"]))
    if len(uni) < a.n_corps:
        print(f"  ⚠ {a.n_corps}개를 못 채웠어요. --pool 값을 늘려 다시 실행하세요.")
    return uni


def load_universe(out: Path, limit: int | None) -> pd.DataFrame:
    p = out / "meta" / "universe.csv"
    if not p.exists():
        raise SystemExit("universe.csv가 없어요. 먼저 universe 단계를 실행하세요.")
    uni = pd.read_csv(p, dtype=str, encoding=CSV_ENC).fillna("")
    return uni.head(limit) if limit else uni


# --------------------------------------------------------------------------
# 단계 2. filings
# --------------------------------------------------------------------------
def fetch_filings(client: DartClient, corp_code: str, bgn: str, end: str) -> list[dict]:
    items, page = [], 1
    while True:
        j = client.get_json("list.json", corp_code=corp_code, bgn_de=bgn, end_de=end,
                            last_reprt_at="N", page_no=page, page_count=100)
        if j.get("status") == "013":
            break
        if j.get("status") != "000":
            raise RuntimeError(f"list.json {corp_code} p{page}: {j.get('status')} {j.get('message')}")
        items += j.get("list", [])
        if page >= int(j.get("total_page", 1)):
            break
        page += 1
    return items


def stage_filings(client: DartClient, out: Path, a) -> pd.DataFrame:
    uni = load_universe(out, a.limit_corps)
    cache = out / "raw" / "filings"
    cache.mkdir(parents=True, exist_ok=True)

    # --filings-extra 20221201:20221231 — **공시 목록(메타)만** 추가로 받는다.
    #
    # 왜 별도 옵션인가: --start/--end를 바꿔 이 단계를 돌리면 filings_all.csv와
    # filings_selected.csv를 **그 기간 것으로 통째로 덮어쓴다**. 2022-12만 받으려다
    # 본 수집(2023-01~2026-10)을 날리게 된다. 그래서 원문 ZIP도 받지 않고
    # meta/filings_extra_<start>_<end>.csv에만 쓰고 끝낸다 (철칙 5).
    #
    # 쓰임: 2023년 초 사건의 ±2일 겹침 판정과, 정정공시의 원공시가 2022-12에 있는
    # 경우의 chain_root 연결. **분석 표본은 늘지 않는다**(수집 기간은 ADR-003 고정).
    spec = str(getattr(a, "filings_extra", "") or "").strip()
    if spec:
        bgn, _, end = spec.partition(":")
        if not (bgn.isdigit() and end.isdigit() and len(bgn) == 8 and len(end) == 8):
            raise SystemExit(f"--filings-extra 형식은 YYYYMMDD:YYYYMMDD 입니다 (받은 값: {spec})")
        rows = []
        for i, r in enumerate(uni.itertuples(index=False), 1):
            p = cache / f"{r.corp_code}_{bgn}_{end}.json"
            if p.exists():
                items = json.loads(p.read_text(encoding="utf-8"))
            else:
                items = fetch_filings(client, r.corp_code, bgn, end)
                p.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
            print(f"[filings-extra] {i:>2}/{len(uni)} {r.name}: {len(items)}건")
            rows += items
        dest = out / "meta" / f"filings_extra_{bgn}_{end}.csv"
        if rows:
            df = pd.DataFrame(rows).drop_duplicates("rcept_no")
            cls = df["report_nm"].apply(classify_filing).apply(pd.Series)
            df = pd.concat([df, cls], axis=1).sort_values(["corp_code", "rcept_dt", "rcept_no"])
            df.to_csv(dest, index=False, encoding=CSV_ENC)
            print(f"[filings-extra] 공시 {len(df):,}건 → meta/{dest.name} "
                  f"(원문 ZIP 없음 · filings_all.csv·filings_selected.csv는 그대로)")
        else:
            print("[filings-extra] 해당 기간 공시가 없습니다")
        return uni.iloc[0:0]

    frames = []
    for i, r in enumerate(uni.itertuples(index=False), 1):
        p = cache / f"{r.corp_code}_{a.start}_{a.end}.json"
        if p.exists():
            items = json.loads(p.read_text(encoding="utf-8"))
        else:
            items = fetch_filings(client, r.corp_code, a.start, a.end)
            p.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
        print(f"[filings] {i:>2}/{len(uni)} {r.name}: {len(items)}건")
        if items:
            frames.append(pd.DataFrame(items))
    if not frames:
        raise SystemExit("수집된 공시가 없어요.")
    df = pd.concat(frames, ignore_index=True).drop_duplicates("rcept_no")
    cls = df["report_nm"].apply(classify_filing).apply(pd.Series)
    rm = df["rm"].fillna("").apply(parse_rm).apply(pd.Series)
    df = pd.concat([df, cls, rm], axis=1)
    groups = set(a.groups)
    df["selected"] = df["selected"] & df["group"].isin(groups) & ~df["withdrawn"]
    df["rcept_dt"] = df["rcept_dt"].astype(str)
    df = df.sort_values(["corp_code", "rcept_dt", "rcept_no"])
    df.to_csv(out / "meta" / "filings_all.csv", index=False, encoding=CSV_ENC)
    sel = df[df["selected"]]
    sel.to_csv(out / "meta" / "filings_selected.csv", index=False, encoding=CSV_ENC)
    print(f"[filings] 전체 {len(df):,}건 중 수집 대상 {len(sel):,}건 (정정 {int(sel.is_correction.sum()):,}건 포함)")
    print(sel.groupby(["group", "category"]).size().to_string())
    return sel


# --------------------------------------------------------------------------
# 단계 3. docs
# --------------------------------------------------------------------------
def stage_docs(client: DartClient, out: Path, a):
    p = out / "meta" / "filings_selected.csv"
    if not p.exists():
        raise SystemExit("filings_selected.csv가 없어요. 먼저 filings 단계를 실행하세요.")
    sel = pd.read_csv(p, dtype=str, encoding=CSV_ENC)
    if a.limit_corps:
        keep = load_universe(out, a.limit_corps)["corp_code"]
        sel = sel[sel["corp_code"].isin(keep)]
    log_path = out / "logs" / "docs_log.csv"
    done = set()
    if log_path.exists():
        lg = pd.read_csv(log_path, dtype=str, encoding=CSV_ENC)
        done = set(lg.loc[lg["status"].isin(["ok", "no_doc"]), "rcept_no"])
    new_log = not log_path.exists()
    todo = sel[~sel["rcept_no"].isin(done)]
    print(f"[docs] 대상 {len(sel):,}건 / 완료 {len(sel) - len(todo):,}건 / 남은 {len(todo):,}건")
    with open(log_path, "a", encoding=CSV_ENC, newline="") as f:
        if new_log:
            f.write("rcept_no,corp_code,status,bytes,path,message,at\n")
        for i, r in enumerate(todo.itertuples(index=False), 1):
            dest = out / "raw" / "docs" / r.corp_code / f"{r.rcept_no}.zip"
            dest.parent.mkdir(parents=True, exist_ok=True)
            status, size, msg = "ok", 0, ""
            if dest.exists() and dest.stat().st_size > 0:
                size = dest.stat().st_size
            else:
                try:
                    raw = client.get_bytes("document.xml", rcept_no=r.rcept_no)
                    if raw[:2] == b"PK":
                        dest.write_bytes(raw)
                        size = len(raw)
                    else:
                        code, msg = dart_error_of(raw)
                        if code == "020":
                            raise DartLimitReached("OpenDART 사용한도 초과(020).")
                        status = "no_doc" if code in ("013", "014") else f"err_{code}"
                except DartLimitReached:
                    raise
                except Exception as e:
                    status, msg = "err_http", client.redact(e)[:150]
            msg = msg.replace(",", " ").replace("\n", " ")
            f.write(f"{r.rcept_no},{r.corp_code},{status},{size},{dest.relative_to(out).as_posix() if status == 'ok' else ''},{msg},{datetime.now():%Y-%m-%d %H:%M:%S}\n")
            f.flush()
            if i % 50 == 0 or i == len(todo):
                print(f"[docs] {i:,}/{len(todo):,}  (오늘 API {client.calls:,}회)")


# --------------------------------------------------------------------------
# 단계 4. fin  (재무제표 API: 파싱 검증용 정답지)
# --------------------------------------------------------------------------
def stage_fin(client: DartClient, out: Path, a):
    sel = pd.read_csv(out / "meta" / "filings_selected.csv", dtype=str, encoding=CSV_ENC)
    uni = load_universe(out, a.limit_corps)
    acc = dict(zip(uni["corp_code"], uni["acc_mt"]))
    sel = sel[(sel["group"] == "정기") & sel["corp_code"].isin(acc)]
    targets = set()
    for r in sel.itertuples(index=False):
        y, code = reprt_code_for(r.report_nm, acc.get(r.corp_code, "12"))
        if y:
            targets.add((r.corp_code, y, code))
    # --fin-extra 2022:11014[,2022:11012] — **추가 기간**을 50개 기업 전체로 받는다.
    # 2023-01~03 공시는 직전 정기보고서가 2022 3분기인데 수집 범위 밖이라 없다.
    # **기존 financials_api.csv를 건드리지 않는다**(철칙 5) — stage_fin은 매번 그
    # 파일을 통째로 다시 쓰므로, 거기 끼워 넣으면 다음 수집 때 조용히 사라진다.
    # 그래서 별도 파일 meta/financials_api_extra.csv로 쓴다.
    extra = []
    for spec in str(getattr(a, "fin_extra", "") or "").split(","):
        spec = spec.strip()
        if not spec:
            continue
        y, _, code = spec.partition(":")
        if not (y.isdigit() and code.isdigit()):
            raise SystemExit(f"--fin-extra 형식은 연도:보고서코드 입니다 (받은 값: {spec})")
        extra += [(c, int(y), code) for c in acc]
    if extra:
        rows = []
        for i, (corp, y, code) in enumerate(sorted(set(extra)), 1):
            for fs in ("CFS", "OFS"):
                p = out / "raw" / "fin" / corp / f"{y}_{code}_{fs}.json"
                p.parent.mkdir(parents=True, exist_ok=True)
                if p.exists():
                    j = json.loads(p.read_text(encoding="utf-8"))
                else:
                    j = client.get_json("fnlttSinglAcntAll.json", corp_code=corp, bsns_year=y,
                                        reprt_code=code, fs_div=fs)
                    p.write_text(json.dumps(j, ensure_ascii=False), encoding="utf-8")
                for it in j.get("list", []) or []:
                    it.update(corp_code=corp, bsns_year=str(y), reprt_code=code, fs_div=fs)
                    rows.append(it)
            if i % 20 == 0 or i == len(set(extra)):
                print(f"[fin-extra] {i}/{len(set(extra))} (기업·기간 조합)")
        dest = out / "meta" / "financials_api_extra.csv"
        if rows:
            df = pd.DataFrame(rows)
            if dest.exists():            # 이미 있으면 합치고 중복만 지운다
                old_df = pd.read_csv(dest, dtype=str, encoding=CSV_ENC)
                df = pd.concat([old_df, df], ignore_index=True)
                keys = [c for c in ("corp_code", "bsns_year", "reprt_code", "fs_div",
                                    "sj_div", "account_id", "account_nm") if c in df]
                df = df.drop_duplicates(subset=keys, keep="last")
            df.to_csv(dest, index=False, encoding=CSV_ENC)
            print(f"[fin-extra] 재무 행 {len(df):,}개 → meta/financials_api_extra.csv "
                  f"(원본 financials_api.csv는 그대로)")
        return

    rows = []
    for i, (corp, y, code) in enumerate(sorted(targets), 1):
        for fs in ("CFS", "OFS"):
            p = out / "raw" / "fin" / corp / f"{y}_{code}_{fs}.json"
            p.parent.mkdir(parents=True, exist_ok=True)
            if p.exists():
                j = json.loads(p.read_text(encoding="utf-8"))
            else:
                j = client.get_json("fnlttSinglAcntAll.json", corp_code=corp, bsns_year=y,
                                    reprt_code=code, fs_div=fs)
                p.write_text(json.dumps(j, ensure_ascii=False), encoding="utf-8")
            for it in j.get("list", []) or []:
                it.update(corp_code=corp, bsns_year=str(y), reprt_code=code, fs_div=fs)
                rows.append(it)
        if i % 20 == 0 or i == len(targets):
            print(f"[fin] {i}/{len(targets)} (기업·기간 조합)")
    if rows:
        pd.DataFrame(rows).to_csv(out / "meta" / "financials_api.csv", index=False, encoding=CSV_ENC)
        print(f"[fin] 재무 행 {len(rows):,}개 → meta/financials_api.csv")


# --------------------------------------------------------------------------
# 단계 5. major  (대량보유 상황보고)
# --------------------------------------------------------------------------
def stage_major(client: DartClient, out: Path, a):
    uni = load_universe(out, a.limit_corps)
    rows = []
    for r in uni.itertuples(index=False):
        p = out / "raw" / "major" / f"{r.corp_code}.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        if p.exists():
            j = json.loads(p.read_text(encoding="utf-8"))
        else:
            j = client.get_json("majorstock.json", corp_code=r.corp_code)
            p.write_text(json.dumps(j, ensure_ascii=False), encoding="utf-8")
        for it in j.get("list", []) or []:
            if a.start <= str(it.get("rcept_dt", "")).replace("-", "") <= a.end:
                rows.append(it)
    if rows:
        pd.DataFrame(rows).to_csv(out / "meta" / "majorstock.csv", index=False, encoding=CSV_ENC)
    print(f"[major] 기간 내 대량보유 보고 {len(rows):,}건")


# --------------------------------------------------------------------------
# 단계 6. summary
# --------------------------------------------------------------------------
def stage_summary(out: Path, a, client: DartClient | None = None):
    sel = pd.read_csv(out / "meta" / "filings_selected.csv", dtype=str, encoding=CSV_ENC)
    pv = sel.pivot_table(index="corp_name", columns="category", values="rcept_no", aggfunc="count", fill_value=0)
    pv["합계"] = pv.sum(axis=1)
    pv.sort_values("합계", ascending=False).to_csv(out / "meta" / "summary_counts.csv", encoding=CSV_ENC)
    # 표본(filings_selected) 기준으로만 센다. 표본 밖에 남은 ZIP(제외된 기업 등)은 고아로 따로 보고
    all_zips = list((out / "raw" / "docs").rglob("*.zip"))
    keep = set(sel["rcept_no"].astype(str))
    docs = [p for p in all_zips if p.stem in keep]
    orphans = len(all_zips) - len(docs)
    size_mb = sum(p.stat().st_size for p in docs) / 1e6
    fail = 0
    lp = out / "logs" / "docs_log.csv"
    if lp.exists():
        lg = pd.read_csv(lp, dtype=str, encoding=CSV_ENC).drop_duplicates("rcept_no", keep="last")
        lg = lg[lg["rcept_no"].isin(keep)]
        fail = int((~lg["status"].isin(["ok", "no_doc"])).sum())
    manifest = {
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "base_date": a.base_date, "markets": a.markets, "period": [a.start, a.end], "n_corps": a.n_corps,
        "groups": a.groups, "selected_filings": int(len(sel)),
        "downloaded_docs": len(docs), "docs_size_mb": round(size_mb, 1), "failed_docs": fail,
        "orphan_zips_outside_sample": orphans,
        "category_rules": CATEGORY_RULES, "exclude_rules": EXCLUDE_RULES,
    }
    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    guide = Path(__file__).with_name("데이터_설명.md")      # 팀원용 데이터 설명서를 결과 폴더에 같이 둠
    if guide.exists():
        (out / guide.name).write_text(guide.read_text(encoding="utf-8"), encoding="utf-8")
    print(f"[summary] 대상 {len(sel):,}건 / 원문 {len(docs):,}개 ({size_mb:,.0f} MB) / 실패 {fail}건 / 표본 밖 ZIP {orphans}개(집계 제외)")
    print("          기업×유형 건수 → meta/summary_counts.csv, 실행 기록 → manifest.json")


# --------------------------------------------------------------------------
def main(argv=None):
    ap = argparse.ArgumentParser(description="DArt-B 공시 데이터 수집기 (OpenDART)")
    ap.add_argument("stage", choices=["universe", "filings", "docs", "fin", "major", "summary", "all"])
    ap.add_argument("--key", default=os.environ.get("DART_API_KEY"), help="OpenDART API 키 (기본: 환경변수 DART_API_KEY)")
    ap.add_argument("--out", default=os.environ.get("DARTB_DATA", "./dart_data"),
                    help="저장 폴더 (기본: 환경변수 DARTB_DATA, 없으면 ./dart_data). 구글 드라이브 동기화 폴더 권장")
    ap.add_argument("--base-date", default="20261030", help="시총 기준일 YYYYMMDD (10/31은 토요일 → 10/30)")
    ap.add_argument("--start", default="20230101")
    ap.add_argument("--end", default="20261031")
    ap.add_argument("--n-corps", type=int, default=50)
    ap.add_argument("--pool", type=int, default=120, help="시총 상위 몇 개 중에서 고를지")
    ap.add_argument("--markets", nargs="+", default=["KOSPI"],
                    help='대상 시장 (기본 KOSPI). 코스닥 포함: --markets KOSPI KOSDAQ "KOSDAQ GLOBAL"')
    ap.add_argument("--groups", nargs="+", default=["정기", "수시", "지분"], help="수집할 공시 그룹")
    ap.add_argument("--include-codes", nargs="*", help="강제 포함 종목코드")
    ap.add_argument("--exclude-codes", nargs="*", help="강제 제외 종목코드")
    ap.add_argument("--listing-csv", help="KRX 전종목 시세 CSV 경로 (자동 다운로드 실패 시)")
    ap.add_argument("--limit-corps", type=int, help="시험용: 앞에서 N개 기업만")
    ap.add_argument("--fin-extra", help="fin 단계에서 추가로 받을 기간 (예: 2022:11014,2022:11012). "
                                        "meta/financials_api_extra.csv에 따로 쓴다")
    ap.add_argument("--filings-extra", help="filings 단계에서 공시 목록(메타)만 추가로 받을 기간 "
                                            "(예: 20221201:20221231). 원문 ZIP은 받지 않고 "
                                            "meta/filings_extra_<기간>.csv에 따로 쓴다 "
                                            "— filings_selected.csv를 덮어쓰지 않는다")
    ap.add_argument("--sleep", type=float, default=0.15, help="호출 간 대기(초)")
    a = ap.parse_args(argv)

    out = Path(a.out)
    for d in ("meta", "raw", "logs"):
        (out / d).mkdir(parents=True, exist_ok=True)
    if a.stage == "summary":
        return stage_summary(out, a)
    if not a.key:
        raise SystemExit("API 키가 없어요. --key 로 넘기거나 환경변수 DART_API_KEY를 설정하세요.")
    client = DartClient(a.key, out, a.sleep)
    stages = ["universe", "filings", "docs", "fin", "major", "summary"] if a.stage == "all" else [a.stage]
    try:
        for st in stages:
            if st == "universe":
                stage_universe(client, out, a)
            elif st == "filings":
                stage_filings(client, out, a)
            elif st == "docs":
                stage_docs(client, out, a)
            elif st == "fin":
                stage_fin(client, out, a)
            elif st == "major":
                stage_major(client, out, a)
            elif st == "summary":
                stage_summary(out, a, client)
    except DartLimitReached as e:
        print(f"\n⏸ {e}\n   받은 데이터는 저장돼 있어요. 같은 명령을 다시 실행하면 이어서 진행합니다.")
        sys.exit(2)
    except requests.RequestException as e:
        print(f"\n❌ OpenDART 접속 실패: {type(e).__name__}: {client.redact(e)[:300]}")
        print("   인터넷 연결·방화벽을 확인하세요. 받은 데이터는 저장돼 있어 다시 실행하면 이어집니다.")
        sys.exit(1)
    print(f"\n완료. 오늘 API 호출 {client.calls:,}회 / 저장 위치: {out.resolve()}")


if __name__ == "__main__":
    main()
