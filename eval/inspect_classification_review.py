"""질문: 기존 공시 자동분류 100건 검수에 필요한 입력이 실제로 존재하는가?

분류기를 실행하거나 예측/검수 라벨을 생성하지 않는다. 기존 파일을 읽어
건수·컬럼·규칙만 조사하고 별도 상태 기록을 저장한다. 외부 수집은 하지 않는다.
"""
from __future__ import annotations
import ast
import csv
import hashlib
import json
from pathlib import Path
import zipfile
import xml.etree.ElementTree as ET

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'eval/classification_review'
IGNORED={'.git','.venv','node_modules','__pycache__'}


def relative(path):
    try: return path.relative_to(ROOT).as_posix()
    except ValueError: return str(path)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def csv_info(path):
    with path.open(encoding='utf-8-sig',newline='') as handle:
        reader=csv.DictReader(handle)
        rows=sum(1 for _ in reader)
        columns=reader.fieldnames or []
    return dict(path=relative(path),rows=rows,columns=columns,sha256=sha(path))


def workbook_info(path):
    ns={'s':'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
    sheets=[]
    with zipfile.ZipFile(path) as archive:
        strings=[]
        if 'xl/sharedStrings.xml' in archive.namelist():
            strings=[''.join(node.itertext()) for node in ET.fromstring(archive.read('xl/sharedStrings.xml')).findall('s:si',ns)]
        book=ET.fromstring(archive.read('xl/workbook.xml'))
        relations={node.attrib['Id']:node.attrib['Target'] for node in ET.fromstring(archive.read('xl/_rels/workbook.xml.rels'))}
        for sheet in book.findall('s:sheets/s:sheet',ns):
            target=relations[sheet.attrib['{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id']]
            member=target.lstrip('/') if target.startswith('/') else 'xl/'+target
            rows=ET.fromstring(archive.read(member)).findall('s:sheetData/s:row',ns)
            headers=[]
            for cell in rows[0].findall('s:c',ns) if rows else []:
                value=cell.find('s:v',ns); inline=cell.find('s:is',ns)
                text=''.join(inline.itertext()) if inline is not None else value.text if value is not None else ''
                headers.append(strings[int(text)] if cell.get('t')=='s' else text)
            sheets.append(dict(name=sheet.attrib['name'],physical_rows=len(rows),first_row=headers))
    return dict(path=relative(path),sha256=sha(path),sheets=sheets)


def main():
    classifier=ROOT/'src/pipeline/dart_collect.py'
    protected=list((ROOT/'research/disclosure_features').glob('*.csv'))+list(ROOT.glob('*.xlsx'))
    protected += [classifier,ROOT/'eval/golden_set.jsonl',ROOT/'eval/scoring_rules.json',ROOT/'eval/score.py']
    before={relative(path):sha(path) for path in protected}
    files=[path for path in ROOT.rglob('*') if path.is_file() and not (set(path.relative_to(ROOT).parts)&IGNORED)
           and not path.name.startswith('.env') and OUT not in path.parents and path!=Path(__file__).resolve()]
    tree=ast.parse(classifier.read_text(encoding='utf-8'))
    definitions={}
    for node in tree.body:
        target=node.target if isinstance(node,ast.AnnAssign) else node.targets[0] if isinstance(node,ast.Assign) else None
        if isinstance(target,ast.Name) and target.id in ('CATEGORY_RULES','EXCLUDE_RULES'):
            definitions[target.id]=ast.literal_eval(node.value)
    tables=[csv_info(path) for path in sorted((ROOT/'research/disclosure_features').glob('*.csv'))]
    parent_tables=[csv_info(path) for path in sorted(ROOT.parent.glob('*.csv'))]
    books=[workbook_info(path) for path in ROOT.glob('*.xlsx')]
    required={'rcept_no','report_nm','group','category'}
    candidates=[]
    parse_errors=[]
    # Include ignored data/ and dart_data/ folders if present. No git-ignore filter.
    for path in files:
        if path.suffix.lower()=='.csv':
            info=csv_info(path)
            if required.issubset(info['columns']): candidates.append(info)
        elif path.name in ('filings_all.csv','filings_selected.csv'):
            raise AssertionError('Expected CSV not inspected')
    expected_names=('filings_all.csv','filings_selected.csv','manifest.json','summary_counts.csv')
    expected_found={name:[relative(path) for path in files if path.name==name] for name in expected_names}
    # Also flag alternate named structured exports, without treating economic
    # event labels or evaluation question types as classifier predictions.
    structured_candidates=[]
    for path in files:
        if path.suffix.lower() not in ('.json','.jsonl'): continue
        try:
            if path.suffix.lower()=='.jsonl':
                records=[json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]
            else:
                obj=json.loads(path.read_text(encoding='utf-8'))
                records=obj if isinstance(obj,list) else [obj]
            matching=[row for row in records if isinstance(row,dict) and required.issubset(row)]
            if matching:
                structured_candidates.append(dict(path=relative(path),matching_rows=len(matching),sha256=sha(path)))
        except (ValueError,UnicodeError) as error:
            parse_errors.append(dict(path=relative(path),error=str(error)))
    notebooks=[]
    for path in (ROOT.parent/'financial_agent.ipynb',ROOT.parent/'.ipynb_checkpoints/financial_agent-checkpoint.ipynb'):
        if path.exists():
            book=json.loads(path.read_text(encoding='utf-8'))
            hits=[]
            for index,cell in enumerate(book.get('cells',[])):
                text=''.join(cell.get('source',[]))+json.dumps(cell.get('outputs',[]),ensure_ascii=False)
                if any(token in text for token in ('classif','분류','rcept_no','filings','report_nm')): hits.append(index)
            notebooks.append(dict(path=str(path),cells=len(book.get('cells',[])),classification_related_cells=hits))
    parent_archive=ROOT.parent/'공시피처20개.zip'
    members=[]
    if parent_archive.exists():
        with zipfile.ZipFile(parent_archive) as archive: members=archive.namelist()
    golden=[json.loads(line) for line in (ROOT/'eval/golden_set.jsonl').read_text(encoding='utf-8').splitlines() if line.strip()]
    inventory=dict(date='2026-11-09',status='waiting_for_existing_classification_export',
                   scope='현재 프로젝트 전체(숨김/ignore 데이터 포함, .git/환경/캐시 제외); 상위 CSV/노트북/기존 CSV ZIP 보조 확인',
                   external_data_scope='C:\\dartb 및 Google Drive/팀원 별도 저장소는 현재 프로젝트 검수 범위에 포함하지 않음',
                   rules_source=relative(classifier),rules_sha256=sha(classifier),
                   existing_rules=[dict(order=i+1,group=g,category=c,pattern=p) for i,(g,c,p) in enumerate(definitions['CATEGORY_RULES'])],
                   existing_exclude_rules=definitions['EXCLUDE_RULES'],
                   expected_files_found=expected_found,csv_classification_candidates=candidates,
                   structured_classification_candidates=structured_candidates,parse_errors=parse_errors,
                   local_classifier_output_rows=sum(c['rows'] for c in candidates)+sum(c['matching_rows'] for c in structured_candidates),
                   project_csvs=tables,parent_csvs=parent_tables,workbooks=books,parent_notebooks=notebooks,
                   parent_csv_archive=dict(path=str(parent_archive),members=members),
                   golden_set=dict(rows=len(golden),verified=sum(g['verified'] for g in golden),purpose='AI 질문 정답 평가; 공시 자동분류 예측 파일 아님'),
                   selected_for_review=0,reviewed=0,review_status='입력 부족으로 100건 선정 및 원문 대조 시작 전 보류',
                   error_counts=None,confusion_matrix=None,metrics_reason='기존 자동분류 라벨과 독립 원문 검수 라벨의 쌍이 없음',
                   criteria_confirmation='실행 규칙은 존재. 별도 최종 승인 문서/수집 당시 규칙 manifest는 검색 범위에서 발견하지 못함. 미확정이라고 단정하지 않음.',
                   original_files_sha256=before,original_files_unchanged=True)
    assert before=={relative(path):sha(path) for path in protected}
    OUT.mkdir(parents=True,exist_ok=True)
    (OUT/'input_inventory.json').write_text(json.dumps(inventory,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    L=['# 공시 유형 자동분류 100건 검수 — 입력 현황','',
       '이 문서가 답하는 질문: 기존 자동분류 100건을 실제 원문과 대조할 수 있는가, 무엇이 필요한가?','',
       '확인일: 2026-11-09. 현재 작업공간에서 찾은 기존 자동분류 결과는 0건이다. 100건을 임의 생성하거나 기존 정답 샘플을 자동분류 결과로 바꾸지 않았다.',
       '상태: 검수 입력 대기. 검수 대상 선정 0건, 원문 대조 0건. 다른 저장소/팀원 공유 드라이브에 결과가 없다고 단정하는 의미는 아니다.', '',
       '## 기존 분류 기준','',
       '`src/pipeline/dart_collect.py`의 CATEGORY_RULES 16개와 EXCLUDE_RULES 4개를 확인했다. 현재 파일 SHA-256: `'+sha(classifier)+'`.',
       '공시명의 접두 태그를 제거하고 공백·가운뎃점을 정규화한 뒤 제외 규칙을 먼저 적용한다. 나머지는 목록 순서상 처음 일치하는 유형을 사용하며, 불일치는 group=기타/category 빈값/selected=false다. 최종 selected는 실행 groups와 철회 여부에도 영향을 받는다.', '',
       '| 기존 group | 기존 category |','|---|---|']
    L += [f'| {g} | {c} |' for g,c,p in definitions['CATEGORY_RULES']]
    L += ['', '코드상 제외 항목은 임원·주요주주 특정증권 보유, 기업설명회, 증권신고서, 투자설명서다. 기준과 정규식은 변경하지 않았다.',
          '`src/pipeline/데이터_설명.md`도 group/category를 이 분류 결과로 정의한다. 피처 CSV의 event_type(경제적 사건 유형), 상위 유형 묶음, 골든셋의 사실조회/수치비교 등 질문 유형은 다른 체계라 임의 변환하지 않았다.',
          '프로젝트 disclosure-feature-design 지침은 실제 filings_selected.csv 건수를 확인하는 순서를 지정하며, feature-spec.md의 유형 묶음·항목은 예시/팀 확정 대상으로 표시돼 있다. 이 표기가 현재 코드의 16개 규칙이 미승인이라는 증거는 아니다. 별도 최종 승인/버전 기록은 찾지 못했으므로 수집 시 manifest.json과 대조가 필요하다.', '',
          '## 확인한 실제 데이터','', '| 파일 | 데이터 행 수 | 이번 검수 입력으로 쓸 수 없는 이유 |','|---|---:|---|']
    reasons={'event_master.csv':'경제적 사건20개; 자동 예측 group/category 아님',
             'golden_events_20.csv':'같은20개 사건 대표표; 별도20공시로 합산 불가',
             'information_history.csv':'공시·보도·IR 등을 포함한72개 공개이력;100개 독립 공시/자동분류 결과 아님',
             'golden_samples.csv':'92개 장문형 피처값;92개 독립 공시/자동분류 예측 아님',
             'feature_dictionary.csv':'47개 피처 정의', 'validation_issues.csv':'15개 검증 이슈', 'validation_rules.csv':'15개 검증 규칙'}
    L += [f"| {info['path']} | {info['rows']} | {reasons[Path(info['path']).name]} |" for info in tables]
    L += ['', 'XLSX 6개 시트도 직접 읽었다. 사건20개·이력72개·피처47개·규칙15개·이슈15개와 읽는 법 시트이며 CSV와 같은 자료다. 중복 합산하지 않았다.',
          f'골든셋 {len(golden)}문항(검증 {sum(g["verified"] for g in golden)}개)은 AI 정답 평가 자료다. 기존에 확보한 공시 HTML·뷰어·스냅샷에도 대응하는 자동 예측 라벨이 없어 100건 검수 입력으로 사용하지 않았다.',
          '상위 폴더 CSV는 기업51행·기업별 재무정보711행·주가933행·지수933행이다. 컬럼상 공시 분류 결과가 아니다. financial_agent.ipynb(8셀)에서도 분류 결과 셀은 찾지 못했다. 상위 ZIP은 기존 공시피처 CSV 패키지다.',
          '프로젝트 전체를 ignore 규칙 적용 없이 검색했다. data/, dart_data/, meta/ 수집 결과 폴더 및 filings_all.csv/filings_selected.csv/수집 manifest.json/summary_counts.csv는 발견하지 못했다. .gitignore가 수집 데이터를 제외하므로 리포에 없다는 사실만으로 팀 전체가 수집을 실행하지 않았다고 결론내릴 수 없다.', '',
          '## 검수·통계 상태','',
          '- 기존 분류 / 검수 결과 / 올바른 분류 / 판단 근거 / 원문 링크: 실제 대상100개가 없어 건별 기록을 생성하지 않았다.',
          '- 유형별 오류 건수·오류율·혼동행렬: 산출 불가(N/A). 검수0건을 오류0건 또는 정확도100%로 표시하지 않았다. JSON에도 null로 기록했다.',
          '- 반복 오류 분석: 실제 오분류 사례가 없어 수행하지 않았다. 코드상 가능성을 관찰된 반복 오류로 보고하지 않았다.',
          '- 개별 원문 미확인 보류와 입력파일 부재 보류는 다르다. 현재는 검수 모집단·예측 라벨 자체가 없어 선정 전 단계에서 보류다.', '',
          '## 필요한 입력','',
          '1. 기존 수집 결과의 meta/filings_all.csv 또는 meta/filings_selected.csv. 고유 공시 접수번호 기준 최소100건의 기존 예측이 필요하다. 중복 접수번호와 원공시/정정본을 구분한다. 제외/기타의 누락도 검수하려면 all 파일이 필요하고, selected만 제공되면 수집 대상 내부 분류에 한정한다.',
          '2. 필수 컬럼: rcept_no, corp_code 또는 stock_code, corp_name, report_nm, rcept_dt, group, category. selected/is_correction/tags/withdrawn이 있으면 원래 값 그대로 포함한다. 접수번호·코드는 문자열로 보존한다. 이미 존재하는 다른 형식이면 원본과 컬럼 설명으로 대체할 수 있다.',
          '3. 해당 실행의 manifest.json(category_rules, exclude_rules 포함) 또는 실행 코드 버전/커밋 및 기존 확정 기준 문서. 현재16개 코드 규칙과 당시 예측에 사용한 버전이 일치하는지 확인하기 위한 자료다.',
          '4. 원문 raw/docs/{corp_code}/{rcept_no}.zip 또는 공시별 DART/KIND 공식 원문 링크. 링크로 접근 가능한 경우 별도 원문 ZIP은 필수가 아니다. KIND 번호와 DART 접수번호는 임의 연결하지 않는다.',
          '입력이 확보되면 기존 유형을 유지해100개 접수번호를 고정하고, 건별 원문 확인·오류/일치/보류 기록 후 확인 완료 건만으로 혼동행렬과 오류 통계를 작성한다. 이번에는 수집·새 분류 실행·라벨 생성·CAR 작업을 수행하지 않았다.', '',
          '## 산출물·보존','',
          '추가: eval/inspect_classification_review.py, eval/classification_review/input_inventory.json, eval/classification_review/status.md.',
          '원본 CSV7개·XLSX·분류기·골든셋·채점 규칙·score.py의 실행 전후 SHA-256 일치를 확인했다. 기존 파일은 변경하지 않았다.',
          '재현: 프로젝트 루트에서 python eval/inspect_classification_review.py. 세부 컬럼·행 수·기존 정규식·원본 해시는 input_inventory.json 참조.', '']
    (OUT/'status.md').write_text('\n'.join(L),encoding='utf-8')
    print(json.dumps(dict(status=inventory['status'],existing_classification_rows=inventory['local_classifier_output_rows'],
                          rule_count=len(definitions['CATEGORY_RULES']),reviewed=0,original_files_unchanged=True),ensure_ascii=False))


if __name__=='__main__':
    main()
