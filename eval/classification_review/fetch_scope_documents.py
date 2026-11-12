"""Fetch only selected uncached scope originals. API key stays in process memory."""
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import zipfile
from datetime import datetime
import requests
from lxml import etree

HERE = Path(__file__).resolve().parent
OUT = HERE / 'economic_scope_20'
API = 'https://opendart.fss.or.kr/api/document.xml'


def dump(p, obj):
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')


def main():
    key = os.environ.pop('DART_API_KEY', '').strip().strip('\"\'')
    run = OUT / 'document_api' / datetime.now().strftime('%Y%m%d_%H%M%S')
    run.mkdir(parents=True)
    state = {'started_at': datetime.now().astimezone().isoformat(), 'api_endpoint': API,
             'api_calls': 0, 'status': 'starting', 'attempts': [], 'key_saved': False}
    status_path = run / 'status.json'
    dump(OUT / 'document_api/latest_run.json', {'status_file': str(status_path.resolve())})
    if len(key)!=40 or not key.isascii() or not key.isalnum():
        state['status']='invalid_key_format_no_request';dump(status_path,state);return 2
    selection=json.loads((OUT/'selection.json').read_text(encoding='utf-8'))
    session=requests.Session()
    try:
        for row in selection:
            if row['cached_official_body']:
                continue
            receipt=row['rcept_no']
            # Successful earlier scope downloads are reused if this is rerun.
            existing=list((OUT/'document_api').glob('*/'+receipt+'/source.json'))
            if existing:
                print(receipt+': cached_scope_zip');continue
            item={'rcept_no':receipt,'company':row['corp_name'],'endpoint':API,
                  'viewer_url':'https://dart.fss.or.kr/dsaf001/main.do?rcpNo='+receipt}
            state['api_calls']+=1
            try:
                r=session.get(API,params={'crtfc_key':key,'rcept_no':receipt},timeout=(15,90))
                item['http_status']=r.status_code
                if r.status_code==200 and zipfile.is_zipfile(io.BytesIO(r.content)):
                    folder=run/receipt;folder.mkdir()
                    target=folder/'original.zip';target.write_bytes(r.content)
                    item.update({'status':'zip_saved_pending_scope_review','zip_file':str(target.resolve()),
                                 'sha256':hashlib.sha256(r.content).hexdigest(),'members':[]})
                    with zipfile.ZipFile(io.BytesIO(r.content)) as archive:
                        for idx,info in enumerate(archive.infolist()):
                            if info.is_dir() or not info.filename.lower().endswith(('.xml','.htm','.html')) or info.file_size>100_000_000:
                                continue
                            raw=archive.read(info)
                            tree=etree.fromstring(raw,etree.XMLParser(resolve_entities=False,no_network=True,recover=True))
                            if tree is None:continue
                            text=' '.join(' '.join(tree.itertext()).split())
                            text_file=folder/f'member_{idx:03}.txt';text_file.write_text(text,encoding='utf-8')
                            item['members'].append({'zip_member':info.filename,'xml_sha256':hashlib.sha256(raw).hexdigest(),
                                                    'text_file':str(text_file.resolve()),'characters':len(text)})
                    dump(folder/'source.json',item)
                else:
                    root=etree.fromstring(r.content,etree.XMLParser(resolve_entities=False,no_network=True,recover=True))
                    code=root.findtext('.//status') if root is not None else None
                    item.update({'status':'api_error','api_status':code if code and code.isdigit() else 'unparsed'})
            except requests.RequestException as exc:
                item.update({'status':'network_error','error_type':type(exc).__name__})
            except Exception as exc:
                item.update({'status':'processing_error','error_type':type(exc).__name__})
            state['attempts'].append(item);state['status']='fetching';dump(status_path,state)
            print(receipt+': '+item['status'],flush=True)
            if item.get('api_status') in ('010','011','012','020','100','101','800','901'):
                state['status']='blocked_auth_quota_or_service';dump(status_path,state);return 1
        state['status']='downloads_finished_not_scope_verified';dump(status_path,state);return 0
    finally:
        key=None;session.close()


if __name__=='__main__':
    try:sys.exit(main())
    except Exception as exc:
        print('Execution failed: '+type(exc).__name__);sys.exit(2)
