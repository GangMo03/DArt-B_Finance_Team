"""Validate the local venv and prepare an input copy from the existing companies."""
import csv
import hashlib
import importlib
import json
import os
from pathlib import Path
import subprocess
import sys
from datetime import datetime

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[1]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    inventory = json.loads((HERE / "input_inventory.json").read_text(encoding="utf-8"))
    protected = {p: digest(PROJECT / p) for p in inventory["original_files_sha256"]}
    versions = {}
    for name in ("pandas", "requests", "numpy", "scipy", "urllib3", "lxml", "FinanceDataReader", "statsmodels"):
        module = importlib.import_module(name)
        versions[name] = getattr(module, "__version__", "import_ok")
    source = PROJECT.parent / "기업.csv"
    with source.open(encoding="utf-8-sig", newline="") as stream:
        original = list(csv.DictReader(stream))
    rows = []
    for item in original:
        stock = item["티커"].strip().zfill(6)
        corp = item["다트고유번호"].strip()
        if not (stock.isdigit() and len(stock) == 6 and corp.isdigit() and len(corp) == 8):
            raise ValueError("Invalid company identifier in existing source")
        rows.append({"no": item["순위"], "stock_code": stock, "name": item["종목명"], "corp_code": corp})
    if len({r["corp_code"] for r in rows}) != len(rows):
        raise ValueError("Duplicate company code in existing source")
    output = HERE / "collection_data"
    target = output / "meta/universe.csv"
    import io
    text = io.StringIO(newline="")
    writer = csv.DictWriter(text, fieldnames=["no", "stock_code", "name", "corp_code"], lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    content = text.getvalue().encode("utf-8-sig")
    if target.exists() and target.read_bytes() != content:
        raise FileExistsError("Refusing to overwrite an existing different universe")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content)
    collector = PROJECT / "src/pipeline/dart_collect.py"
    help_run = subprocess.run([sys.executable, str(collector), "--help"], capture_output=True, text=True,
                              encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    # Always verify the missing-key path without exposing or using any actual key.
    no_key_env = {k: v for k, v in os.environ.items() if k != "DART_API_KEY"}
    no_key_env["PYTHONIOENCODING"] = "utf-8"
    missing_key = subprocess.run([sys.executable, str(collector), "filings", "--out", str(output),
                                  "--start", "20230101", "--end", "20261031"],
                                 capture_output=True, text=True, encoding="utf-8", env=no_key_env)
    assert help_run.returncode == 0, "Collector help failed"
    assert missing_key.returncode != 0 and "DART_API_KEY" in missing_key.stderr, "Missing-key guard failed"
    after = {p: digest(PROJECT / p) for p in protected}
    assert protected == after, "Protected files changed"
    freeze = subprocess.run([sys.executable, "-m", "pip", "freeze"], capture_output=True, text=True, check=True)
    (HERE / "environment_packages.txt").write_text(freeze.stdout, encoding="utf-8")
    report = {"checked_at": datetime.now().astimezone().isoformat(), "python": sys.executable,
              "virtual_environment": sys.prefix, "imports": versions,
              "requirements_sha256": digest(PROJECT / "requirements.txt"),
              "collector_sha256": digest(collector), "collector_help_exit_code": help_run.returncode,
              "missing_key_guard": {"exit_code": missing_key.returncode, "stderr": missing_key.stderr},
              "actual_key_present": bool(os.environ.get("DART_API_KEY")),
              "universe": {"source": str(source), "source_sha256": digest(source),
                           "output": str(target), "rows": len(rows), "output_sha256": digest(target),
                           "transform": "Existing company list retained; stock codes padded to six digits only"},
              "protected_files_unchanged": protected == after, "protected_sha256": after,
              "collection_started": False, "reviews_completed": 0}
    (HERE / "environment_validation.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"imports": "passed", "companies": len(rows), "help": "passed", "missing_key_guard": "passed",
                      "actual_key_present": report["actual_key_present"], "protected_files_unchanged": True}))


if __name__ == "__main__":
    main()
