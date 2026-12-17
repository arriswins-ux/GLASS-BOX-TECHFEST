"""Tests for real historical artifact and safe, mocked NVIDIA transport."""
import json
from pathlib import Path
import numpy as np
import pandas as pd
import httpx
import nemotron
from ml_model import make_features,normalize,predict_risk,metadata,FEATURES,TARGET

ROOT=Path(__file__).resolve().parents[1]
SCOPE=ROOT/'ml_artifacts'/'BTCUSD_5m'

def history():
    return pd.read_csv(ROOT/'ml_data'/'BTCUSD_5m_delta.csv')

def test_real_report_and_purged_splits():
    import hashlib
    m=metadata('BTCUSD','5m')
    assert m['source_sha256']==hashlib.sha256((ROOT/'ml_data'/'BTCUSD_5m_delta.csv').read_bytes()).hexdigest()
    tr,va,te=[pd.read_csv(SCOPE/(n+'.csv')) for n in ('train','validation','test')]
    assert tr.target_end_time.max()<va.time.min()
    assert va.target_end_time.max()<te.time.min()
    assert m['selected_model']==max(m['benchmarks'],key=lambda r:r['validation_r2'])['model']
    assert len(te)==m['splits']['test']['rows']
    pred=pd.read_csv(SCOPE/'test_predictions.csv')
    from sklearn.metrics import r2_score
    assert abs(r2_score(pred.actual_future_excursion_pct,pred[m['selected_model']])-m['selected_test']['r2'])<1e-6

def test_prefix_features_do_not_use_future():
    h=history().head(140)
    r=make_features(h,300,True)
    prefix=make_features(h.head(100),300,False)
    t=int(prefix.time.iloc[-1])
    row=r[r.time==t].iloc[0]
    assert np.allclose(row[FEATURES].to_numpy(dtype=float),prefix.iloc[-1][FEATURES].to_numpy(dtype=float))
    future=h.iloc[100:103];close=h.iloc[99].close
    assert abs(row[TARGET]-100*max(future.high.max()-close,close-future.low.min())/close)<1e-9

def test_missing_candle_and_wrong_symbol_do_not_predict():
    h=history().tail(235).reset_index(drop=True)
    bars=h.to_dict('records')
    assert predict_risk(bars,'BTCUSD','5m')['state']=='ADVISORY'
    assert predict_risk(bars,'ETHUSD','5m')['state']=='NOT_TRAINED'
    assert predict_risk(h.drop(index=230).to_dict('records'),'BTCUSD','5m')['state']=='UNAVAILABLE'

def test_nemotron_grounded_cache_and_fallback(monkeypatch):
    monkeypatch.setenv('NVIDIA_API_KEY','fake-test-key')
    monkeypatch.setenv('NVIDIA_MODEL',nemotron.DEFAULT_MODEL)
    monkeypatch.setattr(nemotron,'_last_attempt',0)
    nemotron._cache.clear()
    calls=[]
    def fake(url,**kw):
        calls.append(kw)
        assert url==nemotron.ENDPOINT
        assert kw['headers']['Authorization']=='Bearer fake-test-key'
        raw=json.dumps(kw['json'])
        assert 'private-secret' not in raw and 'fake-test-key' not in raw
        assert 'risk_budget_usd' in raw
        return httpx.Response(200,json={'choices':[{'message':{'content':'The risk budget blocked the order.'},'finish_reason':'stop'}]})
    monkeypatch.setattr(nemotron.httpx,'post',fake)
    event={'category':'BLOCK','detail':{'reason':['Exceeded risk limit'],'risk_budget_usd':2,'api_secret':'private-secret'}}
    assert nemotron.explain(event)['source']=='NVIDIA_NEMOTRON'
    assert nemotron.explain(event)['cached'] and len(calls)==1
    monkeypatch.delenv('NVIDIA_API_KEY')
    monkeypatch.setattr(nemotron,'_last_attempt',0)
    event['detail']['risk_budget_usd']=3
    r=nemotron.explain(event)
    assert r['source']=='DETERMINISTIC_FALLBACK' and 'Exceeded risk limit' in r['explanation']

def test_dataset_endpoint_and_nvidia_status():
    from fastapi.testclient import TestClient
    from server import app
    client=TestClient(app)
    assert client.get('/api/ml/report').json()['report']['selected_model']=='Elastic Net'
    assert client.get('/api/ml/report?symbol=NONEXISTENT&timeframe=5m').json()['available'] is False
    assert client.get('/api/ml/download/benchmark.csv').status_code==200
    assert client.get('/api/ml/download/model.joblib').status_code==404
    assert 'api_key' not in client.get('/api/ai/status').json()
