"""Optional extraction audit: exact values and order against unchanged original HTML."""
import hashlib,json,re
from eda_fixture import BASE,load
from prepare_v1 import ROOT
def verify():
    raw=(ROOT/'actual_eda.html').read_bytes();m=json.loads((BASE/'manifest.json').read_text(encoding='utf-8'))
    assert hashlib.sha256(raw).hexdigest()==m['original_html_sha256']
    original=json.loads(re.search(r'<script id="dataset"[^>]*>(.*?)</script>',raw.decode('utf-8'),re.S).group(1));d=load()
    for key in ['columns','companies','cutoff','config','price_columns']:assert d[key]==original[key],key
    assert d['rows']==[original['rows'][i] for i in m['row_positions']]
    assert d['prices']==[original['prices'][i] for i in m['price_positions']]
    assert d['receipt_universe']==[r[0] for r in original['rows']]
    for key,v in d['metadata'].items():assert v==original['metadata'][key]
    print('Original HTML SHA and every selected row/price/metadata value/order verified')
if __name__=='__main__':verify()
