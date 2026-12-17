"""No live network or actual demo keys are used by this test module."""
from pathlib import Path
from fastapi.testclient import TestClient
import pytest
import server
from test_server import FakeDelta
from core import validate_strategy, proposed_entry

STRATEGY = {
    'name': 'Custom no defaults', 'kind':'futures','symbol':'BTCUSD', 'timeframe':'5m',
    'code':'ema_cross','params':{'fast':8,'slow':21},
    'risk':{'risk_pct':1.5,'daily_loss_pct':4,'stop_pct':1.5,'target_pct':3.0,
            'leverage':4,'max_lots':100,'max_spread_pct':2,
            'max_volatility_pct':15,'min_rr':1,'fee_buffer_pct':0.05,
            'allow_resize':True,'allow_short':False},
}

def test_no_silent_defaults():
    with pytest.raises(ValueError,match='Choose futures or options'):
        validate_strategy({})
    with pytest.raises(ValueError,match='fast must be'):
        validate_strategy(dict(STRATEGY,params={'slow':21}))
    with pytest.raises(ValueError,match='max_lots must be'):
        validate_strategy(dict(STRATEGY,risk={k:v for k,v in STRATEGY['risk'].items() if k!='max_lots'}))
    with pytest.raises(ValueError,match='Please set allow short'):
        validate_strategy(dict(STRATEGY,risk={k:v for k,v in STRATEGY['risk'].items() if k!='allow_short'}))

def test_blank_form_in_html_and_js():
    root=Path(__file__).resolve().parents[1]
    html=(root/'static'/'index.html').read_text()
    js=(root/'static'/'app.js').read_text()
    assert 'id="s-name"' in html
    assert 'id="p-principal"' in html
    assert 'id="d-key"' in html and 'id="d-secret"' in html
    assert 'id="s-kind" required><option value="" selected disabled>' in html
    assert 'id="b-principal"' in html and 'placeholder="Enter amount"' in html
    assert 'value="1000"' not in html
    assert 'value="10"' not in html
    assert 'value="${defaults[k]}"' not in js  # no prefilled risk values

def test_risk_global_and_live_edit(monkeypatch,tmp_path):
    monkeypatch.setattr(server,'market',FakeDelta())
    monkeypatch.setattr(server,'DB_PATH',tmp_path/'v3.sqlite3')
    monkeypatch.setattr(server,'store',server.Store())
    with TestClient(server.app) as client:
        assert client.get('/api/global-risk').json()['caps']=={}
        caps=client.put('/api/global-risk',json={'max_risk_pct':0.8,'max_leverage':2,'max_margin_pct':35})
        assert caps.status_code==200,caps.text
        assert caps.json()['caps']['max_leverage']==2
        response=client.post('/api/strategies',json=STRATEGY)
        assert response.status_code==200,response.text
        strategy_id=response.json()['id']
        start=client.post('/api/sessions',json={'strategy_id':strategy_id,'principal':5000,'currency':'USD','requested_lots':5})
        assert start.status_code==200,start.text
        paper_id=start.json()['session']['id']
        blocked=client.post('/api/sessions',json={'strategy_id':strategy_id,'principal':9000,'currency':'USD','requested_lots':5})
        assert blocked.status_code==400 and 'already active' in blocked.json()['detail']
        # Cannot edit an active saved strategy via builder; can edit its risk from running session.
        assert client.put(f'/api/strategies/{strategy_id}',json=STRATEGY).status_code==400
        newrisk=dict(STRATEGY['risk'],risk_pct=0.4,stop_pct=1.0)
        resp=client.put(f'/api/sessions/{paper_id}/risk',json={'risk':newrisk})
        assert resp.status_code==200,resp.text
        strategy=client.get('/api/strategies').json()['strategies'][0]
        assert strategy['risk']['risk_pct']==0.4
        assert client.get(f'/api/sessions/{paper_id}/events').status_code==200
        assert client.post(f'/api/sessions/{paper_id}/end',json={}).status_code==200
        assert client.put(f'/api/strategies/{strategy_id}',json=STRATEGY).status_code==200

