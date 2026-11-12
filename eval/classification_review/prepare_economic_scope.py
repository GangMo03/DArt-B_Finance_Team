"""Separate 20-document economic scope selection; does not alter collection data."""
import csv
import hashlib
import json
import sys
from pathlib import Path
from datetime import datetime

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
OUT = HERE / 'economic_scope_20'


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    with (HERE / 'collection_data/meta/filings_selected.csv').open(encoding='utf-8-sig', newline='') as stream:
        rows = list(csv.DictReader(stream))
    candidates = [r for r in rows if r['category'] in ('공급계약', '시설투자')]
    cached = {}
    for r in candidates:
        path = HERE / 'review_100/originals' / r['rcept_no'] / 'source.json'
        if path.exists():
            obj = json.loads(path.read_text(encoding='utf-8'))
            if obj['status'] == 'fetched_not_yet_reviewed' and obj.get('bodies'):
                cached[r['rcept_no']] = obj
    OUT.mkdir(exist_ok=True)
    def key(r):
        return (r['rcept_no'] not in cached,
                not any(x in r['report_nm'] for x in ('자회사', '종속회사')),
                r['is_correction'] == 'True', -int(r['rcept_dt']), r['corp_code'], r['rcept_no'])
    selected = []
    for category in ('공급계약', '시설투자'):
        pool = sorted([r for r in candidates if r['category'] == category], key=key)
        for rank, r in enumerate(pool[:10], 1):
            selected.append({**r, 'category_priority_rank': rank, 'cached_official_body': r['rcept_no'] in cached})
    assert len(selected) == len({r['rcept_no'] for r in selected}) == 20
    with (OUT / 'candidates.csv').open('w', encoding='utf-8-sig', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(candidates[0])); writer.writeheader(); writer.writerows(candidates)
    (OUT / 'selection.json').write_text(json.dumps(selected, ensure_ascii=False, indent=2), encoding='utf-8')
    protected = [HERE / 'collection_data/meta/filings_all.csv', HERE / 'collection_data/meta/filings_selected.csv',
                 HERE / 'collection_data/manifest.json', PROJECT / 'src/pipeline/dart_collect.py',
                 PROJECT / 'eval/golden_set.jsonl', PROJECT / 'eval/score.py', PROJECT / 'eval/scoring_rules.json',
                 HERE / 'review_100/classification_review.json', HERE / 'review_100/classification_review.csv',
                 HERE / 'review_100/body_review_notes.json', HERE / 'review_100/confusion_matrix.csv']
    protected.extend((PROJECT / 'research/disclosure_features').glob('*.csv'))
    manifest = {'created_at': datetime.now().astimezone().isoformat(), 'candidate_count': len(candidates),
                'candidate_counts': {c: sum(r['category']==c for r in candidates) for c in ('공급계약','시설투자')},
                'selected': 20, 'existing_sort': 'corp_code, rcept_dt, rcept_no ascending (storage order; not economic priority)',
                'selection_rule': 'Two category quotas of 10. Within each: existing cached official body first, subsidiary title next, original before correction, newest publication next, corp_code and receipt ascending. Fixed before scope decisions; no ranking by amount or CAR. Cache priority reduces repeat network requests.',
                'protected_sha256': {str(p.relative_to(PROJECT)): digest(p) for p in protected}}
    (OUT / 'selection_manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    # Use the existing exact-receipt public viewer fetcher on uncached selected items only.
    sys.path.insert(0, str(HERE))
    import fetch_review_originals as fetcher
    fetcher.OUT = OUT
    for index, row in enumerate(selected, 1):
        receipt = row['rcept_no']
        if receipt in cached:
            print(index, receipt, 'cached_official_body', flush=True)
            continue
        source = fetcher.fetch(row)
        print(index, receipt, source['status'], flush=True)


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main()
