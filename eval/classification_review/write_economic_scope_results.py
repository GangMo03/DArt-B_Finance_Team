"""Assemble explicit source-based scope judgments and validate the 20-row result."""
import csv
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import zipfile
from datetime import datetime

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
OUT = HERE / 'economic_scope_20'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def dump(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')


def main():
    selection = json.loads((OUT/'selection.json').read_text(encoding='utf-8'))
    manifest = json.loads((OUT/'selection_manifest.json').read_text(encoding='utf-8'))
    notes = json.loads((OUT/'scope_review_notes.json').read_text(encoding='utf-8'))
    decisions = {r['rcept_no']:r for r in notes['items']}
    assert len(selection)==len(decisions)==20
    protected = dict(manifest['protected_sha256'])
    # Existing final type-review products and submission are additionally protected.
    for p in (HERE/'review_100').glob('*final*'):
        if p.is_file(): protected[str(p.relative_to(PROJECT))]=sha(p)
    for p in (HERE/'review_100/submission_audit').glob('*'):
        if p.is_file(): protected[str(p.relative_to(PROJECT))]=sha(p)
    submission = PROJECT/'_workspace/p2_혁진_유형라벨검수.md'
    protected[str(submission.relative_to(PROJECT))]=sha(submission)
    assert all(sha(PROJECT/p)==value for p,value in protected.items())
    with (PROJECT/'research/disclosure_features/feature_dictionary.csv').open(encoding='utf-8-sig',newline='') as stream:
        dictionary=list(csv.DictReader(stream))
    scope_def=next(r for r in dictionary if r['피처명']=='economic_scope')
    existing_values=scope_def['정의·추출 규칙'].split('/')
    allowed=existing_values+[scope_def['누락/예외']]
    assert allowed==['상장사','자회사','계열사','프로젝트 전체','간접','UNKNOWN']
    dump(OUT/'scope_definition.json',{
        'source':'research/disclosure_features/feature_dictionary.csv','source_sha256':sha(PROJECT/'research/disclosure_features/feature_dictionary.csv'),
        'source_row':scope_def,'allowed_values':allowed,
        'contract_amount_scope_source':next(r for r in dictionary if r['피처명']=='contract_amount_scope'),
        'operational_interpretation_status':'이번 원문 판정의 운용 해석이다. 기존에 승인된 상세 규칙이라고 주장하지 않는다.',
        'interpretation':{
            '상장사':'선정 행의 신고 상장사 자체의 계약·투자 금액. 확정매출·실제 지급액이라는 뜻은 아님.',
            '자회사':'원문에 명시된 자회사 또는 다단계 자회사에 귀속. 원문 공시 용어이며 회계상 종속회사 여부와 동일시하지 않음.',
            '계열사':'직접 신고회사 외의 계열사 귀속이 명시되고 원문상 자회사로 특정되지 않은 경우.',
            '프로젝트 전체':'여러 법인 또는 참여자를 포괄하는 프로젝트 전체 금액임이 확인되고 당사 직접 지분 금액과 다른 경우.',
            '간접':'직접 계약·투자 당사자가 아닌 지분보유·수혜 등 간접 노출 금액.',
            'UNKNOWN':'원문 접근 불가 또는 금액의 귀속·지분 범위가 불명확. 두 사유는 verification_status로 분리.'}})
    rows=[]
    evidence_dir=OUT/'evidence_text';evidence_dir.mkdir(exist_ok=True)
    for rank, filing in enumerate(selection,1):
        receipt=filing['rcept_no']; note=decisions[receipt]
        if filing['cached_official_body']:
            folder=HERE/'review_100/originals'/receipt
            source=json.loads((folder/'source.json').read_text(encoding='utf-8'))
            body=source['bodies'][0];path=HERE/'review_100'/body['file']
            assert sha(path)==body['sha256']
            text=path.with_suffix('.txt').read_text(encoding='utf-8')
            official=body['url'];source_kind='DART_public_viewer_cache';archive_member='';xml_sha=''
        else:
            files=list((OUT/'document_api').glob('*/'+receipt+'/source.json'))
            assert len(files)==1
            source=json.loads(files[0].read_text(encoding='utf-8'));path=Path(source['zip_file'])
            assert sha(path)==source['sha256']
            member=source['members'][0];archive_member=member['zip_member'];xml_sha=member['xml_sha256']
            with zipfile.ZipFile(path) as archive:
                assert hashlib.sha256(archive.read(archive_member)).hexdigest()==xml_sha
            text=Path(member['text_file']).read_text(encoding='utf-8')
            official=source['viewer_url'];source_kind='OpenDART_document_xml_zip'
            # Style declarations precede some HTML-based API documents; retain only body text in the review copy.
            company_marker=filing['corp_name']+'/'
            if company_marker in text:text=text[text.index(company_marker):]
        assert note['economic_scope'] in allowed
        assert note['evidence'] in text, receipt+': quoted evidence missing'
        amount_label='계약금액' if filing['category']=='공급계약' else '투자금액'
        amount_string=f"{note['amount_krw']:,}"
        assert re.search(amount_label+r'\s*\(원\)\s*'+re.escape(amount_string),text),receipt+': amount field mismatch'
        assert len(text)>100 and text.count('\ufffd')<3
        evidence_file=evidence_dir/(receipt+'.txt');evidence_file.write_text(text,encoding='utf-8')
        resolved=note['economic_scope']!='UNKNOWN'
        row={
            'priority_rank':rank,'category_priority_rank':filing['category_priority_rank'],
            'rcept_no':receipt,'company':filing['corp_name'],'stock_code':filing['stock_code'],
            'published_date':filing['rcept_dt'],'disclosure_type':filing['category'],'report_name':filing['report_nm'],
            'is_correction':filing['is_correction'],'reported_amount_krw':note['amount_krw'],
            'amount_field':amount_label,'amount_status':note['amount_status'],'amount_basis':note['amount_basis'],
            'economic_scope':note['economic_scope'],'contract_amount_scope':note['amount_scope'],
            'attributable_legal_entity':note['attributable_entity'],
            'listed_company_direct_amount_krw':note['amount_krw'] if note['economic_scope']=='상장사' else '',
            'subsidiary_amount_krw':note['amount_krw'] if note['economic_scope']=='자회사' else '',
            'accounting_consolidation_status':'미판정; 원문 자회사 표현만 사용' if note['economic_scope']=='자회사' else '해당 범위 판정에 미사용',
            'source_access_status':'원문확인','verification_status':'원문확인_범위확정' if resolved else '원문확인_범위불명확',
            'scope_verified':resolved,'amount_field_checked':True,'amount_is_actual_cash_paid':False,
            'scope_unknown_reason':note['reason'] if not resolved else '',
            'judgment_basis':note['reason'],'source_locator':note['locator'],'evidence_quote':note['evidence'],
            'boundary_and_double_count_note':note['boundary_note'],'option_note':note['option_note'],
            'option_amount':note.get('option_amount',''),'option_currency':note.get('option_currency',''),
            'option_added_to_reported_amount':False,
            'economic_event_group':note.get('economic_event_group',receipt),
            'duplicate_with_receipts':note.get('duplicate_with',''),
            'official_url':official,'dart_viewer_url':'https://dart.fss.or.kr/dsaf001/main.do?rcpNo='+receipt,
            'api_endpoint':'https://opendart.fss.or.kr/api/document.xml' if source_kind=='OpenDART_document_xml_zip' else '',
            'source_kind':source_kind,'local_original':str(path.relative_to(PROJECT)),
            'source_sha256':sha(path),'zip_member':archive_member,'xml_sha256':xml_sha,
            'local_evidence_text':str(evidence_file.relative_to(PROJECT)),
            'reviewer':'Codex (AI; 사람 최종 승인과 별개)','checked_date':'2026-11-09'}
        rows.append(row)
    assert len({r['rcept_no'] for r in rows})==20
    with (OUT/'economic_scope_review.csv').open('w',encoding='utf-8-sig',newline='') as stream:
        writer=csv.DictWriter(stream,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)
    dump(OUT/'economic_scope_review.json',rows)
    by_receipt={r['rcept_no']:r for r in rows}
    assert all(r['listed_company_direct_amount_krw']=='' for r in rows if r['economic_scope'] in ('자회사','UNKNOWN','프로젝트 전체','계열사','간접'))
    pair=[by_receipt[x] for x in ('20261020800226','20261020800232')]
    assert pair[0]['economic_event_group']==pair[1]['economic_event_group'] and pair[0]['reported_amount_krw']==pair[1]['reported_amount_krw']
    assert pair[0]['attributable_legal_entity']==pair[1]['attributable_legal_entity']=='에이치디현대삼호(주)'
    assert all(r['economic_scope']=='자회사' for r in pair)
    engine=by_receipt['20250326801703'];assert engine['reported_amount_krw']==558668865000 and engine['option_amount']==77990000 and not engine['option_added_to_reported_amount']
    electric=by_receipt['20250120800389'];assert electric['reported_amount_krw']==211800000000 and electric['listed_company_direct_amount_krw']==211800000000
    cap=by_receipt['20260729801014'];assert cap['economic_scope']=='자회사' and cap['amount_status']=='ANNOUNCED' and not cap['amount_is_actual_cash_paid']
    assert by_receipt['20260928800431']['amount_status']=='ESTIMATED'
    assert by_receipt['20260722800836']['amount_status']=='ANNOUNCED'
    counts=Counter(r['economic_scope'] for r in rows)
    preserved={p:sha(PROJECT/p)==v for p,v in protected.items()};assert all(preserved.values())
    validation={'date':'2026-11-09','selected':20,'unique_receipts':20,'economic_scope_filled':20,
                'official_originals_reviewed':20,'scope_confirmed':sum(r['scope_verified'] for r in rows),
                'scope_unknown_after_original_review':sum(r['economic_scope']=='UNKNOWN' for r in rows),
                'original_unavailable':0,'scope_counts':dict(counts),
                'original_amount_fields_matched':20,'all_scope_quotes_present':True,
                'subsidiary_or_unknown_as_parent_direct_amount':0,'options_added_to_base_amount':0,
                'known_duplicate_pair':['20261020800226','20261020800232'],
                'checks':['20 unique receipts and nonempty allowed scope values','quoted scope evidence in official body',
                          'amount matches contract/investment amount field','original HTML/ZIP and ZIP member hash',
                          'no parent direct amounts for subsidiary or unknown scope','same contract parent/child duplicate warning',
                          'GE option and List price separated','domestic and US factory plans separated',
                          'approval cap, estimated supply amount, revised investment total separated'],
                'all_protected_files_unchanged':all(preserved.values()),'protected_sha256_before':protected,
                'protected_file_checks':preserved,'analysis_generated_at':datetime.now().astimezone().isoformat()}
    dump(OUT/'validation.json',validation)
    table='\n'.join('| '+ ' | '.join([str(r['priority_rank']),f"[{r['rcept_no']}]({r['official_url']})",r['company'],r['disclosure_type'],f"{r['reported_amount_krw']:,}",r['economic_scope'],r['attributable_legal_entity'],r['verification_status']])+' |' for r in rows)
    report=f'''# 계약금액 경제적 범위 검증 — 서혁진

이 문서가 답하는 질문: 선정 20개 공시의 금액은 신고 상장사·자회사·프로젝트 중 누구의 금액인가?

검토일 2026-11-09, 검토자 Codex(AI), 사람 최종 승인과 별개.

**20건 모두 economic_scope 입력, 공식 본문 확인 20건. 범위 확정 18건(상장사 7·자회사 11), 원문 확인 후 범위 불명확 UNKNOWN 2건, 원문 미접근 0건.** UNKNOWN 2건을 범위 검증 완료로 세지 않았다.

## 기존 정의와 선정

기존 `research/disclosure_features/feature_dictionary.csv`의 economic_scope 값(상장사/자회사/계열사/프로젝트 전체/간접, 누락·예외 UNKNOWN) 및 contract_amount_scope(전체 프로젝트/본사/자회사/연결)를 그대로 사용했다. 상세 운용 해석은 이번 작업에서 명확히 한 것으로, 기존 팀 승인 문서인 것처럼 주장하지 않는다. [scope_definition.json](scope_definition.json)에 원래 행·해시·운용 해석을 구분했다.

범위의 기준점은 **각 행의 신고 상장사**다. 실제 계약자가 상장된 자회사여도 신고 모회사 직접 귀속으로 바꾸지 않는다. 자회사 값은 원문의 주요경영사항신고 용어이며 회계상 연결 종속회사로 단정하는 값이 아니다. 보유지분을 곱한 금액이나 연결매출 기여도는 계산하지 않았다.

기존 목록의 공급계약 1,510건·시설투자 85건, 총 1,595건을 추출했다. 코드의 기존 정렬은 corp_code→rcept_dt→rcept_no 오름차순이며 경제적 우선순위가 아니다. 별도의 상위20 기준·업무 지시서 원본 전체는 로컬에서 찾지 못해 앞서 고정한 선정 목록을 재사용했다. 이는 금액 상위20을 뜻하지 않는다.

재현 기준: 두 유형 각각 10건. 유형 안에서 기존 공식 본문 캐시 우선→자회사 신고 제목 우선→최초공시 우선→공개일 내림차순→기업코드·접수번호 오름차순이다. 당시 캐시 여부는 selection.json에 고정되어 있다. 가용 원문 재사용과 귀속 혼동 위험 검토를 위한 편의·진단 표본이며 모집단 대표 표본이 아니다. 추출 후보는 candidates.csv, 선정 목록과 기준은 selection.json·selection_manifest.json에 보존했다.

공식 원문 10건은 기존 DART 본문 캐시를 읽었고, 웹뷰어 실패 이력이 있던 나머지10건만 OpenDART document.xml API **10회**로 ZIP을 받았다. 목록 재수집은 0회다. API 키는 로컬 숨김 입력 후 메모리에서만 전달·제거했으며 파일·로그·명령줄·Git에 저장하지 않았다. DART 원문을 모두 확보해 KIND 대응번호를 추정하거나 새로 연결하지 않았다.

## 핵심 판단 및 보류

- `20261020800226`과 `20261020800232`는 신고 모회사가 다르지만 최종 계약자 HD현대삼호, HMM 상대, 컨테이너선6척, 계약일·기간·금액이 같은 계약이다. 두 행은 유지하고 동일 economic_event_group 및 상호 중복 경고를 기록했다. 합산하면 중복이다. `20261020800229`의 HD현대중공업2척은 별도 법인·계약이다.
- SK→SK이노베이션→SK에너지의 석유류 계약은 최종 법인 SK에너지에 귀속한다. 2조2,070억여원은 입찰물량·직전1년 매출 기반 추정액이며 실제 판매·유가·환율에 따라 달라진다. '공동구매'만으로 전체 공급자 프로젝트 합계라고 판정하지 않았다.
- 대한항공의 558,668,865,000원은 예비 엔진 확정8대의 GE List가격 환산 계획액이다. 옵션2대 USD77,990,000은 별도 열에 기록하고 더하지 않았다. 확정 수량과 실제 지급금액의 확정 여부를 구분했다.
- HD현대일렉트릭 211,800,000,000원과 원문의 '상기 투자건 이외' 해외법인 약1,850억원 계획을 분리했다. LG유플러스 AIDC 1,348,900,000,000원은 예상금액130% 수준의 승인한도, SK하이닉스 PT7 7,093,100,000,000원은 증액 후 총액이다. 한도를 실지출로 보거나 증액분을 역산하지 않았다.
- 삼성물산 `20241126800044`와 현대건설 `20230725800160`은 공시 금액·계약자·원문을 확인했지만 '총 공사금액'과 회사별 직접 지분금액이 분리돼 있지 않아 **UNKNOWN**이다. 총액이라는 단어만으로 프로젝트 전체로 확정하거나 이를 본사 직접 금액으로 지정하지 않았다. 귀속 범위가 명시된 공동수급·당사지분 원문이 추가로 필요하다. 접근 실패가 아니라 원문 확인 후 범위 보류다.
- 상장사의 자체 선박·Fab·시설 묶음 투자 '총액'은 여러 법인 전체 프로젝트 금액을 뜻하는 것이 아니다. 기존 허용값을 채우려는 목적으로 프로젝트 전체·계열사·간접 사례를 만들어 넣지 않았다. 해당 확정 범주 표본은 이번20건에 0건이다.

## 검토표

금액은 공시의 원 단위 값이다. 단순합계 금지. 각 금액의 환율·반올림·VAT·계획/추정/한도 여부와 원문 위치는 CSV에 기록했다. 원문확인_범위불명확은 scope_verified=false다.

| 순위 | 공시번호·공식 링크 | 신고기업 | 유형 | 공시금액(원) | economic_scope | 귀속 법인 | 검증 상태 |
|---|---|---|---|---:|---|---|---|
{table}

## 실행 검증·보존

[economic_scope_review.csv](economic_scope_review.csv)는 Excel용 UTF-8 BOM CSV다. 20개 고유 접수번호·허용 범위값·금액 항목·인용문·원문 해시를 검사했고, 자회사/UNKNOWN을 모회사 직접 금액에 넣지 않는지, 동일계약 중복 경고·옵션 분리·해외투자 분리·승인한도 및 추정액 처리를 재점검했다. 결과는 [validation.json](validation.json)에 있다.

기존 골든셋·분류기·공시 목록/manifest·원본CSV·100건 유형 검수 최종 결과 및 제출 파일의 해시 일치를 확인했다. CAR 파일은 변경하지 않았다. 경제적 범위만 새 파일에 기록했으며, 100건 유형 검수나 골든셋의 verified는 변경하지 않았다. 20건 입력·원문 대조가 끝난 것과 경제적 범위 20건 전부 확정된 것은 구별한다.
'''
    (OUT/'review_report.md').write_text(report,encoding='utf-8')
    assert all(sha(PROJECT/p)==v for p,v in protected.items())
    print(json.dumps({k:validation[k] for k in ('economic_scope_filled','official_originals_reviewed','scope_confirmed','scope_unknown_after_original_review','original_unavailable','all_protected_files_unchanged')},ensure_ascii=False))


if __name__=='__main__':
    main()
