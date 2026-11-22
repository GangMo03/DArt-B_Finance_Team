"""OpenDART 공식 API(document.xml)로 원문이 없는 공시 본문을 받아 원문캐시에 텍스트로 쓴다.
키는 .env의 DART_API_KEY에서 읽고 화면·파일에 출력하지 않는다. 하루 한도 20,000건 — 이번 대상은 약 1,100건.

사용: python fetch_api.py <본문필요_목록.csv> <원문캐시> <.env 경로>
"""
import csv, html, io, re, sys, time, zipfile
from pathlib import Path
import requests

lst, cache, envp = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
key = None
for line in envp.read_text(encoding="utf-8").splitlines():
    if line.strip().startswith("DART_API_KEY="):
        key = line.split("=", 1)[1].strip().strip('"').strip("'")
assert key, "DART_API_KEY 없음"
S = requests.Session()
rows = list(csv.DictReader(open(lst, encoding="utf-8-sig")))
todo = [r for r in rows if not (cache / f"{r['rcept_no']}.txt").exists()]
print("대상", len(todo), flush=True)


def to_text(x: str) -> str:
    x = re.sub(r"(?is)<(script|style).*?</\1>", " ", x)
    x = re.sub(r"(?i)</(td|th|te)\s*>", " | ", x)
    x = re.sub(r"(?i)</tr\s*>|<br\s*/?>|</p\s*>|</title\s*>|</div\s*>", "\n", x)
    t = html.unescape(re.sub(r"<[^>]+>", " ", x))
    t = re.sub(r"[ \t\xa0]+", " ", t)
    return "\n".join(s.strip() for s in t.splitlines() if s.strip())


log = open(cache / "_api_log.csv", "a", encoding="utf-8-sig")
ok = bad = 0
for i, r in enumerate(todo, 1):
    try:
        b = S.get("https://opendart.fss.or.kr/api/document.xml", params={"crtfc_key": key, "rcept_no": r["rcept_no"]}, timeout=40).content
        if b[:2] != b"PK":
            m = re.search(rb"<status>(\d+)</status>", b)
            st = m.group(1).decode() if m else "?"
            log.write(f"{r['rcept_no']},api_{st}\n"); bad += 1
            if st == "020":                       # 요청 한도 초과 → 중단
                print("한도 초과 — 중단", flush=True); break
        else:
            z = zipfile.ZipFile(io.BytesIO(b))
            names = sorted(z.namelist(), key=lambda n: (len(n), n))   # 본문(<rcept_no>.xml)이 먼저
            raw = z.read(names[0])
            for enc in ("utf-8", "cp949", "euc-kr"):
                try:
                    x = raw.decode(enc); break
                except UnicodeDecodeError:
                    continue
            t = f"{r['firm']}/{r['form']}\n" + to_text(x)
            (cache / f"{r['rcept_no']}.txt").write_text(t, encoding="utf-8")
            log.write(f"{r['rcept_no']},ok,{len(t)}\n"); ok += 1
    except Exception as e:
        log.write(f"{r['rcept_no']},error,{str(e)[:50]}\n"); bad += 1
    log.flush()
    time.sleep(0.3)
    if i % 100 == 0:
        print(i, "ok", ok, "실패", bad, flush=True)
print("끝 ok", ok, "실패", bad)
