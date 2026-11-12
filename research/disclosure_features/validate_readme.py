"""Read-only CSV/JOIN inventory and README consistency checks. No network or writes.

Run from the project root:
  .venv/Scripts/python.exe -B research/disclosure_features/validate_readme.py
  .venv/Scripts/python.exe -B research/disclosure_features/validate_readme.py --check-readme
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

import pandas as pd

BASE = Path(__file__).resolve().parent


def key_stats(frame, columns):
    blank = frame[columns].apply(lambda s: s.str.strip().eq('')).any(axis=1)
    sizes = frame.groupby(columns, dropna=False).size()
    return dict(columns=columns, blank_rows=int(blank.sum()),
                distinct_keys=len(sizes), duplicate_key_groups=int(sizes.gt(1).sum()),
                excess_rows=int((sizes - 1).clip(lower=0).sum()),
                duplicate_rows=int(frame.duplicated(columns, keep=False).sum()))


def join_stats(left, right, key, validate=None):
    merged = left.merge(right, on=key, how='left', indicator=True,
                        validate=validate, suffixes=('_left', '_right'))
    return dict(left_rows=len(left), right_rows=len(right), left_join_rows=len(merged),
                unmatched_left=int(merged['_merge'].eq('left_only').sum()),
                matched_output_rows=int(merged['_merge'].eq('both').sum()),
                right_orphan_keys=len(set(map(tuple, right[key].itertuples(index=False, name=None))) -
                                      set(map(tuple, left[key].itertuples(index=False, name=None)))))


def inventory():
    paths = sorted(BASE.glob('*.csv'))
    before = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    tables = {p.stem: pd.read_csv(p, dtype=str, keep_default_na=False, encoding='utf-8-sig') for p in paths}
    report = {'date': '2026-11-12', 'files': {}, 'joins': {}}
    for name, frame in tables.items():
        report['files'][name + '.csv'] = dict(
            rows=len(frame), columns=len(frame.columns), column_names=list(frame.columns),
            blank_cells={c: int(frame[c].str.strip().eq('').sum()) for c in frame},
            exact_duplicate_rows=int(frame.duplicated().sum()))
    m = tables['event_master'].rename(columns={'사건 ID': 'event_id', '기업': 'company', '종목코드': 'stock_code'})
    e = tables['golden_events_20']
    h = tables['information_history'].rename(columns={'사건 ID': 'event_id', '기업': 'company', '공개일': 'published_date'})
    s = tables['golden_samples']
    i = tables['validation_issues'].rename(columns={'사건 ID': 'event_id', '기업': 'company'})
    d = tables['feature_dictionary']
    v = tables['validation_rules']
    frames = dict(master=m, events=e, history=h, samples=s, issues=i, dictionary=d, rules=v)
    checks = dict(master=[['event_id'], ['company'], ['stock_code']], events=[['event_id'], ['company']],
                  history=[['information_id'], ['event_id'], ['event_id', 'published_date']],
                  samples=[['sample_id'], ['information_id'], ['information_id', 'feature_name_raw']],
                  issues=[['event_id'], ['company']], dictionary=[['피처명'], ['유형', '피처명']], rules=[['분야']])
    report['keys'] = {name: [key_stats(frames[name], cols) for cols in columns] for name, columns in checks.items()}
    for name, left, right, key, validation in [
        ('events_to_master', e, m, ['event_id'], 'one_to_one'),
        ('history_to_events', h, e, ['event_id'], 'many_to_one'),
        ('history_to_master', h, m, ['event_id'], 'many_to_one'),
        ('events_to_history', e, h, ['event_id'], 'one_to_many'),
        ('samples_to_history', s, h, ['information_id'], 'many_to_one'),
        ('history_to_samples', h, s, ['information_id'], 'one_to_many'),
        ('samples_to_events', s, e, ['event_id'], 'many_to_one'),
        ('samples_to_master', s, m, ['event_id'], 'many_to_one'),
        ('issues_to_master', i, m, ['event_id'], 'many_to_one'),
        ('events_to_issues', e, i, ['event_id'], 'one_to_one'),
        ('history_to_issues', h, i, ['event_id'], 'many_to_one'),
        ('samples_to_issues', s, i, ['event_id'], 'many_to_one'),
        ('unsafe_history_samples_event_only', h, s, ['event_id'], None),
        ('unsafe_company_history_samples', h, s, ['company'], None),
    ]:
        report['joins'][name] = join_stats(left, right, key, validation)
    # Compare explicit source-column pairs; the English table is a projection.
    original_master = tables['event_master'].set_index('사건 ID')
    actual_pairs = {
        'company': '기업', 'event_type': '사건 유형', 'event_name': '사건명',
        'earliest_confirmed_or_background_date': '가장 이른 확인일(배경 포함)',
        'reference_date': '대표 확정/기준일', 'representative_gold_value_raw': '대표 추출 정답(핵심 수치)',
        'reference_point_value_raw': '기준일 피처값', 'verification_status': '개별 근거 상태',
        'sample_judgement': '샘플 판정', 'source_url': '대표 공시/출처 URL'}
    report['event_projection_mismatches'] = {
        dest: int((e.set_index('event_id')[dest] != original_master[source].reindex(e['event_id'])).sum())
        for dest, source in actual_pairs.items()}
    joined = s.merge(h, on='information_id', validate='many_to_one', suffixes=('_s', '_h'))
    pairs = [('event_id_s', 'event_id_h'), ('company_s', 'company_h'), ('published_date_s', 'published_date_h'),
             ('stage', '정보 단계'), ('evidence_status', '근거 검증 상태'),
             ('source_url', '해당 공개의 직접 출처 URL'), ('raw_disclosed_features', '당시 공개 피처/값')]
    report['sample_history_mismatches'] = {a + '=' + b: int((joined[a] != joined[b]).sum()) for a, b in pairs}
    hm = h.merge(m[['event_id', 'company']], on='event_id', validate='many_to_one', suffixes=('_h', '_m'))
    im = i.merge(m[['event_id', 'company']], on='event_id', validate='many_to_one', suffixes=('_i', '_m'))
    report['company_event_mismatches'] = dict(history=int(hm.company_h.ne(hm.company_m).sum()),
                                             issues=int(im.company_i.ne(im.company_m).sum()))
    counts = h.groupby('event_id').size()
    report['declared_history_count_mismatches'] = [
        row['event_id'] for row in m.to_dict('records') if int(row['공개 이력 행 수']) != counts.get(row['event_id'], 0)]
    report['history_rows_by_event'] = {k: int(n) for k, n in counts.items()}
    report['sample_rows_by_event'] = {k: int(n) for k, n in s.groupby('event_id').size().items()}
    report['events_without_issues'] = sorted(set(e.event_id) - set(i.event_id))
    report['value_status_counts'] = dict(Counter(s.value_status))
    report['raw_summary_rows'] = int(s.feature_name_raw.eq('raw_disclosure_summary').sum())
    report['feature_name_exact_dictionary_matches'] = dict(
        matched_sample_rows=int(s.feature_name_raw.isin(d['피처명']).sum()),
        total_sample_rows=len(s), distinct_sample_names=int(s.feature_name_raw.nunique()))
    report['urls'] = {}
    for name, frame, column in [('master', m, '대표 공시/출처 URL'), ('events', e, 'source_url'),
                                ('history', h, '해당 공개의 직접 출처 URL'), ('samples', s, 'source_url')]:
        values = frame[column][frame[column].str.strip().ne('')]
        count = Counter(values)
        report['urls'][name] = dict(nonblank=len(values), distinct=len(count),
            duplicated_values={k: n for k, n in count.items() if n > 1},
            hosts=dict(Counter(urlsplit(x).netloc for x in values)))
    report['unsafe_url_join'] = join_stats(
        h.rename(columns={'해당 공개의 직접 출처 URL': 'url'}).query('url != ""'),
        s.rename(columns={'source_url': 'url'}).query('url != ""'), ['url'])
    report['url_join_with_blanks'] = join_stats(
        h.rename(columns={'해당 공개의 직접 출처 URL': 'url'}),
        s.rename(columns={'source_url': 'url'}), ['url'])
    ref = e[['event_id', 'reference_date']].merge(h[['event_id', 'published_date', 'information_id']],
        left_on=['event_id', 'reference_date'], right_on=['event_id', 'published_date'], how='left', indicator=True)
    report['reference_date_join'] = dict(rows=len(ref), unmatched=int(ref['_merge'].eq('left_only').sum()),
        multiplied_event_ids=sorted(ref.loc[ref.duplicated('event_id', keep=False), 'event_id'].unique().tolist()))
    report['marker'] = 'CSV counts and relationships are observed for this snapshot; keys are not guaranteed for future data.'
    report['same_date_history_groups'] = [dict(zip(['event_id', 'published_date'], key), rows=len(group))
        for key, group in h.groupby(['event_id', 'published_date']) if len(group) > 1]
    report['master_companies'] = m[['event_id', 'company', 'stock_code']].to_dict('records')
    report['example'] = dict(
        ev01_history=h[h.event_id.eq('EV01')][['information_id', 'published_date']].to_dict('records'),
        ev01_i03_samples=s[s.information_id.eq('EV01-I03')][['sample_id', 'feature_name_raw', 'feature_value_raw']].to_dict('records'))
    report['csv_sha256'] = before
    report['csv_unchanged'] = before == {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    assert report['csv_unchanged']
    return report


def check_readme(report):
    text = (BASE / 'README.md').read_text(encoding='utf-8')
    for name, stats in report['files'].items():
        assert name in text, name
        assert f'<!-- csv:{name} rows={stats["rows"]} cols={stats["columns"]} -->' in text, name
        for column in stats['column_names']:
            assert f'`{column}`' in text, (name, column)
    for name, stats in report['joins'].items():
        assert f'<!-- join:{name} rows={stats["left_join_rows"]} unmatched={stats["unmatched_left"]} -->' in text, name
    assert not any(report['event_projection_mismatches'].values())
    assert not any(report['sample_history_mismatches'].values())
    assert not any(report['company_event_mismatches'].values())
    assert not report['declared_history_count_mismatches']
    assert set(report['files']) == {p.name for p in BASE.glob('*.csv')}
    primary = {'master': ['event_id'], 'events': ['event_id'], 'history': ['information_id'],
               'samples': ['sample_id'], 'issues': ['event_id'],
               'dictionary': ['유형', '피처명'], 'rules': ['분야']}
    for name, columns in primary.items():
        stats = next(k for k in report['keys'][name] if k['columns'] == columns)
        assert stats['blank_rows'] == 0 and stats['duplicate_key_groups'] == 0, (name, stats)
    for name, stats in report['files'].items():
        assert stats['exact_duplicate_rows'] == 0, name
    blocks = re.findall(r'```python\n(.*?)\n```', text, flags=re.S)
    assert blocks, 'No Python JOIN example found'
    namespace = {'__name__': '__readme_example__'}
    for block in blocks:
        exec(compile(block, str(BASE / 'README.md'), 'exec'), namespace)
    for name, expected in report['csv_sha256'].items():
        assert hashlib.sha256((BASE / name).read_bytes()).hexdigest() == expected, name
    report['executed_python_example_blocks'] = len(blocks)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check-readme', action='store_true')
    parser.add_argument('--summary', action='store_true', help='Print concise verification counts')
    args = parser.parse_args()
    report = inventory()
    if args.check_readme:
        check_readme(report)
        report['readme_check'] = 'passed: all CSVs/columns/row counts/JOIN counts represented; key consistency checked'
    if args.summary:
        report = {key: report[key] for key in ['date', 'joins', 'event_projection_mismatches',
            'sample_history_mismatches', 'company_event_mismatches', 'declared_history_count_mismatches',
            'unsafe_url_join', 'url_join_with_blanks', 'reference_date_join', 'csv_unchanged',
            'executed_python_example_blocks', 'readme_check'] if key in report} | {
            'csv_count': len(report['files']), 'documented_column_count': sum(f['columns'] for f in report['files'].values())}
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
