import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from fastapi.testclient import TestClient
import server

class FakeDelta:
    def product(self,s):
        return {'symbol':s,'contract_type':'perpetual_futures','contract_value':'0.001','taker_commission_rate':'0.0005','trading_status':'operational'}
    def ticker(self,s):
        return {'symbol':s,'contract_value':'0.001','quotes':{'best_bid':'49990','best_ask':'50010'},'mark_price':'50000'}
    def candles(self,s,tf,count=350):
        # Use a time offset where all synthetic TEST candles have definitely closed.
        import time
        base=int(time.time())-400*300
        return [{'time':base+300*i,'open':50000+(i%19)*8,'high':50100+(i%19)*8,
                'low':49900+(i%19)*8,'close':50000+(i%19)*8,'volume':10+i} for i in range(min(count,200))]
    def catalog(self,kind,underlying):
        return [{'symbol':underlying+'USD','name':'test product','contract_type':'perpetual_futures'}]

def test_complete_paper_journey(monkeypatch,tmp_path):
    monkeypatch.setattr(server,'market',FakeDelta())
    # Fresh isolated database; no external calls.
    monkeypatch.setattr(server,'DB_PATH',tmp_path/'test.sqlite3')
    monkeypatch.setattr(server,'store',server.Store())
    with TestClient(server.app) as c:
        assert c.get('/api/health').json()['real_trading_enabled'] is False
        raw={'name':'demo','kind':'futures','symbol':'BTCUSD','timeframe':'5m','code':'ema_cross',
             'params':{'fast':8,'slow':21},'risk':{'risk_pct':20,'daily_loss_pct':50,'stop_pct':2,
             'target_pct':4,'leverage':10,'max_lots':1000,'max_spread_pct':3,
             'max_volatility_pct':20,'min_rr':1,'allow_resize':True,'allow_short':True,'fee_buffer_pct':.05}}
        r=c.post('/api/strategies',json=raw)
        assert r.status_code==200,r.text
        sid=r.json()['id']
        assert c.post('/api/backtest',json={'strategy_id':sid,'principal':5000,'requested_lots':30,'candles':180,'currency':'USD'}).status_code==200
        ss=c.post('/api/sessions',json={'strategy_id':sid,'principal':20000,'currency':'USD','requested_lots':20})
        assert ss.status_code==200,ss.text
        sessid=ss.json()['session']['id']
        p=c.post('/api/preview',json={'strategy_id':sid,'principal':20000,'requested_lots':10,'direction':'LONG'})
        assert p.status_code==200,p.text
        a=c.post(f'/api/sessions/{sessid}/manual',json={'direction':'LONG','requested_lots':20})
        assert a.status_code==200,a.text
        if a.json()['result']['status']!='BLOCK':
            exit_=c.post(f'/api/sessions/{sessid}/exit',json={})
            assert exit_.status_code==200,exit_.text
        ev=c.get(f'/api/sessions/{sessid}/events');assert ev.status_code==200
        assert ev.json()['events']
        assert c.post(f'/api/sessions/{sessid}/pause',json={}).status_code==200
        assert c.get(f'/api/sessions/{sessid}/export.csv').status_code==200
