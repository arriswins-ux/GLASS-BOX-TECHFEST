"""All exchange responses are synthetic test fixtures. No actual orders, funds,
network calls, keys, or live API permissions are exercised."""
import base64,hashlib,hmac,json
from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest
import server,exchange,host_security
from core import validate_strategy
from test_v5 import STRATEGY

HDR={'X-GlassBox-Request':'1'}
KEY='fake_demo_key_123'
SECRET='fake_demo_secret_456'
class MarketFixture:
    def __init__(self,host):self.host=host
    def product(self,symbol):
        return {'id':27,'symbol':symbol,'contract_type':'perpetual_futures','is_quanto':False,'quoting_asset':{'symbol':'USD'},'settling_asset':{'symbol':'USD'},'state':'live','trading_status':'operational','contract_value':'0.001','tick_size':'0.5','taker_commission_rate':'0.0005'}
    def get(self,path,params=None,ttl=0):return ({'mark_price':'43000','quotes':{'best_bid':'42999.5','best_ask':'43000'}}, {})
    def candles(self,*args):
        return [{'time':1700000000+i*300,'open':43000+i,'close':43000+i,'high':43010+i,'low':42990+i,'volume':100+i} for i in range(235)]
@pytest.fixture
def fx(monkeypatch,tmp_path):
    monkeypatch.setattr(server,'DB_PATH',tmp_path/'exchange.sqlite')
    store=server.Store()
    monkeypatch.setattr(exchange,'router',exchange.APIRouter(prefix='/api/exchange'))
    monkeypatch.setattr(exchange,'_sessions',{})
    for name in ('GLASSBOX_HOSTED','GLASSBOX_JUDGE_MODE','GLASSBOX_ACCESS_PASSWORD','GLASSBOX_ALLOW_LIVE_TRADING'):
        monkeypatch.delenv(name,raising=False)
    risk=dict(STRATEGY['risk'],risk_usd=2,daily_loss_usd=5,stop_usd=1.5,target_usd=5,max_lots=5,leverage=50)
    st=validate_strategy(dict(STRATEGY,risk=risk))
    state={'calls':[],'size':0,'fail':False,'leverage':50,'wallet':'1000','open_orders':[]}
    def signed(env,key,secret,method,path,params=None,body=None):
        state['calls'].append((env,method,path,body))
        assert key==KEY and secret==SECRET
        if method=='POST':
            if state['fail']:raise exchange.UnknownSubmission('Unknown test outcome.')
            return {'success':True,'result':{'id':123,'size':body['size'],'state':'closed','unfilled_size':0,'client_order_id':body['client_order_id']}}
        if path.endswith('/wallet/balances'):r=[{'asset_symbol':'USD','available_balance':state['wallet']}]
        elif path.endswith('/positions'):r={'size':state['size']}
        elif path.endswith('/orders/leverage'):r={'leverage':state['leverage']}
        elif '/client_order_id/' in path:r={'id':123,'state':'closed','size':5,'unfilled_size':0}
        elif path.endswith('/orders'):r=state['open_orders']
        elif path.endswith('/positions/margined'):r=[]
        else:raise AssertionError(path)
        return {'success':True,'result':r}
    monkeypatch.setattr(exchange,'request_delta',signed)
    app=FastAPI();host_security.install(app);exchange.setup(app,store,MarketFixture,lambda i:st,lambda:{})
    return TestClient(app),state,store
def connect(c,environment='demo'):
    return c.post('/api/exchange/connect',headers=HDR,json={'environment':environment,'api_key':KEY,'api_secret':SECRET})
def preview(c,side='LONG',lots=100):
    return c.post('/api/exchange/preview',headers=HDR,json={'strategy_id':1,'direction':side,'requested_lots':lots})
def submit(c,p,phrase=None):
    return c.post('/api/exchange/submit',headers=HDR,json={'token':p['confirmation_token'],'confirmation':phrase or p['confirmation_phrase']})

def test_account_cookie_isolation_and_production_locked(fx):
    c,state,store=fx
    assert connect(c,'live').status_code==400
    r=connect(c);assert r.status_code==200,r.text;assert KEY not in r.text and SECRET not in r.text
    assert 'httponly' in r.headers['set-cookie'].lower()
    assert c.get('/api/exchange/account/balances').status_code==200
    other=TestClient(c.app)
    assert not other.get('/api/exchange/status').json()['connected']
    assert other.get('/api/exchange/account/balances').status_code==400
    assert c.post('/api/exchange/disconnect',headers=HDR,json={}).status_code==200
    assert not c.get('/api/exchange/status').json()['connected']
    assert all(x[0]=='demo' for x in state['calls'])
def test_resize_submit_once_bracket_and_reconcile(fx):
    c,state,store=fx;assert connect(c).status_code==200
    r=preview(c);assert r.status_code==200,r.text;p=r.json()
    assert p['decision']['status']=='RESIZE' and p['order']['size']==5
    assert p['decision']['planned_gross_stop_usd']==1.5 and p['decision']['planned_gross_target_usd']==5
    assert not any(x[1]=='POST' for x in state['calls'])
    r=submit(c,p);assert r.status_code==200,r.text;assert r.json()['status']=='ACKNOWLEDGED'
    assert submit(c,p).status_code==400
    posts=[x for x in state['calls'] if x[1]=='POST']
    assert len(posts)==1 and posts[0][0]=='demo'
    order=posts[0][3];assert order['size']==5 and order['time_in_force']=='ioc' and order['bracket_stop_loss_price'] and order['bracket_take_profit_price']
    oid=r.json()['client_order_id'];assert c.get('/api/exchange/reconcile/'+oid).status_code==200
    j=c.get('/api/exchange/journal');assert len(j.json()['attempts'])==1 and KEY not in j.text and SECRET not in j.text

def test_block_wrong_confirmation_changed_account_and_close(fx):
    c,state,store=fx;connect(c)
    state['wallet']='0';p=preview(c).json();assert p['decision']['status']=='BLOCK' and not p['confirmation_token']
    state['wallet']='1000';p=preview(c).json();assert submit(c,p,'WRONG').status_code==400
    p=preview(c).json();state['leverage']=100
    assert submit(c,p).status_code==400
    state['leverage']=50;state['size']=2;p=preview(c,'CLOSE',5).json();assert p['order']['reduce_only'] and p['order']['size']==2 and p['order']['side']=='sell'
    assert submit(c,p).json()['status']=='ACKNOWLEDGED'
def test_unknown_no_retry(fx):
    c,state,store=fx;connect(c)
    p=preview(c).json();state['fail']=True;r=submit(c,p).json();assert r['status']=='UNKNOWN'
    assert preview(c).status_code==400
    assert submit(c,p).status_code==400
    assert len([x for x in state['calls'] if x[1]=='POST'])==1
    assert c.get('/api/exchange/reconcile/'+r['client_order_id']).status_code==200
def test_private_host_and_csrf(monkeypatch):
    monkeypatch.setenv('GLASSBOX_HOSTED','1');monkeypatch.setenv('GLASSBOX_ACCESS_PASSWORD','a-long-test-password-123')
    monkeypatch.setenv('GLASSBOX_JUDGE_MODE','1')
    app=FastAPI();host_security.install(app)
    @app.get('/')
    def root():return {'ok':True}
    @app.post('/api/private')
    def mutate():return {'ok':True}
    c=TestClient(app)
    assert c.get('/').status_code==401
    auth={'Authorization':'Basic '+base64.b64encode(b'glassbox:a-long-test-password-123').decode()}
    assert c.get('/',headers=auth).status_code==200
    assert c.post('/api/private',headers=auth).status_code==403
    assert c.post('/api/private',headers={**auth,**HDR}).status_code==200
    monkeypatch.setenv('GLASSBOX_ALLOW_LIVE_TRADING','1')
    assert not host_security.live_allowed()
    with pytest.raises(RuntimeError):host_security.validate_config()

def test_signed_request_matches_official_payload(monkeypatch):
    seen={}
    class Fake:
        status_code=200
        def json(self):return {'success':True,'result':{'id':1}}
    def req(method,url,**kw):
        seen.update(method=method,url=url,**kw);return Fake()
    monkeypatch.setattr(exchange.httpx,'request',req)
    body={'product_id':27,'size':1,'side':'buy','order_type':'limit_order'}
    exchange.request_delta('demo',KEY,SECRET,'POST','/v2/orders',body=body)
    headers=seen['headers'];payload=json.dumps(body,separators=(',',':'))
    expected=hmac.new(SECRET.encode(),('POST'+headers['timestamp']+'/v2/orders'+payload).encode(),hashlib.sha256).hexdigest()
    assert seen['url']=='https://cdn-ind.testnet.deltaex.org/v2/orders'
    assert seen['content']==payload and headers['signature']==expected

def test_fractional_lots_rejected(fx):
    c,state,store=fx;connect(c)
    assert preview(c,lots=1.5).status_code==400
    state["size"]=5
    assert preview(c,"CLOSE",1.5).status_code==400
    assert not any(x[1]=="POST" for x in state["calls"])
