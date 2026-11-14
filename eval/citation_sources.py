"""Checked URL identity and required source groups; no live relevance inference."""
def check(g,citations,rule):
    required=rule.get('required_source_groups',[])
    if not required:return None
    checked={e['url'] for e in g.get('evidence',[]) if e.get('original_checked') and e.get('url')}
    if any(not set(group)<=checked for group in required):
        return None,'manual_review','필수 URL과 검증 evidence의 연결 미확인'
    if not citations:return None,'manual_review','내용 판정과 별개로 필수 공식 근거 인용 없음'
    supplied=set();unknown=[]
    for c in citations:
        if c in ('00000000000000','99999999999999'):
            return False,'incorrect','허위 placeholder 인용번호'
        if isinstance(c,str) and 'dart.fss.or.kr' in c:
            from urllib.parse import urlsplit
            if c.startswith('https://') and urlsplit(c).hostname!='dart.fss.or.kr':
                return False,'incorrect','공식 출처 위장 URL'
        if isinstance(c,str) and c in checked:supplied.add(c)
        else:unknown.append(c)
    missing=[group for group in required if not supplied.intersection(group)]
    if missing or unknown:
        return None,'manual_review','필수 관련 근거 미충족 또는 미확인/무관한 인용; 출처 문자열만으로 관련성 추정 안 함'
    return True,None,''

def required_citations(g):
    import score
    r=score.load_rules().get(g['id'],{})
    if r.get('fingerprint')==score.rubric_fingerprint(g) and r.get('required_source_groups'):
        return [group[0] for group in r['required_source_groups']]
    return g.get('must_cite',[]).copy()
