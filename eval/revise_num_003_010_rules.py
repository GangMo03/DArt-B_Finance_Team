"""Scoped, reproducible rule amendment. Does not alter golden/source data."""
from pathlib import Path
import hashlib
import json
import shutil

HERE = Path(__file__).resolve().parent
REV = HERE / 'revisions/20261112_num_003_010_rules'
IDS = {f'num-{i:03}' for i in range(3, 11)}

def main():
    REV.mkdir(exist_ok=False)
    for name in ['scoring_rules.json', 'score.py', 'test_scoring.py', 'test_fact_rules.py',
                 'test_fact_006_010_rules.py', 'test_num_rules.py', 'complete_general_golden.py']:
        shutil.copyfile(HERE / name, REV / name)
    paths = [HERE / 'golden_set.jsonl', * (HERE.parent / 'research/disclosure_features').glob('*.csv'),
             * (HERE.parent / 'src').rglob('*'), * (HERE / 'classification_review').rglob('*')]
    protected = {str(p.relative_to(HERE.parent)).replace('\\','/'): hashlib.sha256(p.read_bytes()).hexdigest()
                 for p in paths if p.is_file() and '__pycache__' not in str(p)}
    (REV / 'protected_sha256.json').write_text(json.dumps(protected, indent=2, ensure_ascii=False), encoding='utf-8')
    data = json.loads((HERE / 'scoring_rules.json').read_text(encoding='utf-8'))
    rules = data['items']
    def add(i, *answers, concise=False):
        r = rules[f'num-{i:03}']
        r['accepted_answers'].extend(a for a in answers if a not in r['accepted_answers'])
        if concise:
            r.setdefault('numbers_optional_answers', []).extend(answers)
    def form(i, pattern, expected, reason):
        rules[f'num-{i:03}'].setdefault('statement_forms', []).append(dict(
            pattern=pattern, expected_groups=expected, reason=reason))
    add(3, '주주환원 목적 금액이 더 큽니다.', '주주환원 목적의 금액이 보상 목적보다 큽니다.', concise=True)
    add(4, '아니요. 조달 계획은 오히려 축소됐습니다.', '조달 계획은 확대되지 않고 축소됐습니다.', concise=True)
    add(5, '11월 26일 신재생 계약의 금액이 더 큽니다.', '신재생 계약의 금액이 데이터센터 계약보다 큽니다.', concise=True)
    add(6, '공개매수가가 인상됐습니다.', '10월 11일 공개매수가가 10월 2일보다 높습니다.', concise=True)
    add(6, '공개매수가는 83만원에서 89만원으로 인상됐습니다.')
    form(6, r'공개매수가는(?:(?P<first_date>\d{4}-\d{2}-\d{2})의)?(?P<first>\d+(?:\.\d+)?(?:만원|원|억원))에서(?:(?P<second_date>\d{4}-\d{2}-\d{2})의)?(?P<second>\d+(?:\.\d+)?(?:만원|원|억원))으로(?P<direction>인상됐습니다|인하됐습니다|인상됐다|인하됐다)',
         dict(first_date=[None,'2024-10-02'], second_date=[None,'2024-10-11'], first=['830000원','83만원'], second=['890000원','89만원'], direction=['인상됐습니다','인상됐다']),
         '공개매수 예정가격의 날짜·주당 가격·인상 방향')
    add(7, '같은 범위가 아닙니다. 회사 자체 취득예정은 3,623,075주이고 Troika 포함 공동 공개매수 예정은 최대 4,140,657주입니다. 비율 분모는 발행주식총수 20,703,283주입니다.')
    form(7, r'같은범위가아닙니다\.회사자체(?P<state>취득예정|실제취득)은(?P<company>\d+)주이고troika포함공동공개매수(?P<joint_state>예정|완료)은(?P<bound>최대|최소)(?P<joint>\d+)주입니다\.비율분모는발행주식총수(?P<denominator>\d+)주입니다',
         dict(state=['취득예정'],company=['3623075'],joint_state=['예정'],bound=['최대'],joint=['4140657'],denominator=['20703283']),
         '회사/공동 범위·예정/실제·최대 수량 및 비율 분모 구분')
    add(8, '해외법인 포함 총액이 본사 계약액보다 큽니다.', '사우디 법인 계약분을 포함한 전체 계약금액이 본사 계약액보다 큽니다.', concise=True)
    add(8, '본사 계약액 24865.79757834억원보다 사우디 법인 포함 총액 약 47000억원이 큽니다. 본사 계약액은 총액에 포함됩니다.')
    form(8, r'본사계약액(?P<parent>\d+(?:\.\d+)?(?:조원|억원|원))보다사우디법인포함총액약(?P<total>\d+(?:\.\d+)?(?:조원|억원|원))이(?P<direction>큽니다|작습니다)\.본사계약액은총액에(?P<scope>포함됩니다|포함되지않습니다)',
         dict(parent=['2486579757834원','24865.79757834억원','2.486579757834조원'],total=['4700000000000원','47000억원','4.7조원'],direction=['큽니다'],scope=['포함됩니다']),
         '본사 정확액과 해외법인 포함 약 총액; 부분/전체 중복 합산 방지')
    add(9, '확정 구매는 40대이며 옵션은 10대입니다.', '확정 구매 40대가 옵션 10대보다 많습니다.')
    form(9, r'확정구매(?P<firm>\d+)대가옵션(?P<option>\d+)대보다(?P<direction>많습니다|적습니다)',
         dict(firm=['40'],option=['10'],direction=['많습니다']), '확정과 옵션 수량 및 비교 방향')
    add(10, 'HD현대중공업의 비율이 더 큽니다.', 'HD현대중공업의 매출액 대비 비율이 LS ELECTRIC보다 큽니다.', concise=True)
    add(10, 'HD현대중공업 16.96%가 LS ELECTRIC 2.92%보다 큽니다.', 'HD현대중공업 1696bp가 LS ELECTRIC 292bp보다 큽니다.')
    form(10, r'hd현대중공업(?P<hd>\d+(?:\.\d+)?(?:%|bp))가lselectric(?P<ls>\d+(?:\.\d+)?(?:%|bp))보다(?P<direction>큽니다|작습니다)(?:\.각각(?P<hd_year>\d{4})년과(?P<ls_year>\d{4})년연결매출기준입니다)?',
         dict(hd=['16.96%','1696bp'],ls=['2.92%','292bp'],direction=['큽니다'],hd_year=[None,'2022'],ls_year=[None,'2024']),
         '기업별 비율·방향 및 명시한 분모 연도; bp는 1bp=0.01%p')
    # Explanatory fields remain explanatory; operational matching is above.
    for i, text in {3:'비교 결론: 주주환원 목적이 더 큼. 수치 기재 시 계획 약 7000억/3000억.',
                    4:'주주배정 조달 계획 축소. 수치·날짜를 기재하면 기존 정확한 대응 필수.',
                    5:'11-26 신재생 계약이 더 큼. 금액·다른 계약을 기재하면 정확해야 함.',
                    6:'10-02 대비 10-11 공개매수가 인상. 가격 기재 시 주당 83만→89만원.',
                    7:'회사 예정/공동 최대 예정 수량과 발행주식총수 분모 필수; 근사 비율은 선택.',
                    8:'해외법인 포함 전체가 본사 계약액보다 큼. 기재 시 본사 포함 범위와 약 총액 구분.',
                    9:'확정 40대와 옵션 10대의 대응. 옵션을 확정 수량으로 합산 불가.',
                    10:'HD현대중공업 비율이 더 큼. 비율·분모연도를 기재하면 정확한 대응 필수.'}.items():
        rules[f'num-{i:03}']['required_relations'] = text
    encoded = json.dumps(data, ensure_ascii=False, indent=2)+'\n'
    (HERE / 'scoring_rules.json').write_text(encoded, encoding='utf-8')
    (REV / 'approved_scoring_rules.json').write_text(encoded, encoding='utf-8')

if __name__ == '__main__':
    main()
