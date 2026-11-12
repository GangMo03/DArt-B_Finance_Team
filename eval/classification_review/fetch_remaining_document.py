"""Fetch only the outstanding receipt (then existing reserves) via document.xml.

Prompt with getpass in a local console. Never logs keys or prepared request URLs.
Successful ZIP retrieval is NOT a completed independent classification review.
"""
import getpass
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
REVIEW = HERE / 'review_100'
OUT = REVIEW / 'document_api'
ENDPOINT = 'https://opendart.fss.or.kr/api/document.xml'


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def main():
    OUT.mkdir(exist_ok=True)
    stamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    run = OUT / stamp
    run.mkdir()
    state = {'started_at': datetime.now().astimezone().isoformat(), 'endpoint': ENDPOINT,
             'status': 'waiting_for_local_hidden_key', 'api_calls': 0, 'attempts': [],
             'key_saved': False, 'review_complete': False}
    status_path = run / 'status.json'
    write(OUT / 'latest_run.json', {'run': str(run.resolve()), 'status_file': str(status_path.resolve())})
    write(status_path, state)
    try:
        key = os.environ.pop('DART_API_KEY', None)
        if key is None:
            key = getpass.getpass('OpenDART API key (hidden; never saved): ')
        key = key.strip().strip('\"\'')
    except (EOFError, KeyboardInterrupt):
        state['status'] = 'cancelled_without_key'
        write(status_path, state)
        return 2
    if len(key) != 40 or not key.isascii() or not key.isalnum():
        state['status'] = 'invalid_key_format_no_request'
        write(status_path, state)
        print('Key format invalid. No request was made.')
        return 2
    selection = json.loads((REVIEW / 'selection.json').read_text(encoding='utf-8'))
    original = next(r for r in selection if r['rcept_no'] == '20240718000405')
    reserves = json.loads((REVIEW / 'reserve_selection.json').read_text(encoding='utf-8'))
    session = requests.Session()
    try:
        for row in [original] + reserves:
            receipt = row['rcept_no']
            attempt = {'rcept_no': receipt, 'company': row['corp_name'], 'report_name': row['report_nm'],
                       'endpoint': ENDPOINT, 'original_viewer_url': 'https://dart.fss.or.kr/dsaf001/main.do?rcpNo=' + receipt,
                       'is_reserve': receipt != original['rcept_no']}
            state['api_calls'] += 1
            try:
                response = session.get(ENDPOINT, params={'crtfc_key': key, 'rcept_no': receipt}, timeout=(15, 90))
                attempt['http_status'] = response.status_code
                if response.status_code != 200:
                    attempt['status'] = 'http_error'
                elif zipfile.is_zipfile(io.BytesIO(response.content)):
                    folder = run / receipt
                    folder.mkdir()
                    archive = response.content
                    path = folder / 'original.zip'
                    path.write_bytes(archive)
                    attempt.update({'status': 'zip_saved_pending_review', 'zip_file': str(path.resolve()),
                                    'sha256': hashlib.sha256(archive).hexdigest(), 'members': []})
                    with zipfile.ZipFile(io.BytesIO(archive)) as z:
                        for index, info in enumerate(z.infolist()):
                            if info.is_dir() or not info.filename.lower().endswith(('.xml', '.html', '.htm')):
                                continue
                            if info.file_size > 100_000_000:
                                continue
                            raw = z.read(info)
                            parser = etree.XMLParser(resolve_entities=False, no_network=True, recover=True)
                            tree = etree.fromstring(raw, parser)
                            if tree is None:
                                continue
                            text = ' '.join(' '.join(tree.itertext()).split())
                            target = folder / f'member_{index:03}.txt'
                            target.write_text(text, encoding='utf-8')
                            attempt['members'].append({'zip_member': info.filename, 'text_file': str(target.resolve()),
                                                       'characters': len(text), 'xml_sha256': hashlib.sha256(raw).hexdigest()})
                    state['status'] = 'zip_saved_pending_independent_review'
                    state['attempts'].append(attempt)
                    state['replacement_receipt_candidate'] = receipt if attempt['is_reserve'] else None
                    state['replacement_reason'] = 'Original API attempt failed; same excluded stratum reserve' if attempt['is_reserve'] else None
                    write(status_path, state)
                    print('Official ZIP saved for receipt ' + receipt + '. Independent body review is still required.')
                    return 0
                else:
                    # Save only the status code; no raw API error body or request URL.
                    parser = etree.XMLParser(resolve_entities=False, no_network=True, recover=True)
                    root = etree.fromstring(response.content, parser)
                    code = root.findtext('.//status') if root is not None else None
                    attempt.update({'status': 'api_error', 'api_status': code if code and code.isdigit() else 'unparsed'})
            except requests.RequestException as exc:
                attempt.update({'status': 'network_error', 'error_type': type(exc).__name__})
            except Exception as exc:
                attempt.update({'status': 'processing_error', 'error_type': type(exc).__name__})
            state['attempts'].append(attempt)
            state['status'] = 'attempting_original_or_existing_reserves'
            write(status_path, state)
            print(receipt + ': ' + attempt['status'])
            if attempt.get('api_status') in ('010', '011', '012', '020', '100', '101', '800', '901'):
                state['status'] = 'blocked_auth_quota_or_service'
                write(status_path, state)
                return 1
        state['status'] = 'no_zip_obtained'
        write(status_path, state)
        return 1
    finally:
        session.close()
        key = None


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception as exc:
        # Avoid tracebacks that might include a URL carrying authentication data.
        print('Execution failed: ' + type(exc).__name__)
        sys.exit(2)
