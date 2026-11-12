"""Read-only input checks and an actual invocation of the existing collector.

Never records credential values. Writes only inside this review directory.
"""
import csv
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
from datetime import datetime

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
COLLECTOR = PROJECT / "src/pipeline/dart_collect.py"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    inventory = json.loads((HERE / "input_inventory.json").read_text(encoding="utf-8"))
    protected = {name: sha(PROJECT / name) for name in inventory["original_files_sha256"]}
    paths = [Path(r"C:\dartb"), Path(r"C:\dartb\test"), Path(r"C:\dartb\data"),
             Path(r"G:\내 드라이브\DArtB_공시데이터"), PROJECT / "dart_data",
             PROJECT / "data", PROJECT.parent / "dart_data"]
    probes = []
    for path in paths:
        found = []
        if path.is_dir():
            for name in ("filings_all.csv", "filings_selected.csv", "manifest.json", "universe.csv"):
                found.extend(str(p) for p in path.rglob(name))
        probes.append({"path": str(path), "exists": path.exists(), "found": sorted(set(found))})
    # Only report key presence, never values.
    environment_presence = {"Process": bool(os.environ.get("DART_API_KEY"))}
    if os.name == "nt":
        import winreg
        for scope, hive, subkey in [
            ("User", winreg.HKEY_CURRENT_USER, "Environment"),
            ("Machine", winreg.HKEY_LOCAL_MACHINE,
             r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
        ]:
            try:
                with winreg.OpenKey(hive, subkey) as key:
                    environment_presence[scope] = bool(winreg.QueryValueEx(key, "DART_API_KEY")[0])
            except FileNotFoundError:
                environment_presence[scope] = False
    command = [sys.executable, str(COLLECTOR), "filings", "--out", str(HERE / "collection_attempt"),
               "--start", "20230101", "--end", "20261031"]
    result = subprocess.run(command, cwd=PROJECT, capture_output=True, text=True,
                            encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    # Defensive redaction if a configured key ever appears in exception text.
    def redact(value):
        secret = os.environ.get("DART_API_KEY")
        return value.replace(secret, "[REDACTED]") if secret else value
    company_path = PROJECT.parent / "기업.csv"
    with company_path.open(encoding="utf-8-sig", newline="") as stream:
        company_count = sum(1 for _ in csv.DictReader(stream))
    after = {name: sha(PROJECT / name) for name in protected}
    report = {
        "checked_at": datetime.now().astimezone().isoformat(),
        "status": "blocked_before_collection", "python": sys.executable,
        "configured_path_checks": probes, "credential_presence_only": environment_presence,
        "dependencies": {name: importlib.util.find_spec(name) is not None for name in ("pandas", "requests")},
        "rules_source": str(COLLECTOR), "rules_sha256": sha(COLLECTOR),
        "rules_changed": False, "applied_rules_version": None,
        "applied_rules_note": "No existing manifest found; collector did not reach classification. Hash identifies intended existing code only.",
        "intended_period": ["20230101", "20261031"], "actual_collected_period": None,
        "company_list": {"path": str(company_path), "rows": company_count, "sha256": sha(company_path),
                         "note": "Existing company list located; no new universe or company selection generated."},
        "command": command, "exit_code": result.returncode,
        "stdout": redact(result.stdout), "stderr": redact(result.stderr),
        "collected": 0, "classified": 0, "unique_receipts_selected": 0,
        "originals_reviewed": 0, "completed_reviews": 0,
        "accuracy": None, "error_counts": None, "confusion_matrix": None,
        "blockers": ["Existing configured data paths absent/unmounted; no existing classification export found.",
                     "Active Python lacks pandas and requests; actual collector exits on pandas import.",
                     "DART_API_KEY absent from process, user and machine environments; no actual .env configuration found.",
                     "No meta/universe.csv cache found. Existing filings stage requires this input after authentication."],
        "protected_sha256_before": protected, "protected_sha256_after": after,
        "protected_files_unchanged": protected == after,
        "prior_inventory_hashes_match": all(protected[k] == v for k, v in inventory["original_files_sha256"].items()),
    }
    (HERE / "collection_attempt.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("status", "exit_code", "completed_reviews", "protected_files_unchanged")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
