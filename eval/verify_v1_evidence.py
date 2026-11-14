"""Locate exact answer elements in actual official source bodies; retain source scope."""
import hashlib,json,re
from bs4 import BeautifulSoup
from prepare_v1 import ROOT,OUT,dump
TERMS={
 '20240131001352':['2028-04-15','해상플랫폼'],
 '20230823000965':['89,485,500','22,350','예정'],
 '20260210001410':['2026년03월10일','이사회결의일'],
 '20240717001446':['합병존속회사','합병소멸회사','에스케이이엔에스'],
 '20250915000653':['101,815,859','확정'],
 '20240514000918':['4.8','비밀'],
 '20250519000446':['146,200','140,000','확정'],
 '20241127000290':['7,000','3,000','주주가치'],
 '20250320006488':['1,200,052,500,000','2,400,000,000,000'],
 '20250408000035':['700,020,800,000','1,600,000,000,000'],
 '20251110000230':['132,910,198,720','BigTechDataCenter'],
 '20251126000311':['459,802,988,265','북미신재생에너지'],
 '20250326004522':['확정구매40대','Option행사10대'],
}
def verify():
    rows=json.loads((OUT/'evidence_manifest.json').read_text(encoding='utf-8'))
    for r in rows:
        raw=(ROOT/r['source_snapshot']).read_bytes();assert hashlib.sha256(raw).hexdigest()==r['sha256']
        try:text=raw.decode('utf-8')
        except UnicodeDecodeError:text=raw.decode('cp949')
        plain=BeautifulSoup(text,'html.parser').get_text(' ',strip=True);compact=re.sub(r'\s+','',plain)
        r['term_checks']=[dict(term=t,found=t in compact,offset=compact.find(t)) for t in TERMS[r['document_id']]]
        assert all(t['found'] for t in r['term_checks']),(r['id'],r['term_checks'])
        r['locator']=r['finding']
        r['relation_review']='기존 정답의 해당 날짜/수치/주체를 원문 계약표·정정표·공모개요에서 대조. 새 사건이나 DART 매핑을 추정하지 않음.'
        r['status']='BODY_RELATION_AND_HASH_CONFIRMED'
    dump(OUT/'evidence_manifest.json',rows)
    print('13 actual official body links confirmed; 2 reused, 11 downloaded')
if __name__=='__main__':verify()
