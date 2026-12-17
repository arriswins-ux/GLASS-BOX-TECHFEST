"""Offline integration tests. Only synthetic Demo responses are used in this file."""
from copy import deepcopy
import time
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
import server, exchange, host_security, demo_bot
from core import validate_strategy
from test_v5 import STRATEGY
from test_exchange import KEY, SECRET, HDR, connect, MarketFixture

PREFIX='/api/exchange/auto'
START=dict(strategy_id=8,allocation=100,lots=8)

class DemoFixture(MarketFixture):
    def __init__(self,host):
        super().__init__(host)
        self.last=int(time.time()//300)*300-300
        self.mark=43000
        self.trend=1
        self.fail=False
        self.badstamp=False
    def candles(self,*args):
        if self.fail:raise ValueError('Demo feed unavailable')
        return [dict(time=self.last-300*(234-i),open=43000,close=43000+(i-234)*self.trend,
                  high=43250,low=42750,volume=i+1) for i in range(235)]
    def ticker(self,*args):
        return dict(mark_price=str(self.mark),quotes={'best_bid':'42999.5','best_ask':'43000'},
                    timestamp=int((time.time()-(200 if self.badstamp else 0))*1000000))
    def get(self,*args,**kw):
        return self.ticker(),{}

class Account:
    def __init__(self):
        self.size=0
        self.leverage=50
        self.avail=1000
        self.orders=[]
        self.posts=[]
        self.mode='fill'
        self.hist={}
        self.position_price=43000
        self.calls=[]
    def __call__(self,env,key,secret,method,path,params=None,body=None):
        assert env=='demo' and key==KEY and secret==SECRET
        self.calls.append((method,path))
        if method=='POST':
            assert path=='/v2/orders'
            self.posts.append(body)
            if self.mode=='reject':raise exchange.ExchangeError('Demo rejected the order.')
            if self.mode=='pending':
                return {'result':dict(id=88,state='open',size=body['size'],unfilled_size=body['size'])}
            filled={'none':0,'partial':1}.get(self.mode,body['size'])
            self.size+=(1 if body['side']=='buy' else -1)*filled
            result=dict(id=100+len(self.posts),client_order_id=body['client_order_id'],state='closed' if filled==body['size'] else 'cancelled',
                        size=body['size'],side=body['side'],unfilled_size=body['size']-filled,average_fill_price='43000')
            self.hist[body['client_order_id']]=result
            if self.mode=='unknown':raise exchange.UnknownSubmission('Order timeout')
        elif path.endswith('/wallet/balances'):
            result=[dict(asset_symbol='USD',balance='1000',blocked_margin='0',available_balance=str(self.avail))]
        elif path.endswith('/orders/leverage'):result={'leverage':self.leverage}
        elif path.endswith('/positions'):result=dict(size=self.size,entry_price=str(self.position_price) if self.size else None)
        elif path.endswith('/orders'):result=self.orders
        elif '/client_order_id/' in path:result=self.hist.get(path.split('/')[-1])
        elif path.endswith('/fills'):
            result=[dict(id=1,order_id=101,side='buy',size=1,price='43000',commission='0.0215',settling_asset_symbol='USD',meta_data={'ip':'private'})]
        else:raise AssertionError(path)
        return {'success':True,'result':result}

@pytest.fixture
def bot(monkeypatch,tmp_path):
    for name in ('GLASSBOX_HOSTED','GLASSBOX_JUDGE_MODE','GLASSBOX_ACCESS_PASSWORD','GLASSBOX_ALLOW_LIVE_TRADING','NVIDIA_API_KEY'):
        monkeypatch.delenv(name,raising=False)
    monkeypatch.setattr(server,'DB_PATH',tmp_path/'test.sqlite')
    store=server.Store()
    monkeypatch.setattr(exchange,'router',exchange.APIRouter(prefix='/api/exchange'))
    monkeypatch.setattr(exchange,'_sessions',{})
    st=deepcopy(STRATEGY)
    st['risk'].update(risk_usd=2,stop_usd=1.5,target_usd=5,daily_loss_usd=5,leverage=50,max_lots=5)
    cfg=validate_strategy(st)
    acct=Account()
    monkeypatch.setattr(exchange,'request_delta',acct)
    now=[int(time.time()//300)*300+30]
    monkeypatch.setattr(time,'time',lambda:now[0])
    app=FastAPI()
    host_security.install(app)
    exchange.setup(app,store,DemoFixture,lambda i:deepcopy(cfg),lambda:{})
    c=TestClient(app)
    b=app.state.demo_bot
    def advance():
        now[0]+=300
        b.market.last+=300
        b.step()
    b.advance=advance
    b.cfg=cfg
    assert connect(c).status_code==200
    return c,b,acct

def post(c,path,data):return c.post(PREFIX+'/'+path,headers=HDR,json=data)

def start(c,inputs=None):
    r=post(c,'review',inputs or START)
    assert r.status_code==200,r.text
    body={'token':r.json()['token'],'confirmation':r.json()['phrase']}
    r=post(c,'start',body)
    assert r.status_code==200,r.text
    assert r.json()['session']['strategy_id']==8
    assert SECRET not in r.text and KEY not in r.text
    return r.json()['session']['run']

def action(c,run,cmd):return post(c,'control/'+cmd,{'run':run})

def test_start_requires_demo_and_fresh_authorization(bot):
    c,b,a=bot
    assert c.get(PREFIX+'/wallet').json()['wallet']['available_balance']==1000
    assert c.get(PREFIX+'/account/8').json()['leverage']==50
    r=post(c,'review',START).json()
    assert post(c,'start',{'confirmation':'WRONG','token':r['token']}).status_code==400
    assert post(c,'start',{'confirmation':r['phrase'],'token':r['token']}).status_code==400
    assert not b.active and not a.posts
    assert c.post(PREFIX+'/review',json=START).status_code==403
    assert TestClient(c.app).get(PREFIX+'/wallet').status_code==400
    assert post(c,'review',dict(START,lots=1.5)).status_code==400
    assert post(c,'review',dict(START,allocation=1001)).status_code==400
    assert post(c,'review',dict(START,lots=True)).status_code==400
    assert connect(c,'live').status_code==400
    b.market.host='https://api.india.delta.exchange'
    assert post(c,'review',START).status_code==400
    with pytest.raises(ValueError):b.ensure_demo({'env':'live'})

@pytest.mark.parametrize('problem',['position','orders','leverage','stale','option'])
def test_reject_bad_start(bot,problem):
    c,b,a=bot
    if problem=='position':a.size=3
    if problem=='orders':a.orders=[{'state':'open'}]
    if problem=='leverage':a.leverage=100
    if problem=='stale':b.market.last-=600
    if problem=='option':b.cfg['kind']='options'
    assert post(c,'review',START).status_code==400
    assert not a.posts

def test_end_to_end_and_reduce_only(bot):
    c,b,a=bot
    run=start(c); b.step()
    assert not a.posts
    b.advance()
    assert len(a.posts)==1 and a.posts[0]['size']==5 and a.posts[0]['side']=='buy'
    assert a.posts[0]['bracket_stop_loss_price'] and a.posts[0]['bracket_take_profit_price']
    assert b.job['owned']==5 and b.job['pending'] is None
    b.step()
    assert len(a.posts)==1
    b.market.trend=-1
    b.advance()
    assert a.posts[1]['reduce_only'] and a.posts[1]['side']=='sell' and not a.size
    assert action(c,run,'stop').status_code==200 and not b.active
    d=c.get(PREFIX+'/status').json()
    cats=[x['category'] for x in d['events']]
    assert all(x in cats for x in ('START','RESIZE','FILLED','EXIT','STOP','SIGNAL_CHECK'))
    assert 'private' not in c.get(PREFIX+'/fills/8').text
    assert len(c.get('/api/exchange/journal').json()['attempts'])==2
    decision=next(x for x in d['events'] if x['category']=='RESIZE')
    assert post(c,'explain/'+str(decision['id']),{}).json()['source']=='DETERMINISTIC_FALLBACK'

def test_pause_resume_stop_and_account_scoping(bot):
    c,b,a=bot
    run=start(c); assert post(c,'review',START).status_code==400
    other=TestClient(c.app)
    assert action(other,run,'emergency').status_code==400
    assert not b.cancel.is_set()
    assert connect(c).status_code==400
    assert c.post('/api/exchange/disconnect',headers=HDR,json={}).status_code==409
    assert action(c,run,'pause').status_code==200
    b.advance();assert not a.posts
    assert action(c,run,'resume').status_code==200
    b.advance();assert a.size==5
    assert action(c,run,'emergency').status_code==200
    assert a.size==0 and not b.active
    b.advance();assert len(a.posts)==2

def test_paused_stop_exit(bot):
    c,b,a=bot
    run=start(c);b.advance()
    action(c,run,'pause');b.market.mark=42000;b.step()
    assert a.size==0 and a.posts[-1]['reduce_only']
    b.advance();assert len(a.posts)==2

def test_partial_and_manual_close(bot):
    c,b,a=bot
    a.mode='partial'
    run=start(c);b.advance()
    assert b.job['owned']==1
    assert action(c,run,'close').status_code==200
    assert a.posts[-1]['size']==1 and a.posts[-1]['reduce_only'] and a.size==0

def test_partial_exit_requires_review(bot):
    c,b,a=bot
    run=start(c);b.advance()
    a.mode='partial'
    assert action(c,run,'emergency').status_code==400
    assert b.job['owned']==4 and b.job['exit_incomplete']
    assert action(c,run,'resume').status_code==400
    b.step();assert len(a.posts)==2
    a.mode='fill';assert action(c,run,'stop').status_code==200
    assert not a.size and not b.active

def test_unfilled_does_not_invent_position(bot):
    c,b,a=bot
    a.mode='none';start(c);b.advance();b.step()
    assert not b.job['owned'] and not b.job['pending'] and len(a.posts)==1
    assert b.committed(b.owner)==0
    assert b.events(b.owner)['events'][0]['category']=='UNFILLED'

def test_pending_no_resubmit(bot):
    c,b,a=bot
    a.mode='pending';start(c);b.advance();b.advance();b.step()
    assert len(a.posts)==1 and b.job['pending'] and b.job['state']=='REVIEW'

def test_unknown_is_reconciled_without_retry(bot):
    c,b,a=bot
    a.mode='unknown';start(c);b.advance()
    assert b.job['state']=='REVIEW' and b.job['pending']
    a.mode='fill';b.step()
    assert b.job['state']=='PAUSED' and b.job['owned']==5 and not b.job['pending']
    b.advance()
    assert len(a.posts)==1

def test_external_position_and_drift(bot):
    c,b,a=bot
    run=start(c);b.advance()
    a.size=8;b.step()
    assert b.job['state']=='REVIEW' and len(a.posts)==1
    assert action(c,run,'close').status_code==400 and len(a.posts)==1
    a.size=5;a.position_price=45000
    assert action(c,run,'close').status_code==400
    assert len(a.posts)==1

def test_cap_stale_quote_changed_strategy_and_margin(bot):
    c,b,a=bot
    start(c,dict(START,allocation=1.65));b.advance()
    assert a.posts[0]['size']==1
    a.size=0;b.advance()
    b.cfg['risk']['stop_usd']=1.3;b.advance()
    assert len(a.posts)==1 and b.job['state']=='PAUSED'

def test_stale_quote_and_session_timeout(bot):
    c,b,a=bot
    run=start(c);b.market.badstamp=True;b.advance()
    assert not a.posts and b.job['state']=='PAUSED'
    b.market.badstamp=False
    assert action(c,run,'resume').status_code==200
    b.advance();assert a.size==5
    b.job['deadline']=time.monotonic()-1;b.step()
    assert not b.active and not a.size

def test_rejected_pauses_without_retry(bot):
    c,b,a=bot
    a.mode='reject';start(c);b.advance();b.advance()
    assert len(a.posts)==1 and b.job['state']=='PAUSED' and b.committed(b.owner)==0

def test_short_and_target(bot):
    c,b,a=bot
    b.cfg['risk']['allow_short']=True
    b.cfg['rules']['SHORT']=[{'left':'slow_ema','op':'gt','right':'fast_ema'}]
    b.market.trend=-1
    start(c);b.advance()
    assert a.size==-5
    b.market.mark=41999;b.step()
    assert not a.size and a.posts[-1]['side']=='buy' and a.posts[-1]['reduce_only']

def test_daily_commitment_and_no_same_candle_retry(bot):
    c,b,a=bot
    b.cfg['risk']['daily_loss_usd']=2
    start(c);b.advance()
    assert len(a.posts)==1
    a.size=0;b.advance();b.advance()
    assert len(a.posts)==1 and b.events(b.owner)['events'][0]['category']=='BLOCK'

def test_allocation_below_gross_stop_prevents_entry(bot):
    c,b,a=bot
    start(c,dict(START,allocation=1));b.advance()
    assert not a.posts and b.events(b.owner)['events'][0]['category']=='BLOCK'

def test_permission_cannot_be_taken_over(bot):
    c,b,a=bot
    run=start(c)
    another=TestClient(c.app)
    assert connect(another).status_code==200
    assert another.get(PREFIX+'/status').json()['busy']
    assert action(another,run,'stop').status_code==400
    assert not b.cancel.is_set()
    assert post(another,'review',START).status_code==400
    b.advance();assert len(a.posts)==1
    a.size=0;b.step();assert not b.job['owned']
    assert action(c,run,'stop').status_code==200

def test_duplicate_reservation_and_manual_interlock(bot):
    c,b,a=bot
    run=start(c)
    b.store.db.execute("INSERT INTO demo_entries VALUES(?,?,?,?)",(b.tag(b.owner),27,b.market.last+300,'existing'))
    b.store.db.commit()
    b.advance()
    assert not a.posts and 'already attempted' in b.job['error']
    r=c.post('/api/exchange/submit',headers=HDR,json={})
    assert 'Stop the Demo bot' in r.text
    assert action(c,run,'stop').status_code==200

def test_production_session_cannot_authorize_automation(bot,monkeypatch):
    c,b,a=bot
    monkeypatch.setenv('GLASSBOX_ACCESS_PASSWORD','a-secure-testing-password')
    monkeypatch.setenv('GLASSBOX_ALLOW_LIVE_TRADING','1')
    s=next(iter(b.registry.values()))
    s['env']='live'
    with pytest.raises(ValueError,match='testnet only'):b.review(s,START)
    assert not a.posts

def test_persist_ack_before_delayed_position_read(bot,monkeypatch):
    c,b,a=bot
    start(c)
    original=b.position
    def delayed(*args):
        if a.posts:raise exchange.ExchangeError('Position read timed out')
        return original(*args)
    monkeypatch.setattr(b,'position',delayed)
    b.advance()
    assert len(a.posts)==1 and b.job['state']=='REVIEW'
    pending=c.get('/api/exchange/journal').json()['attempts'][0]
    assert pending['status']=='PENDING' and b.job['pending']['detail']['exchange']['id']==101
    import json
    assert json.loads(b.store.fetch('SELECT detail FROM exchange_attempts')[0]['detail'])['exchange']['id']==101
    monkeypatch.setattr(b,'position',original)
    b.step()
    assert len(a.posts)==1 and b.job['owned']==5 and b.job['error']==''

def test_window_next_candle(bot):
    c,b,a=bot
    data=post(c,'review',START).json()
    assert not data['window_short'] and data['next_close']==demo_bot.instant(b.market.last+600)
    start(c)
    session=c.get(PREFIX+'/status').json()['session']
    assert session['next_close']==data['next_close'] and not session['stopping']

def test_judge_https_cookie_and_demo_ownership(bot,monkeypatch):
    import secrets
    c,b,a=bot
    pw=secrets.token_urlsafe(22)
    monkeypatch.setenv('GLASSBOX_ACCESS_PASSWORD',pw)
    monkeypatch.setenv('GLASSBOX_HOSTED','1')
    monkeypatch.setenv('GLASSBOX_JUDGE_MODE','1')
    owner=TestClient(c.app,base_url='https://testserver')
    assert owner.get(PREFIX+'/status').status_code==401
    owner.auth=('glassbox',pw)
    r=connect(owner)
    assert r.status_code==200 and 'Secure' in r.headers['set-cookie']
    run=start(owner)
    other=TestClient(c.app,base_url='https://testserver')
    other.auth=owner.auth
    assert other.get(PREFIX+'/status').json()['busy']
    assert action(other,run,'emergency').status_code==400
    assert action(owner,run,'stop').status_code==200
    assert connect(owner,'live').status_code==400
    assert not a.posts
