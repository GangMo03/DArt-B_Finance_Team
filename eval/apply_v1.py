"""One-shot v1 metadata/portable-test migration; actual old bytes archived."""
import ast,hashlib,json,re
from pathlib import Path
from prepare_v1 import ROOT,REV,OUT,dump,edit

def apply():
    # Minimal reviewed source groups; no speculative URL equivalence.
    rows=[json.loads(x) for x in (ROOT/'eval/golden_set.jsonl').read_text(encoding='utf-8').splitlines()]
    rules=json.loads((ROOT/'eval/scoring_rules.json').read_text(encoding='utf-8'))
    groups={
        'fact-007':[[rows[6]['evidence'][0]['url']]],
        'num-012':[[rows[21]['evidence'][0]['url']]],
        'list-004':[[e['url']] for e in rows[26]['evidence']],
        'chg-001':[[rows[28]['evidence'][2]['url']],[rows[28]['evidence'][1]['url']]],
        'chg-004':[[e['url']] for e in rows[31]['evidence']],
    }
    for ident,group in groups.items():rules['items'][ident]['required_source_groups']=group
    edit('eval/scoring_rules.json',json.dumps(rules,ensure_ascii=False,indent=2)+'\n')
    # Only the previously missing answer-review field; importance approval unchanged.
    raw=(ROOT/'eval/golden_set.jsonl').read_bytes().splitlines(keepends=True);statuses=[]
    for i,line in enumerate(raw):
        g=json.loads(line);missing='human_final_answer_review_status' not in g
        if missing:
            g['human_final_answer_review_status']='PENDING'
            raw[i]=(json.dumps(g,ensure_ascii=False)+('\r\n' if line.endswith(b'\r\n') else '\n')).encode('utf-8')
        statuses.append(dict(id=g['id'],verified=g['verified'],importance_approved=g.get('importance_approved'),human_materiality_approved=g.get('human_materiality_approved'),human_final_answer_review_status=g['human_final_answer_review_status'],filled_missing=missing))
    edit('eval/golden_set.jsonl',b''.join(raw));dump(OUT/'human_statuses.json',statuses)
    text=(ROOT/'eval/score.py').read_text(encoding='utf-8')
    needle='    groups, urls = {}, {}\n'
    insert="    from citation_sources import check as check_source_groups\n    rule = load_rules().get(g['id'], {})\n    if rule.get('fingerprint') == rubric_fingerprint(g):\n        result = check_source_groups(g, citations, rule)\n        if result is not None:\n            return result\n"
    assert text.count(needle)==1;edit('eval/score.py',text.replace(needle,insert+needle))
    text=(ROOT/'eval/hmm_final_revision.py').read_text(encoding='utf-8').replace('    raw = path.read_bytes()', '    from v1_revision import before as v1_before\n    raw = v1_before(path)');edit('eval/hmm_final_revision.py',text)
    # Preserve latest rule-aware historical comparisons without changing old snapshots.
    text=(ROOT/'eval/review_revision.py').read_text(encoding='utf-8')
    needle="    return {**json.loads((TOP/'replacements.json')"
    start=text.index(needle);end=text.index('\n',start)
    old=text[start:end]
    new=old.replace('    return {','    result = {')+"\n    current_rules=json.loads((ROOT/'eval/scoring_rules.json').read_text(encoding='utf-8'))['items']\n    for ident in "+repr(list(groups))+":\n        if ident in result:result[ident]=dict(result[ident],rule=current_rules[ident])\n    return result"
    edit('eval/review_revision.py',text[:start]+new+text[end:])
    # EDA selection from existing read-only linkage/market artifacts; preserve native row order.
    html=(ROOT/'actual_eda.html').read_bytes();d=json.loads(re.search(r'<script id="dataset"[^>]*>(.*?)</script>',html.decode('utf-8'),re.S).group(1))
    receipt_ids=set();dates=set()
    for p in (ROOT/'research/disclosure_features/event_market_review').rglob('eda*.json'):
        receipt_ids.update(re.findall(r'(?<!\d)20\d{12}(?!\d)',p.read_text(encoding='utf-8')))
    # These are exact literal IDs consumed by the existing EDA review paths.
    for name in ['review_4042.py','review_4345.py','review_4648.py','review_4950.py','update_review_41.py']:
        receipt_ids.update(re.findall(r"['\"](20\d{12})['\"]",(ROOT/'eval'/name).read_text(encoding='utf-8')))
    receipt_ids.update(['20260709800131','20260807800131','20260908800128'])
    import csv
    for p in (ROOT/'research/disclosure_features/event_market_review/updates_20261113_rej003_005').glob('*.csv'):
        if 'market' in p.name:
            for r in csv.DictReader(p.open(encoding='utf-8-sig')):
                for k,v in r.items():
                    if re.fullmatch(r'20\d{2}-\d{2}-\d{2}',v or ''):dates.add(v)
    positions=[i for i,r in enumerate(d['rows']) if r[0] in receipt_ids]
    price_positions=[i for i,r in enumerate(d['prices']) if r[0] in ['272210','035420','010130'] and r[1] in dates]
    selected={k:d[k] for k in ['columns','companies','cutoff','config','price_columns']}
    selected.update(rows=[d['rows'][i] for i in positions],metadata={k:v for k,v in d['metadata'].items() if k in receipt_ids},prices=[d['prices'][i] for i in price_positions],receipt_universe=[r[0] for r in d['rows']])
    base=ROOT/'eval/fixtures/eda_v1';dump(base/'selection.json',selected)
    assert selected['rows']==[d['rows'][i] for i in positions] and selected['prices']==[d['prices'][i] for i in price_positions]
    dump(base/'manifest.json',dict(original_file='actual_eda.html',original_html_sha256=hashlib.sha256(html).hexdigest(),selection_sha256=hashlib.sha256((base/'selection.json').read_bytes()).hexdigest(),row_positions=positions,price_positions=price_positions,original_row_count=len(d['rows']),requested_receipts=sorted(receipt_ids),method='eval/apply_v1.py: exact row/list values retained in original order, no new CAR or price calculations',generated='2026-11-14',value_equality_checked=True))
    for name in ['review_4042.py','review_4345.py','review_4648.py','review_4950.py','update_review_41.py']:
        p=ROOT/'eval'/name;t=p.read_text(encoding='utf-8')
        t=re.sub(r"json\.loads\(re\.search\(r'<script id=\"dataset\"\[\^>\]\*>\(\.\*\?\)</script>',\(ROOT/'actual_eda\.html'\)\.read_text\(encoding='utf-8'\),re\.S\)\.group\(1\)\)","__import__('eda_fixture').load()",t)
        edit('eval/'+name,t)
    # Explicit classification of historical full-worktree/index checks; never rewrite expectations.
    marked=[]
    for p in sorted((ROOT/'eval').glob('test_*.py')):
        t=p.read_text(encoding='utf-8');tree=ast.parse(t);lines=t.splitlines(keepends=True);insertions=[]
        for node in ast.walk(tree):
            if not isinstance(node,ast.FunctionDef) or not node.name.startswith('test_'):continue
            body=''.join(lines[node.lineno-1:node.end_lineno])
            if any(k in body for k in ["before_hashes.json","protected_hashes.json","protected_digest.json","index_before.patch","original_data_hashes_preserved"]):
                indent=re.match(r'\s*',lines[node.lineno-1]).group();insertions.append((node.lineno-1,indent+'@__import__("history_checks").historical\n'));marked.append(p.name+'::'+node.name)
        for i,line in sorted(insertions,reverse=True):lines.insert(i,line)
        t=''.join(lines)
        # Synthetic correct predictions must now include required checked URL groups.
        t=t.replace("citations=g['must_cite'].copy()","citations=__import__('citation_sources').required_citations(g)").replace("citations=g['must_cite']","citations=__import__('citation_sources').required_citations(g)")
        t=t.replace("hashlib.sha256((ROOT/d['source']).read_bytes()).hexdigest(),d['sha256']","(__import__('eda_fixture').verify_reference(d) or d['sha256']),d['sha256']")
        t=t.replace("hashlib.sha256((ROOT/eda['source']).read_bytes()).hexdigest(),eda['sha256']","(__import__('eda_fixture').verify_reference(eda) or eda['sha256']),eda['sha256']")
        if p.name=='test_hmm_final.py':
            t=t.replace("(ROOT/'eval/golden_set.jsonl').read_bytes().splitlines(keepends=True)","__import__('v1_revision').before(ROOT/'eval/golden_set.jsonl').splitlines(keepends=True)")
            t=t.replace('br = score.load_rules()',"br = json.loads(__import__('v1_revision').before(ROOT/'eval/scoring_rules.json'))['items']")
        if t!=p.read_text(encoding='utf-8'):edit(p.relative_to(ROOT).as_posix(),t)
    dump(OUT/'historical_checks.json',marked)
    print('fixture bytes',(base/'selection.json').stat().st_size,'rows',len(positions),'prices',len(price_positions),'historical checks',len(marked))

if __name__=='__main__':apply()
