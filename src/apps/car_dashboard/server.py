"""Local CAR dashboard: Python calculations + offline HTML/SVG interface."""
from __future__ import annotations

import argparse
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import os
from pathlib import Path
import threading
import time
import traceback
from urllib.parse import urlparse
import webbrowser

try:
    import numpy as np
    import pandas as pd
    from car_lab import (prepare_returns, analyze_car, compare_estimation_windows,
                         choose_window, sensitivity_analysis, rolling_coefficients)
except ModuleNotFoundError as exc:
    raise SystemExit("필요한 패키지가 없습니다. 이 폴더에서 python -m pip install -r requirements.txt 를 실행하세요.") from exc

BASE=Path(__file__).resolve().parent


def clean(value):
    if isinstance(value,dict):return {str(k):clean(v) for k,v in value.items()}
    if isinstance(value,(list,tuple)):return [clean(v) for v in value]
    if value is None or value is pd.NA or value is pd.NaT:return None
    if isinstance(value,(float,np.floating)):
        return float(value) if math.isfinite(float(value)) else None
    if isinstance(value,(bool,np.bool_)):return bool(value)
    if isinstance(value,(int,np.integer)):return int(value)
    if isinstance(value,(pd.Timestamp,)):
        return value.strftime('%Y-%m-%d')
    return value


def records(frame,index=False):
    return clean((frame.reset_index() if index else frame).to_dict('records'))


def integer(value,label,lo=-5000,hi=5000):
    if isinstance(value,bool) or not isinstance(value,int) or not lo<=value<=hi:
        raise ValueError(f'{label}: {lo}~{hi} 사이 정수를 입력하세요.')
    return value


def window(value,label):
    if not isinstance(value,list) or len(value)!=2:
        raise ValueError(f'{label}: 시작·끝 두 정수가 필요합니다.')
    a,b=[integer(v,label) for v in value]
    if a>b:raise ValueError(f'{label}: 시작 값이 끝 값보다 큽니다.')
    return a,b


class Dashboard:
    def __init__(self,prices,indices):
        self.prices=Path(prices);self.indices=Path(indices)
        p=pd.read_csv(self.prices,encoding='utf-8-sig')
        i=pd.read_csv(self.indices,encoding='utf-8-sig')
        self.stocks=[c for c in p if c!='날짜']
        self.markets=[c for c in i if c!='날짜']
        dates=pd.to_datetime(i['날짜'])
        # These are observed index dates, not an independently verified calendar.
        self.first_date=str(dates.min().date());self.last_date=str(dates.max().date())
        self.n_dates=int(dates.nunique())

    @lru_cache(maxsize=64)
    def data(self,stock,market):
        return prepare_returns(self.prices,self.indices,stock=stock,market=market)

    def metadata(self):
        sample='2025-06-10' if self.first_date<='2025-06-10'<=self.last_date else self.last_date
        return {'stocks':self.stocks,'markets':self.markets,'first_date':self.first_date,
                'last_date':self.last_date,'n_dates':self.n_dates,
                'defaults':{'stock':'삼성전자' if '삼성전자' in self.stocks else self.stocks[0],
                            'market':'코스피지수' if '코스피지수' in self.markets else self.markets[0],
                            'reference_date':sample,'estimation_window':[-150,-21],
                            'event_window':[-1,1],
                            'candidates':[[-80,-21],[-140,-21],[-150,-21],[-200,-21],[-260,-21]],
                            'selection':'manual','n_folds':4,'validation_size':20,
                            'validation_end':-31,'reference_kind':'practice'}}

    def analyze(self,payload):
        began=time.perf_counter()
        if not isinstance(payload,dict):raise ValueError('분석 설정은 JSON 객체여야 합니다.')
        stock=payload.get('stock');market=payload.get('market')
        if stock not in self.stocks or market not in self.markets:
            raise ValueError('목록에서 종목과 시장지수를 선택하세요.')
        reference=payload.get('reference_date')
        if not isinstance(reference,str) or len(reference)!=10:
            raise ValueError('기준일을 YYYY-MM-DD 형식으로 입력하세요.')
        est=window(payload.get('estimation_window'), '추정 구간')
        event=window(payload.get('event_window'), '반응 구간')
        raw=payload.get('candidates')
        if not isinstance(raw,list) or not 1<=len(raw)<=30:
            raise ValueError('비교 후보를 1~30개 입력하세요.')
        candidates=list(dict.fromkeys(window(v,'비교 후보') for v in raw))
        selection=payload.get('selection','manual')
        if selection not in ['manual','cv']:raise ValueError('기간 선택 방식이 잘못됐습니다.')
        n_folds=integer(payload.get('n_folds',4),'검증 구간 수',2,10)
        size=integer(payload.get('validation_size',20),'검증 길이',1,60)
        end=integer(payload.get('validation_end',-31),'검증 종료일',-5000,-1)
        kind=payload.get('reference_kind','practice')
        if kind not in ['practice','event']:raise ValueError('기준일 유형을 확인하세요.')
        data=self.data(stock,market)
        val=None;cv_error=None;recommendation=None
        try:
            val=compare_estimation_windows(data,reference,candidates,n_folds,size,end,event)
            try:recommendation=choose_window(val)
            except ValueError:pass
        except ValueError as exc:
            cv_error=str(exc)
        if selection=='cv':
            if recommendation is None:
                raise ValueError('과거 검증으로 선택할 수 있는 후보가 없습니다. '+(cv_error or '후보별 과거 자료가 충분한지 확인하세요.'))
            chosen=recommendation
        else:chosen=est
        result=analyze_car(data,reference,chosen,event,reference_kind=kind)
        sensitivity_candidates=list(dict.fromkeys([chosen]+candidates))
        response_windows=list(dict.fromkeys([event,(-1,1),(0,1),(0,5)]))
        sensitivity=sensitivity_analysis(data,reference,sensitivity_candidates,response_windows,reference_kind=kind)
        rolling=rolling_coefficients(data,reference,window=60,end=min(chosen[1],-1))
        settings={'stock':stock,'market':market,'reference_date':reference,
                  'estimation_window':list(chosen),'event_window':list(event),
                  'candidates':[list(v) for v in candidates],'selection':selection,
                  'n_folds':n_folds,'validation_size':size,'validation_end':end,
                  'reference_kind':kind,'price_basis':'unverified'}
        return clean({'settings':settings,'summary':result.summary,
                      'coefficients':records(result.coefficients,index=True),
                      'event':records(result.event_table,index=True),
                      'training':records(result.training,index=True),
                      'rolling':records(rolling,index=True),
                      'validation':records(val.scores) if val is not None else [],
                      'validation_folds':records(val.folds) if val is not None else [],
                      'sensitivity':records(sensitivity),
                      'recommendation':list(recommendation) if recommendation else None,
                      'cv_error':cv_error,'elapsed_ms':round((time.perf_counter()-began)*1000)})


def make_handler(dashboard):
    class Handler(BaseHTTPRequestHandler):
        def send_json(self,status,value):
            body=json.dumps(clean(value),ensure_ascii=False,allow_nan=False).encode('utf-8')
            self.send_response(status)
            self.send_header('Content-Type','application/json; charset=utf-8')
            self.send_header('Content-Length',str(len(body)))
            self.send_header('Cache-Control','no-store')
            self.end_headers();self.wfile.write(body)

        def do_GET(self):
            path=urlparse(self.path).path
            if path=='/api/meta':return self.send_json(200,dashboard.metadata())
            if path=='/api/health':return self.send_json(200,{'status':'ok'})
            assets={'/':('index.html','text/html'),'/index.html':('index.html','text/html'),
                    '/app.js':('app.js','text/javascript'),'/styles.css':('styles.css','text/css'),
                    '/favicon.svg':('favicon.svg','image/svg+xml')}
            if path not in assets:return self.send_json(404,{'error':'경로를 찾을 수 없습니다.'})
            name,mime=assets[path];body=(BASE/'static'/name).read_bytes()
            self.send_response(200)
            self.send_header('Content-Type',mime+'; charset=utf-8')
            self.send_header('Content-Length',str(len(body)))
            self.send_header('Cache-Control','no-cache')
            self.send_header('X-Content-Type-Options','nosniff')
            self.end_headers();self.wfile.write(body)

        def do_POST(self):
            if urlparse(self.path).path!='/api/analyze':
                return self.send_json(404,{'error':'경로를 찾을 수 없습니다.'})
            try:
                length=int(self.headers.get('Content-Length','0'))
                if not 0<length<=65536:raise ValueError('요청 크기를 확인하세요.')
                payload=json.loads(self.rfile.read(length))
                return self.send_json(200,dashboard.analyze(payload))
            except (ValueError,TypeError,KeyError) as exc:
                return self.send_json(400,{'error':str(exc)})
            except Exception:
                traceback.print_exc()
                return self.send_json(500,{'error':'계산 중 오류가 발생했습니다. 입력 자료와 서버 터미널을 확인하세요.'})

        def log_message(self,format,*args):
            if self.path.startswith('/api/analyze'):super().log_message(format,*args)
    return Handler


def main():
    parser=argparse.ArgumentParser(description='브라우저에서 사용하는 로컬 CAR 분석 대시보드')
    parser.add_argument('--host',default='127.0.0.1')
    parser.add_argument('--port',type=int,default=int(os.environ.get('PORT','8765')))
    parser.add_argument('--open',action='store_true',help='시작 후 기본 브라우저 열기')
    parser.add_argument('--strictPort',action='store_true',help=argparse.SUPPRESS)
    parser.add_argument('--prices',default=str(BASE/'data'/'주가.csv'))
    parser.add_argument('--indices',default=str(BASE/'data'/'코스피_코스닥_지수.csv'))
    args=parser.parse_args()
    service=Dashboard(args.prices,args.indices)
    try:server=ThreadingHTTPServer((args.host,args.port),make_handler(service))
    except OSError as exc:
        raise SystemExit(f'서버를 열 수 없습니다. 다른 포트를 사용해 보세요: python server.py --port 8766\n{exc}') from exc
    url=f'http://127.0.0.1:{server.server_port}'
    print('CAR 대시보드:',url,flush=True)
    print('종료하려면 이 터미널에서 Ctrl+C를 누르세요.',flush=True)
    if args.open:threading.Timer(.4,lambda:webbrowser.open(url)).start()
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:server.server_close()


if __name__=='__main__':main()
