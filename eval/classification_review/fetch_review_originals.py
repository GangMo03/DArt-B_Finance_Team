"""Select 100 from existing exports; cache only their public DART originals."""
import ast
import csv
import hashlib
import json
from pathlib import Path
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from urllib.parse import urlencode
import requests
from bs4 import BeautifulSoup

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
DATA = HERE / "collection_data"
OUT = HERE / "review_100"


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def read_csv(p):
    with p.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def select():
    rows = read_csv(DATA / "meta/filings_all.csv")
    manifest = json.loads((DATA / "manifest.json").read_text(encoding="utf-8"))
    source = PROJECT / "src/pipeline/dart_collect.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))
    constants = {}
    for node in tree.body:
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            for target in (node.targets if isinstance(node, ast.Assign) else [node.target]):
                if isinstance(target, ast.Name) and target.id in ("CATEGORY_RULES", "EXCLUDE_RULES"):
                    constants[target.id] = ast.literal_eval(node.value)
    assert json.loads(json.dumps(constants["CATEGORY_RULES"])) == manifest["category_rules"]
    assert constants["EXCLUDE_RULES"] == manifest["exclude_rules"]
    assert len({r["rcept_no"] for r in rows}) == len(rows)
    selected_export = read_csv(DATA / "meta/filings_selected.csv")
    assert {r["rcept_no"] for r in selected_export} == {r["rcept_no"] for r in rows if r["selected"] == "True"}
    chosen = []
    # Fixed small stratified diagnostic sample, not population-rate estimation.
    strata = [(g, c, 5) for g, c, _ in manifest["category_rules"]] + [("기타", "", 10), ("제외", "", 10)]
    for group, category, quota in strata:
        pool = [r for r in rows if r["group"] == group and r["category"] == category]
        pool.sort(key=lambda r: hashlib.sha256(("review100-v1:" + r["rcept_no"]).encode()).hexdigest())
        picked = []
        companies = set()
        bases = set()
        # Prefer distinct companies and report forms within each prediction stratum.
        for r in pool:
            if r["corp_code"] not in companies and (r["base_name"] not in bases or group not in ("기타", "제외")):
                picked.append(r); companies.add(r["corp_code"]); bases.add(r["base_name"])
                if len(picked) == quota:
                    break
        for r in pool:
            if len(picked) == quota:
                break
            if r not in picked:
                picked.append(r)
        assert len(picked) == quota
        chosen.extend(picked)
    assert len(chosen) == len({r["rcept_no"] for r in chosen}) == 100
    OUT.mkdir(exist_ok=True)
    selection = OUT / "selection.json"
    if selection.exists():
        assert json.loads(selection.read_text(encoding="utf-8")) == chosen
    else:
        selection.write_text(json.dumps(chosen, ensure_ascii=False, indent=2), encoding="utf-8")
    audit = {"date": datetime.now().astimezone().isoformat(), "all_rows": len(rows),
             "selected_rows": len(selected_export), "unique_receipts": len(rows), "rules_match": True,
             "sampling": "Each of 16 predicted categories:5; other:10; excluded:10. SHA256(review100-v1:receipt) order; prefer distinct companies and distinct report forms for other/excluded. No replacement based on correctness.",
             "source_hashes": {str(p.relative_to(PROJECT)): sha(p) for p in [source, DATA / 'manifest.json', DATA / 'meta/filings_all.csv', DATA / 'meta/filings_selected.csv']}}
    (OUT / "selection_manifest.json").write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")
    return chosen


def fetch(row):
    receipt = row["rcept_no"]
    folder = OUT / "originals" / receipt
    folder.mkdir(parents=True, exist_ok=True)
    metadata = folder / "source.json"
    if metadata.exists():
        previous = json.loads(metadata.read_text(encoding="utf-8"))
        if previous['status'] != 'unavailable':
            return previous
        (folder / 'previous_failed_source.json').write_text(json.dumps(previous, ensure_ascii=False, indent=2), encoding='utf-8')
    main_url = "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=" + receipt
    result = {"rcept_no": receipt, "main_url": main_url, "status": "pending", "bodies": []}
    try:
        session = requests.Session()
        session.headers["User-Agent"] = "DArtB-academic-classification-review/1.0"
        def get(url):
            for attempt in range(3):
                try:
                    response = session.get(url, timeout=45)
                    response.raise_for_status()
                    response.encoding = "utf-8"
                    return response
                except requests.RequestException:
                    if attempt == 2:
                        raise
                    time.sleep(1 + attempt)
        response = get(main_url)
        (folder / "main.html").write_bytes(response.content)
        html = response.text
        # Exact requested receipt only; never silently use a subsequent correction.
        direct = re.findall(r'viewDoc\("' + receipt + r'",\s*"(\d+)",\s*"(\d+)",\s*"(\d+)",\s*"(\d+)",\s*"([^"]+)"', html)
        args = list(dict.fromkeys(direct))
        if not args:
            # Section tree used by periodic reports.
            blocks = re.findall(r"node\d+\['rcpNo'\]\s*=\s*\"" + receipt + r"\";([\s\S]*?)(?=node\d+\['rcpNo'\]|$)", html)
            for block in blocks:
                values = []
                for key in ("dcmNo", "eleId", "offset", "length", "dtd"):
                    m = re.search(r"\['" + key + r"'\]\s*=\s*\"([^\"]*)\"", block)
                    values.append(m.group(1) if m else "")
                if all(values):
                    args.append(tuple(values))
        if not args:
            raise ValueError("No exact-receipt official body reference")
        # Cover document and initial business section suffice for type identification.
        for idx, values in enumerate(args[:2]):
            params = dict(zip(("dcmNo", "eleId", "offset", "length", "dtd"), values))
            params["rcpNo"] = receipt
            url = "https://dart.fss.or.kr/report/viewer.do?" + urlencode(params)
            body = get(url)
            bp = folder / f"body_{idx}.html"
            bp.write_bytes(body.content)
            soup = BeautifulSoup(body.content, "lxml")
            for tag in soup(["script", "style"]):
                tag.decompose()
            text = " ".join(soup.stripped_strings)
            (folder / f"body_{idx}.txt").write_text(text, encoding="utf-8")
            result["bodies"].append({"url": url, "file": str(bp.relative_to(OUT)), "sha256": sha(bp), "characters": len(text)})
        result["status"] = "fetched_not_yet_reviewed"
        result["fetched_at"] = datetime.now().astimezone().isoformat()
    except Exception as exc:
        result["status"] = "unavailable"
        result["error"] = f"{type(exc).__name__}: {exc}"
    metadata.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    chosen = select()
    with ThreadPoolExecutor(max_workers=4) as executor:
        futures = [executor.submit(fetch, r) for r in chosen]
        for i, future in enumerate(as_completed(futures), 1):
            item = future.result()
            print(i, item["rcept_no"], item["status"], flush=True)
