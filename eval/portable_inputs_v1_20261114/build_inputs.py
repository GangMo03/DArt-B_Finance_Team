"""Extract exact strings and bind historical paths, without changing source inputs."""
import csv,hashlib,json,os,subprocess,sys
from pathlib import Path,PurePosixPath
ROOT=Path(__file__).resolve().parents[2];OUT=Path(__file__).resolve().parent
REV=ROOT/'eval/revisions/20261114_portable_inputs';FIX=ROOT/'eval/fixtures/review_workspace_v1'
ENV=dict(os.environ,GIT_OPTIONAL_LOCKS='0')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def dump(p,d):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(d,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
def read(p):
    with p.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def snapshot():
    result={}
    for directory,dirs,files in os.walk(ROOT):
        dirs[:]=[d for d in dirs if d not in ('.git','.venv','__pycache__') and Path(directory)/d not in (OUT,REV,FIX)]
        for n in files:
            p=Path(directory)/n;result[p.relative_to(ROOT).as_posix()]=sha(p)
    return result
assert not REV.exists() and not FIX.exists()
baseline=dict(head=subprocess.check_output(['git','rev-parse','HEAD'],env=ENV).decode().strip(),index_sha256=sha(ROOT/'.git/index'),
 cached_sha256=hashlib.sha256(subprocess.check_output(['git','--attr-source=HEAD','diff','--cached','--binary'],env=ENV)).hexdigest(),files=snapshot())
dump(OUT/'baseline.json',baseline)
for label,args in [('status_before.txt',['status','--short']),('diff_before.txt',['diff','--stat']),('cached_before.txt',['diff','--cached','--stat'])]:
    (OUT/label).write_bytes(subprocess.check_output(['git',*args],env=ENV))
for name in ['research/disclosure_features/event_market_review/validate_review.py','eval/validate_review_update.py','eval/v1_revision.py']:
    p=REV/'before'/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes((ROOT/name).read_bytes())
base=ROOT/'research/disclosure_features/event_market_review'
manifest=base/'protected_inputs_sha256.json';old=json.loads(manifest.read_text(encoding='utf-8'))
sys.path.insert(0,str(ROOT/'eval'));from review_revision import assert_historical_hash
bindings=[];external={}
for key,expected in old.items():
    parts=PurePosixPath(key).parts
    if len(parts)==1:
        p=ROOT.parent/key;assert p.is_file() and sha(p)==expected,(key,'external source changed')
        external[key]=dict(original_sha256=expected,original_rows=len(read(p)),original_columns=list(read(p)[0]))
    else:
        assert '..' not in parts and parts[0]==ROOT.name,key
        relative=PurePosixPath(*parts[1:]).as_posix();p=ROOT/relative
        assert p.is_file(),relative
        assert_historical_hash(p,expected)
        bindings.append(dict(original_key=key,repository_path=relative,expected_historical_sha256=expected,current_pre_portable_sha256=sha(p)))
obs=read(base/'market_observations.csv')+read(base/'updates_20261112/market_observations.csv')
needed={}
for o in obs:
    for date in [o['start_date'],o['end_date']]:needed.setdefault(date,set()).add(o['company'])
source_prices=read(ROOT.parent/'주가.csv');source_indices=read(ROOT.parent/'코스피_코스닥_지수.csv');universe=read(ROOT.parent/'기업.csv')
events=read(base/'event_market_review.csv');companies={e['company'] for e in events}
price_rows=[{'날짜':r['날짜'],**{c:r[c] for c in sorted(needed.get(r['날짜'],set()))}} for r in source_prices]
index_rows=[{k:r[k] for k in ['날짜','코스피지수']} for r in source_indices if r['날짜'] in needed]
company_rows=[{k:r[k] for k in ['티커','종목명']} for r in universe if r['종목명'] in companies]
assert len(company_rows)==len(companies)
assert set(needed)<={r['날짜'] for r in price_rows}
data={'기업.csv':company_rows,'주가.csv':price_rows,'코스피_코스닥_지수.csv':index_rows}
dump(FIX/'selection.json',data)
eda=json.loads((ROOT/'eval/fixtures/eda_v1/selection.json').read_text(encoding='utf-8'))
eda_prices={(r[0],r[1]):str(r[2]) for r in eda['prices']};codes={r['종목명']:r['티커'].zfill(6) for r in universe}
from decimal import Decimal
overlap=[]
for date,cs in needed.items():
    row=next(r for r in source_prices if r['날짜']==date)
    for c in cs:
        v=eda_prices.get((codes[c],date))
        if v is not None:overlap.append(dict(company=c,date=date,same_numeric_value=Decimal(v)==Decimal(row[c])))
provenance=dict(selection_sha256=sha(FIX/'selection.json'),sources=external,
    original_manifest='research/disclosure_features/event_market_review/protected_inputs_sha256.json',original_manifest_sha256=sha(manifest),
    extraction='Exact original strings, original row order; 3 companies; full original trading-date calendar with only required price cells; selected index endpoints. No CAR or price adjustment.',
    required_cells={d:sorted(c) for d,c in sorted(needed.items())},
    price_source_row_positions=[i for i,r in enumerate(source_prices) if r['날짜'] in needed],
    index_source_row_positions=[i for i,r in enumerate(source_indices) if r['날짜'] in needed],
    company_source_row_positions=[i for i,r in enumerate(universe) if r['종목명'] in companies],
    original_price_calendar=[r['날짜'] for r in source_prices],
    existing_eda_overlap=overlap,financial_csv_used_for_functional_assertions=False,
    financial_csv_role='Historical full-file digest only; no financial values extracted',
    origin_verified_at_extraction=True,full_external_sources_required_for_historical_audit=True)
# Value/order verification against actual source rows, not against previously recorded returns.
assert data['주가.csv']==[{'날짜':r['날짜'],**{c:r[c] for c in sorted(needed.get(r['날짜'],set()))}} for r in source_prices]
assert data['코스피_코스닥_지수.csv']==[{k:r[k] for k in ['날짜','코스피지수']} for r in source_indices if r['날짜'] in needed]
dump(FIX/'manifest.json',provenance)
dump(FIX/'path_bindings.json',dict(original_manifest_sha256=sha(manifest),entries=bindings))
dump(OUT/'extraction_result.json',dict(internal_bindings=len(bindings),external_sources=len(external),company_rows=len(company_rows),calendar_rows=len(price_rows),price_cells=sum(len(cs) for cs in needed.values()),index_rows=len(index_rows),eda_overlap=overlap))
print(json.dumps(json.loads((OUT/'extraction_result.json').read_text(encoding='utf-8')),ensure_ascii=False))
