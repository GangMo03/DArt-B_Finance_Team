"""Three-rule amendment; immutable inputs and historical records are backed up."""
from pathlib import Path
import hashlib
import json
import shutil

HERE=Path(__file__).resolve().parent
REV=HERE/'revisions/20261112_num_011_013_rules'
IDS={f'num-{i:03}' for i in range(11,14)}

def main():
    REV.mkdir(exist_ok=False)
    for name in ['scoring_rules.json','score.py','test_scoring.py','test_fact_rules.py',
                 'test_fact_006_010_rules.py','test_num_rules.py','test_num_003_010_rules.py','complete_general_golden.py']:
        shutil.copyfile(HERE/name,REV/name)
    protected=[HERE/'golden_set.jsonl',HERE/'score.py',*(HERE.parent/'research/disclosure_features').glob('*.csv'),
               *(HERE.parent/'src').rglob('*'),*(HERE/'classification_review').rglob('*')]
    hashes={p.relative_to(HERE.parent).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
            for p in protected if p.is_file() and '__pycache__' not in str(p)}
    (REV/'protected_sha256.json').write_text(json.dumps(hashes,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    data=json.loads((HERE/'scoring_rules.json').read_text(encoding='utf-8'));rules=data['items']
    concise={11:['타법인 증권 취득자금이 더 큽니다.','타법인 증권 취득자금이 시설자금보다 큽니다.'],
             12:['한화오션의 신주 수가 더 많습니다.','한화오션의 신주 수가 삼성SDI보다 많습니다.']}
    for i,answers in concise.items():
        r=rules[f'num-{i:03}'];r['accepted_answers'].extend(answers)
        r['numbers_optional_answers']=answers
    rules['num-011']['accepted_answers'].extend([
        '타법인 증권 취득자금 13008.4억원이 시설자금 3541억원보다 큽니다.',
        '타법인 증권 취득자금 1.30084조원이 시설자금 0.3541조원보다 큽니다.'])
    rules['num-011']['statement_forms']=[dict(
        pattern=r'(?:(?P<company>삼성sdi|삼성전자|한화오션)의)?(?:(?P<date>\d{4}-\d{2}-\d{2})공시상)?타법인증권취득자금(?P<securities>\d+(?:\.\d+)?(?:조원|억원|원))이시설자금(?P<facility>\d+(?:\.\d+)?(?:조원|억원|원))보다(?P<direction>큽니다|작습니다|크다|작다)',
        expected_groups=dict(company=[None,'삼성sdi'],date=[None,'2025-05-19'],securities=['1300840000000원','13008.4억원','1.30084조원'],facility=['354100000000원','3541억원','0.3541조원'],direction=['큽니다','크다']),
        reason='05-19 확정 발행가 기준 자금조달 목적별 계획액·기업·단위·비교 방향')]
    rules['num-011']['required_relations']='타법인 증권 취득자금이 시설자금보다 큼. 수치 기재 시 각각 1,300,840,000,000원/354,100,000,000원. 실제 집행액이 아닌 증자 자금 용도.'
    rules['num-012']['accepted_answers'].extend([
        '한화오션 8948.55만주가 삼성SDI 1182.1만주보다 많습니다.',
        '한화오션 0.894855억주가 삼성SDI 0.11821억주보다 많습니다.'])
    rules['num-012']['statement_forms']=[dict(
        pattern=r'한화오션(?:(?P<hanwha_date>\d{4}-\d{2}-\d{2})공시의)?(?P<hanwha>\d+(?:\.\d+)?(?:만주|억주|주))가삼성sdi(?:(?P<sdi_date>\d{4}-\d{2}-\d{2})공시의)?(?P<sdi>\d+(?:\.\d+)?(?:만주|억주|주))보다(?P<direction>많습니다|적습니다|많다|적다)(?:\.(?P<state>발행예정|발행완료)신주수입니다)?',
        expected_groups=dict(hanwha_date=[None,'2023-08-23'],sdi_date=[None,'2025-05-19'],hanwha=['89485500주','8948.55만주','0.894855억주'],sdi=['11821000주','1182.1만주','0.11821억주'],direction=['많습니다','많다'],state=[None,'발행예정']),
        reason='서로 다른 증자의 신주 수·기업·당시 공시일·발행예정/완료·대소관계')]
    rules['num-012']['required_relations']='한화오션 신주 수가 삼성SDI보다 많음. 수량 기재 시 2023-08-23 89,485,500주 / 2025-05-19 11,821,000주. 서로 다른 증자 사건이며 실제 발행완료를 뜻하지 않음.'
    rules['num-013']['accepted_answers'].extend([
        '2026-07-09는 미확정이므로 확정 계약금액을 기입하지 않습니다. 2026-09-08 확정 공시의 계약금액은 4,697,159,508,000원입니다. 계약일은 2026-09-07이고 공개일은 2026-09-08입니다.',
        '2026-07-09는 미확정이므로 확정 계약금액을 기입하지 않습니다. 2026-09-08 확정 공시의 계약금액은 4.697159508조원입니다. 계약일은 2026-09-07이고 공개일은 2026-09-08입니다.',
        '7월 9일에는 미확정으로 확정액을 기입하지 않습니다. 9월 8일 확정 공시금액은 4,697,159,508,000원이며 계약일은 9월 7일입니다.'])
    rules['num-013']['statement_forms']=[dict(
        pattern=r'(?P<early_date>\d{4}-\d{2}-\d{2})는(?P<early_state>미확정|확정)이므로확정계약금액을(?P<entry>기입하지않습니다|기입합니다)\.(?P<confirmed_date>\d{4}-\d{2}-\d{2})확정공시의계약금액은(?P<amount>\d+(?:\.\d+)?(?:조원|억원|원))입니다\.계약일은(?P<contract_date>\d{4}-\d{2}-\d{2})이고공개일은(?P<publication_date>\d{4}-\d{2}-\d{2})입니다',
        expected_groups=dict(early_date=['2026-07-09'],early_state=['미확정'],entry=['기입하지않습니다'],confirmed_date=['2026-09-08'],amount=['4697159508000원','46971.59508억원','4.697159508조원'],contract_date=['2026-09-07'],publication_date=['2026-09-08']),
        reason='미확정/확정 단계·금액 기입 가능 여부·공시금액 및 계약일/공개일 대응')]
    rules['num-013']['required_relations']='07-09 미확정 단계는 확정액 기입 불가; 09-08 확정 공시금액 4,697,159,508,000원; 계약일 09-07/공개일 09-08. 공시금액은 향후 변동 가능하며 실제 집행 완료액이 아님.'
    encoded=json.dumps(data,ensure_ascii=False,indent=2)+'\n'
    (HERE/'scoring_rules.json').write_text(encoded,encoding='utf-8')
    (REV/'approved_scoring_rules.json').write_text(encoded,encoding='utf-8')

if __name__=='__main__':main()
