"""질문: 공식 DART/KIND 원문과 뷰어 응답을 재검토 가능한 파일로 보존하는가?

GET만 수행하며 공식 두 호스트만 허용한다. 원본은 덮어쓰지 않는다.
CLI: python eval/fetch_golden_sources.py URL [URL ...]
"""
import hashlib
import json
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit
from urllib.request import urlopen

OUT = Path(__file__).resolve().parent/'revisions/20261109_general_completion/sources'


def fetch(url):
    if urlsplit(url).hostname not in ('dart.fss.or.kr','kind.krx.co.kr') or not url.startswith('https://'):
        raise ValueError('Official HTTPS sources only')
    OUT.mkdir(parents=True,exist_ok=True)
    key=hashlib.sha256(url.encode()).hexdigest()[:16]
    target=OUT/(key+'.html')
    meta=OUT/(key+'.json')
    if meta.exists():
        return json.loads(meta.read_text(encoding='utf-8'))
    try:
        with urlopen(url,timeout=30) as response:
            data=response.read()
            final=response.url
        text=None
        for encoding in ('utf-8','cp949'):
            try:
                text=data.decode(encoding); break
            except UnicodeDecodeError:
                pass
        if text is None:
            raise ValueError('Unknown encoding')
        target.write_bytes(data)
        record=dict(url=url,final_url=final,file=target.name,sha256=hashlib.sha256(data).hexdigest(),
                    encoding=encoding,bytes=len(data),retrieved_date='2026-11-09')
        if 'disclsviewer.do' in url:
            record['doc_options']=re.findall(r"<option value=['\"]([^'\"]+)['\"][^>]*>([^<]+)",text)
        if 'viewer.js' in url:
            pos=text.find('function search(')
            record['search_function']=text[pos:pos+2500]
        meta.write_text(json.dumps(record,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        return record
    except Exception as error:
        # A transient failure is logged but not cached as a successful source.
        return dict(url=url,error=str(error),retrieved_date='2026-11-09')


if __name__=='__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    for url in sys.argv[1:]:
        print(json.dumps(fetch(url),ensure_ascii=False))
