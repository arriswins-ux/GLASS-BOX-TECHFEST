"""V5 regression tests: offline, synthetic exchange fixtures; no secrets or orders."""
from datetime import datetime, timezone
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
import core, server
from test_server import FakeDelta

RISK={'risk_schema':2,'risk_usd':25,'daily_loss_usd':100,'stop_usd':15,'target_usd':30,
      'leverage':200,'max_lots':12,'max_spread_pct':None,'max_volatility_pct':None,
      'min_rr':1.2,'fee_buffer_pct':None,
      'spread_enabled':False,'volatility_enabled':False,'slippage_enabled':False,
      'ai_enabled':False,'allow_resize':True,'allow_short':False}
STRATEGY={'name':'My USD risk','kind':'futures','symbol':'BTCUSD','timeframe':'5m',
          'code':'ema_cross','params':{'fast':8,'slow':21},'risk':RISK,
          'rules':{'LONG':[{'left':'fast_ema','op':'gt','right':'slow_ema'}],
                   'SHORT':[],'EXIT_LONG':[{'left':'fast_ema','op':'lt','right':'slow_ema'}],
                   'EXIT_SHORT':[]}}


def test_validation_usd_200_no_prefilled():
    validated=core.validate_strategy(STRATEGY)
    assert validated['risk']['risk_usd']==25
    assert validated['risk']['leverage']==200
    assert validated['risk']['max_spread_pct'] is None
    assert validated['risk']['ai_enabled'] is False
    with pytest.raises(ValueError,match='leverage'):
        core.validate_strategy(dict(STRATEGY,risk=dict(RISK,leverage=201)))
    with pytest.raises(ValueError,match='stop-loss|Stop-loss'):
        core.validate_strategy(dict(STRATEGY,risk=dict(RISK,stop_usd=26,target_usd=60)))
    with pytest.raises(ValueError,match='Target USD'):
        core.validate_strategy(dict(STRATEGY,risk=dict(RISK,target_usd=15)))
    with pytest.raises(ValueError,match='max_spread_pct'):
        core.validate_strategy(dict(STRATEGY,risk=dict(RISK,spread_enabled=True)))
    assert core.validate_strategy(dict(STRATEGY,risk=dict(RISK,spread_enabled=True,max_spread_pct=.02)))


def test_usd_spread_and_ai_toggles_and_brokerage():
    cfg=core.validate_strategy(STRATEGY)
    p={'contract_value':'0.001','taker_commission_rate':'0.0005'}
    t={'quotes':{'best_bid':'49990','best_ask':'50010'},'mark_price':'50000'}
    regime={'state':'ALERT','score':-.04,'features':{'realized_volatility_pct':.6},'reason':'Measured features unusual.'}
    g=core.proposed_entry(cfg,p,t,1000,1000,0,2,'LONG',regime)
    assert g['status']=='APPROVE',g
    assert g['estimated_margin_usd']<1.0
    assert g['estimated_round_trip_fees_usd']>0
    # Dollar stop-loss of 15 USD for 2 requested lots -> 7500 USD BTC price distance.
    assert abs(g['stop_price']-42510)<1e-8
    capcfg=core.validate_strategy(dict(STRATEGY,risk=dict(RISK,spread_enabled=True,max_spread_pct=.01)))
    assert core.proposed_entry(capcfg,p,t,1000,1000,0,2,'LONG',regime)['status']=='BLOCK'
    aicfg=core.validate_strategy(dict(STRATEGY,risk=dict(RISK,ai_enabled=True)))
    block=core.proposed_entry(aicfg,p,t,1000,1000,0,2,'LONG',regime)
    assert block['status']=='BLOCK' and 'anomaly' in block['reasons'][0]
    # Dollar risk cap blocks an oversized request if auto-resize is switched off.
    lower=core.validate_strategy(dict(STRATEGY,risk=dict(RISK,risk_usd=15,allow_resize=False)))
    assert core.proposed_entry(lower,p,t,1000,1000,0,2,'LONG',{'state':'NORMAL'})['status']=='BLOCK'
    assert core.fee_rate_from_product({})==(0.0005,'ILLUSTRATIVE_FALLBACK_0.05_PCT')


def test_v5_paper_journey_ist_fees_and_demo_read_only(monkeypatch,tmp_path):
    monkeypatch.setattr(server,'market',FakeDelta())
    monkeypatch.setattr(server,'DB_PATH',tmp_path/'v5.sqlite3')
    monkeypatch.setattr(server,'store',server.Store())
    # No AI signal needed for a manual virtual entry.
    with TestClient(server.app) as c:
        h=c.get('/api/health').json()
        assert h['version']=='6.1' and h['timezone']=='Asia/Kolkata' and not h['public_market_data_requires_key']
        r=c.post('/api/strategies',json=STRATEGY)
        assert r.status_code==200,r.text
        sid=r.json()['id']
        start=c.post('/api/sessions',json={'strategy_id':sid,'principal':1000,'currency':'USD','requested_lots':2})
        assert start.status_code==200,start.text
        paper_id=start.json()['session']['id']
        assert start.json()['session']['quote_poll_seconds']==15
        a=c.post(f'/api/sessions/{paper_id}/manual',json={'direction':'LONG','requested_lots':2})
        assert a.status_code==200,a.text
        assert a.json()['result']['status']=='APPROVE',a.text
        status=c.get('/api/sessions').json()['sessions'][0]
        assert status['position']['entry_leverage']==200
        assert status['position']['qty']==2
        assert status['position']['entry_fee']>0
        assert status['position']['stop']>0
        e=c.post(f'/api/sessions/{paper_id}/exit',json={})
        assert e.status_code==200,e.text
        journal=c.get(f'/api/sessions/{paper_id}/export.csv')
        assert journal.status_code==200
        assert journal.text.startswith('when_ist,when_utc')
        assert 'IST' in journal.text and 'LOCAL_PAPER_ONLY' in journal.text
        ev=c.get(f'/api/sessions/{paper_id}/events').json()
        assert any(x['category']=='EXIT' and 'entry fee' in x['detail']['explanation'] for x in ev['events'])
        assert c.post(f'/api/sessions/{paper_id}/end',json={}).status_code==200
    assert server.ist_text('2026-12-16T06:27:06+00:00')=='16 Dec 2026, 11:57:06 AM IST'


def test_v5_backtest_and_filters_off(monkeypatch,tmp_path):
    monkeypatch.setattr(server,'market',FakeDelta())
    monkeypatch.setattr(server,'DB_PATH',tmp_path/'backtest.sqlite3')
    monkeypatch.setattr(server,'store',server.Store())
    with TestClient(server.app) as c:
        sid=c.post('/api/strategies',json=STRATEGY).json()['id']
        response=c.post('/api/backtest',json={'strategy_id':sid,'principal':1000,
                          'requested_lots':2,'candles':150,'currency':'USD'})
        assert response.status_code==200,response.text
        assert 'AI/spread/volatility gates are NOT included' in ' '.join(response.json()['notes'])
        assert response.json()['candle_count']>=75


def test_ist_dom_and_local_form():
    js=(Path(__file__).resolve().parents[1]/'static/app.js').read_text()
    html=(Path(__file__).resolve().parents[1]/'static/index.html').read_text()
    assert "timeZone:'Asia/Kolkata'" in js
    assert 'max="200"' in html
    assert 'id="d-key"' in html and 'id="d-secret"' in html
    assert 'Delta Demo (testnet, no real funds)' in html
    assert 'data-risk-toggle' in js
    assert 'g-max_risk_usd' in html
    assert '/static/app.js?v=6.1.0' in html
