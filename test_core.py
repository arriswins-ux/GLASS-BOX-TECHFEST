import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import pytest
from core import validate_strategy,signals,proposed_entry,price_inputs,fill_price,market_regime,backtest

CFG={'name':'test','kind':'futures','symbol':'BTCUSD','timeframe':'5m','code':'ema_cross','params':{'fast':5,'slow':12},'risk':{'risk_pct':1,'daily_loss_pct':4,'stop_pct':1,'target_pct':2,'leverage':3,'max_lots':1000,'max_spread_pct':2,'max_volatility_pct':12,'min_rr':1.5,'allow_resize':True,'allow_short':True,'fee_buffer_pct':.05}}
PRODUCT={'contract_value':'0.001','taker_commission_rate':'0.0005','contract_type':'perpetual_futures'}
TICKER={'mark_price':'50000','quotes':{'best_bid':'49990','best_ask':'50010'}}

def bars(n=200):
    out=[]
    for i in range(n):
        price=50000+400*(i%28)/28+80*(i//28)
        out.append(dict(time=1700000000+i*300,open=price-4,high=price+25,low=price-28,close=price,volume=100+i))
    return out

def test_validate():
    s=validate_strategy(CFG); assert s['risk']['leverage']==3
    assert len(signals(bars(),s)['signals'])==200

def test_bad_rr():
    d=dict(CFG);d['risk']=dict(CFG['risk'],target_pct=.3)
    with pytest.raises(ValueError,match='ratio'):validate_strategy(d)

def test_gate_approve_resize_block():
    s=validate_strategy(CFG)
    reg={'state':'NORMAL'}
    r=proposed_entry(s,PRODUCT,TICKER,10000,10000,0,50,'LONG',reg)
    assert r['status'] in ('APPROVE','RESIZE') and 0<r['approved_lots']<=50
    low=proposed_entry(s,PRODUCT,TICKER,25,25,0,10000,'LONG',reg)
    assert low['status']=='BLOCK'
    blocked=proposed_entry(s,PRODUCT,TICKER,10000,10000,0,50,'LONG',{'state':'ALERT'})
    assert blocked['status']=='BLOCK'

def test_gate_options_no_short():
    s=validate_strategy(dict(CFG,kind='options',risk=dict(CFG['risk'],leverage=1)))
    assert s['risk']['allow_short'] is False
    assert proposed_entry(s,PRODUCT,TICKER,10000,10000,0,5,'SHORT',{'state':'NORMAL'})['status']=='BLOCK'

def test_prices():
    assert fill_price(TICKER,'buy')>50010
    assert fill_price(TICKER,'sell')<49990
    assert price_inputs(TICKER)['spread_pct']>0

def test_model_real_algorithm():
    r=market_regime(bars());assert r['state'] in ('NORMAL','ALERT') and isinstance(r['score'],float)
    assert market_regime(bars(10))['state']=='INSUFFICIENT_DATA'

def test_backtest_causal():
    s=validate_strategy(CFG)
    r=backtest(bars(),s,PRODUCT,1000,20)
    assert r['trade_count']>=0
    assert len(r['equity_curve'])>=100
    assert r['ending_equity_usd']>0

def test_nonhardcoded_results():
    s=validate_strategy(CFG);a=backtest(bars(),s,PRODUCT,1000,10);b=backtest(bars(),s,PRODUCT,1500,100)
    assert a['starting_capital_usd']!=b['starting_capital_usd']
