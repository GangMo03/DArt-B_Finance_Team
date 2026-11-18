#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""골든셋 "확인 불가" 문항 후보를 검증한다 — **그 항목이 정말 공시에 없는가?**

이 스크립트가 답하는 질문: 이 항목을 "공시에서 확인되지 않음"이 정답인 문항으로 써도 되나?

왜 필요한가: 짐작으로 확인 불가 문항을 만들면 **틀린 정답**이 골든셋에 들어간다. 실제로
"직원 평균 연봉"을 후보로 적었다가 검색해 보니 `VIII. 임원 및 직원 등에 관한 사항`에
278건 있었다. 사람이 "없을 것 같다"고 판단하는 대신 **데이터에 물어본다.**

판정 규칙 (판정 기준 문서 3절과 같다)
    별칭을 3개 이상 주고, **전부 0건이면** 확인 불가 문항으로 쓸 수 있다.
    **1건이라도 나오면 쓰지 않는다** — 어느 섹션에서 나왔는지 함께 출력하므로
    그 기록을 비고에 적는다("별칭 X에서 N건 → 제외").

쓰는 법
    python eval/check_unanswerable.py --corp 현대건설 --alias 평균연봉 "1인 평균급여" "평균 급여액"
    python eval/check_unanswerable.py --corp 삼성전자 --alias 이직률 재직연수 --scope all
    python eval/check_unanswerable.py --list-sections          # 정기보고서 목차 (무엇이 있는가)

    --scope corp(기본) : 그 기업 공시만 본다
    --scope all        : 50개 기업 전체에서 본다 (항목 자체가 서식에 없는지 볼 때)

읽는 파일: **`parsed/chunks.jsonl`**(1.2GB). 공백을 무시하고 맞추므로 "1인 평균급여"와
"1인평균급여"가 같이 걸린다. 한 번 읽는 데 2~3분 걸린다 — 별칭은 한 번에 여러 개 준다.

**왜 sections.jsonl이 아니라 chunks.jsonl인가**: 섹션 본문에는 표가 `[[TABLE ...]]`
자리표시자로만 들어 있고 표 내용은 따로 있다. 정기보고서의 수치는 대부분 표 안에
있으므로 섹션만 뒤지면 **없는데 있다고 착각하는 게 아니라 있는데 없다고 착각한다.**
실측: 현대건설 '평균 급여액'이 sections에서는 0건, chunks에서는 34건이었다.
chunks는 에이전트가 실제로 검색하는 대상이기도 하다.
"""
from __future__ import annotations

import argparse
import io
import json
import re
import sys
from collections import Counter
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src" / "analysis"))


def find_root(arg=None) -> Path:
    """데이터 폴더. `run_event_study.py`와 같은 규약으로 한 단계 내려가며 찾는다."""
    cands = []
    if arg:
        cands.append(Path(arg))
    try:
        from paths import data_dir
        r = data_dir(required=False)
        if r:
            cands += [Path(r), Path(r) / "DArtB_공시데이터"]
    except Exception:
        pass
    cands += [Path("data/DArtB_공시데이터"), Path("/opt/dartb/DArtB_공시데이터")]
    for c in cands:
        if (c / "parsed" / "chunks.jsonl").exists():
            return c
    raise SystemExit("parsed/chunks.jsonl 을 못 찾았습니다. "
                     "python src/pipeline/fetch_data.py --set core 로 받으세요.")


def norm(s: str) -> str:
    """공백을 지워 비교한다. 공시 표에서 '1인 평균급여'와 '1인평균급여'가 섞여 쓰인다."""
    return re.sub(r"\s+", "", s or "")


def list_sections(root: Path) -> int:
    """정기보고서 최상위 목차. **여기 있는 항목은 확인 가능하므로 후보가 아니다.**"""
    c = Counter()
    for line in open(root / "parsed" / "sections.jsonl", encoding="utf-8"):
        p = json.loads(line)["path"].strip()
        if ">" not in p and re.match(r"^(I|V|X)+\.", p):
            c[p[:46]] += 1
    print("정기보고서 최상위 섹션 (숫자 = 그 섹션이 있는 보고서 수)")
    print("이 목차에 속하는 항목은 **확인 가능**하므로 확인 불가 문항 후보가 아니다.\n")
    for k, v in sorted(c.items(), key=lambda x: -x[1])[:16]:
        print(f"  {v:>5}  {k}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="확인 불가 문항 후보 검증")
    ap.add_argument("--data")
    ap.add_argument("--corp", help="기업 정식 명칭 (meta/universe.csv의 name)")
    ap.add_argument("--alias", nargs="*", default=[], help="그 항목을 가리키는 말 (3개 이상 권장)")
    ap.add_argument("--scope", choices=("corp", "all"), default="corp")
    ap.add_argument("--list-sections", action="store_true", help="정기보고서 목차만 출력")
    ap.add_argument("--samples", type=int, default=5, help="걸린 섹션 예시 수 (기본 5)")
    a = ap.parse_args(argv)

    root = find_root(a.data)
    if a.list_sections:
        return list_sections(root)
    if not a.alias:
        raise SystemExit("--alias 를 하나 이상 주세요 (3개 이상 권장). 목차만 보려면 --list-sections")

    # 1. 기업 범위 — universe.csv로 표본 안인지 먼저 본다 (범주 A 판정)
    nos = None
    if a.scope == "corp":
        if not a.corp:
            raise SystemExit("--scope corp 에는 --corp 가 필요합니다 (전체를 보려면 --scope all)")
        import pandas as pd
        uni = pd.read_csv(root / "meta" / "universe.csv", dtype=str, encoding="utf-8-sig")
        if a.corp not in set(uni["name"]):
            print(f"[범주 A] '{a.corp}'는 universe.csv의 50개 기업에 **없습니다**.")
            print("  → 내용을 볼 필요 없이 '수집 범위 밖'으로 확인 불가 확정입니다.")
            print("  → 판정 기준 문서 3절 범주 A로 기록하세요. 이 스크립트를 더 돌릴 필요 없습니다.")
            return 0
        d = pd.read_csv(root / "parsed" / "docs_index.csv", dtype=str, encoding="utf-8-sig")
        nos = set(d.loc[d["corp_name"] == a.corp, "rcept_no"])
        print(f"'{a.corp}' 공시 {len(nos):,}건에서 찾습니다. 별칭 {len(a.alias)}개\n")
        if not nos:
            print("  ⚠ 이 기업의 파싱된 공시가 0건입니다. corp_name 표기를 확인하세요.")
            return 1
    else:
        print(f"50개 기업 전체에서 찾습니다. 별칭 {len(a.alias)}개\n")

    # 2. 한 번만 읽으면서 별칭 전부 센다
    keys = {al: norm(al) for al in a.alias}
    hits = Counter()
    where: dict[str, list] = {al: [] for al in a.alias}
    for line in open(root / "parsed" / "chunks.jsonl", encoding="utf-8"):
        s = json.loads(line)
        if nos is not None and s["rcept_no"] not in nos:
            continue
        t = norm(s["text"])
        for al, k in keys.items():
            if k and k in t:
                hits[al] += 1
                if len(where[al]) < a.samples:
                    where[al].append((s["rcept_no"],
                                      f'{s.get("kind", "")} {s.get("section_path", "")}'[:56]))

    # 3. 판정 — 규칙은 사람이 바꾸지 않는다
    print(f"{'별칭':<18}{'건수':>8}   판정")
    print("-" * 52)
    for al in a.alias:
        n = hits[al]
        print(f"{al:<18}{n:>8}   {'없음' if n == 0 else '**있음 → 후보 제외**'}")
    total = sum(hits.values())
    print()
    if total == 0:
        print("[판정] 모든 별칭이 0건 → **확인 불가 문항으로 쓸 수 있습니다.**")
        print("  판정 기준 문서 4절 표에 별칭과 건수(0/0/0)를 그대로 적어 주세요.")
    else:
        print("[판정] 0건이 아닙니다 → **이 항목은 확인 불가 문항으로 쓰지 마세요.**")
        print("  공시에 있는 항목을 '확인되지 않음'이 정답인 문항으로 만들면 틀린 정답이 됩니다.")
        print("  아래에 어느 섹션에서 나왔는지 적습니다. 비고에 '별칭 X에서 N건 → 제외'로 기록하세요.\n")
        for al in a.alias:
            if hits[al]:
                print(f"  [{al}] {hits[al]}건 중 예시")
                for rno, path in where[al]:
                    print(f"     {rno}  {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
