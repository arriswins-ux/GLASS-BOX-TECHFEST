import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import pytest
from core import validate_strategy, signals, backtest
from rule_engine import evaluate_rules,validate_rules,describe
from test_core import CFG,PRODUCT,bars

def strategy(rules):
    return validate_strategy({**CFG,'rules':rules})

def test_no_rules_preselected_requires_long_entry():
    with pytest.raises(ValueError,match='LONG entry'):
        strategy({'LONG':[],'SHORT':[],'EXIT_LONG':[],'EXIT_SHORT':[]})

def test_thresholds_are_user_values_and_change_signals():
    base={'LONG':[{'left':'fast_ema','op':'gt','right':'slow_ema'}], 'SHORT':[], 'EXIT_LONG':[], 'EXIT_SHORT':[]}
    s1=strategy(base)
    assert s1['rules']['LONG'][0]['op']=='gt'
    output1=signals(bars(),s1)['signals']
    base2={'LONG':[{'left':'close','op':'gt','right':'number','value':1000000000}], 'SHORT':[], 'EXIT_LONG':[], 'EXIT_SHORT':[]}
    output2=signals(bars(),strategy(base2))['signals']
    assert output1!=output2
    assert not any(output2)

def test_crossover_requires_actual_cross():
    rules=validate_rules({'LONG':[{'left':'fast_ema','op':'cross_above','right':'slow_ema'}]},'ema_cross','futures')
    ind={'fast_ema':[1,3,4,5],'slow_ema':[2,2,2,2]}
    b=[{'close':x} for x in [1,2,3,4]]
    assert evaluate_rules(ind,b,rules,1)[0]=='LONG'
    assert evaluate_rules(ind,b,rules,2)[0] is None

def test_contextual_exits_and_entry_independence():
    rules=validate_rules({'LONG':[{'left':'close','op':'gt','right':'number','value':10}],
                          'EXIT_LONG':[{'left':'close','op':'gt','right':'number','value':20}]},'ema_cross','futures')
    b=[{'close':22},{'close':24}]
    assert evaluate_rules({},b,rules,1)[0]=='LONG'
    assert evaluate_rules({},b,rules,1,'LONG')[0]=='EXIT_LONG'

def test_no_free_text_code_execution_and_invalid_threshold():
    with pytest.raises(ValueError,match='valid indicator'):
        strategy({'LONG':[{'left':'__import__','op':'gt','right':'number','value':1}]})
    with pytest.raises(ValueError,match='numeric threshold'):
        strategy({'LONG':[{'left':'close','op':'gt','right':'number','value':'buy now'}]})

def test_rules_used_by_backtester():
    cfg=strategy({'LONG':[{'left':'close','op':'gt','right':'number','value':1}],
                  'EXIT_LONG':[{'left':'close','op':'lt','right':'number','value':1000000}]})
    result=backtest(bars(),cfg,PRODUCT,10000,5)
    assert result['trade_count']>0

