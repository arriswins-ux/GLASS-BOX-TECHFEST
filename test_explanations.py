import nemotron as n
import httpx

def test_ioc_and_local(monkeypatch):
    monkeypatch.delenv('NVIDIA_API_KEY',raising=False)
    r=n.explain(dict(category='UNFILLED',detail=dict(explanation='0 of 5',order=dict(time_in_force='ioc',size=5,limit_price='42000'),exchange=dict(state='cancelled',unfilled_size=5))))
    assert not r['verified'] and 'Immediate or cancel' in r['explanation'] and '42000' in r['explanation']

def test_api_errors(monkeypatch):
    monkeypatch.setenv('NVIDIA_API_KEY','mock-only')
    for status in [401,403,404,429,500]:
        monkeypatch.setattr(n,'_last_attempt',0)
        monkeypatch.setattr(n.httpx,'post',lambda *args,**kwargs:httpx.Response(status,json={'error':'private'}))
        r=n.explain(dict(category='EXIT',detail=dict(paper_only=True,reason='target touched',gross_usd=5,fees_usd=.25,net_usd=4.75)))
        assert str(status) in r['message'] and 'private' not in str(r) and '4.75' in r['explanation']
    monkeypatch.setenv('NVIDIA_MODEL','bad-model')
    monkeypatch.setattr(n,'_last_attempt',0)
    assert not n.connection_test()['verified']

def test_approval_and_anomaly(monkeypatch):
    monkeypatch.delenv('NVIDIA_API_KEY',raising=False)
    d=dict(category='RESIZE',detail=dict(requested_lots=8,approved_lots=5,estimated_margin_usd=4.29,estimated_total_risk_usd=1.72,regime=dict(score=-0.01,features=dict(bar_range_pct=.475),baseline=dict(bar_range_pct=.177))))
    r=n.explain(d)['explanation']
    assert all(x in r for x in ['8','5','4.29','1.72','-0.01','0.475','0.177'])
