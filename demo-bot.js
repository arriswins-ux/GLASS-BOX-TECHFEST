/* The browser only authorizes and displays sessions. All trading runs server-side. */
(() => {
  'use strict';
  const el=id=>document.getElementById('bot-'+id);
  const endpoint='/api/exchange/auto';
  const get=path=>api(endpoint+path);
  const post=(path,body)=>api(endpoint+path,'POST',body);
  const visible=()=>document.getElementById('page-auto').classList.contains('visible');
  const show=(id,on)=>el(id).classList.toggle('hidden',!on);
  const text=(id,v)=>{el(id).textContent=v??'—'};
  const usd=v=>v===null||v===undefined||v===''?'—':'$'+fmt(v,2);
  const formatTime=v=>v?fmtIST(v):'—';
  const json=v=>JSON.stringify(v,null,2);
  const error=message=>{show('error',Boolean(message));text('error',message||'')};
  const safeText=v=>escapeHtml(v??'—');
  const facts=(id,pairs)=>{el(id).innerHTML=pairs.map(([k,v])=>'<div><span>'+safeText(k)+'</span><b>'+safeText(v)+'</b></div>').join('')};
  let plan=null, current=null, connected=false, lastEvents='', selected='', older=0, next=0, serial=0;
  let loading=false, fillsSeq=0;
  const active=()=>Boolean(current?.active);
  const syncHeader=()=>{
    const j=active()?current.session:null;
    document.dispatchEvent(new CustomEvent('gb-demo-session',{detail:j?{
      run:j.run,state:j.state,name:j.strategy.name,symbol:j.strategy.symbol,timeframe:j.strategy.timeframe
    }:null}));
  };
  const instrument=()=>active()?String(current.session.strategy_id):el('strategy').value;
  const busy=async(btn,fn)=>{
    if(btn.disabled)return;
    btn.disabled=true;error('');
    try{await fn()}catch(e){error(e.message)}finally{btn.disabled=false;syncButtons()}
  };
  function invalidate(){
    plan=null;show('review-area',false);el('phrase').value='';el('start').disabled=true;
  }
  function syncButtons(){
    el('start').disabled=!plan||el('phrase').value!==plan.phrase||active();
    const j=current?.session;
    for(const button of el('actions').querySelectorAll('button')){
      const a=button.dataset.bot;
      button.disabled=!active()||(a==='pause'&&j.state!=='RUNNING')||
        (a==='resume'&&(j.state!=='PAUSED'||!!j.pending||!!j.exit_incomplete||j.stopping))||
        (a==='close'&&(!j.owned||!!j.pending));
    }
  }
  function wallet(a){
    text('balance',usd(a.wallet?.balance));text('available',usd(a.wallet?.available_balance));
    text('blocked',usd(a.wallet?.blocked_margin));text('reserved',usd(a.reserved));
    text('asof','Wallet checked '+formatTime(a.checked));
  }
  function account(a){
    wallet(a);show('position',true);
    text('contract-title',a.symbol+' · Delta position');
    const n=Number(a.position.size);
    const side=n>0?'LONG':n<0?'SHORT':'FLAT';
    text('position-state',side);
    el('position-state').className='tag '+(n>0?'green':n<0?'live-mode':'muted-tag');
    facts('contract',[['Contracts',Math.abs(n)],['Entry price',n?usd(a.position.entry_price):'—'],
      ['Delta leverage',a.leverage+'×'],['Open / pending orders',a.open_orders.length],
      ['Lot multiplier',a.multiplier],['Tick size',a.tick],['Product ID',a.product_id],['Position checked',formatTime(a.checked)],
      ...['realized_pnl','unrealized_pnl'].filter(k=>a.position[k]!=null).map(k=>[k==='realized_pnl'?'Reported realized P&L':'Reported unrealized P&L',usd(a.position[k])])]);
    text('book',json(a.open_orders));
  }
  function timeline(d){
    const key=JSON.stringify([d.events.map(x=>x.id),d.more]);
    if(key===lastEvents)return;
    const expanded=new Set([...el('events').querySelectorAll('details[open]')].map(e=>e.dataset.record));
    const answers=new Map([...el('events').querySelectorAll('[data-answer]')].map(e=>[e.dataset.answer,e.textContent]));
    lastEvents=key;next=d.events.at(-1)?.id||0;
    show('pages',d.more||older>0);el('older').disabled=!d.more;
    el('events').innerHTML=d.events.map(row=>{
      const ev=row.detail, result=ev.result?' · '+ev.result:'';
      const explain=['SIGNAL_CHECK','BLOCK','APPROVE','RESIZE','EXIT'].includes(row.category);
      return '<div class="event-row" data-category="'+safeText(row.category)+'"><time>'+safeText(formatTime(row.created))+
        '<br>#'+safeText(row.run)+'</time><div><b>'+safeText(row.category+result)+'</b><p>'+safeText(ev.explanation)+'</p>'+
        '<details class="v5-details" data-record="'+row.id+'" '+(expanded.has(String(row.id))?'open':'')+'><summary>Decision record</summary><pre>'+safeText(json(ev))+'</pre></details>'+
        (explain?'<button class="btn subtle small ai-explain" data-why="'+row.id+'">Explain with Nemotron</button><p data-answer="'+row.id+'">'+safeText(answers.get(String(row.id))||'')+'</p>':'')+'</div></div>';
    }).join('')||'<div class="empty">No automated Demo decisions yet. Start a session to record signals and orders.</div>';
  }
  function render(d){
    const oldError=current?.session?.error;
    current=d;connected=d.connected;
    syncHeader();
    if(oldError&&el('error').textContent===oldError&&!d.session?.error)error('');
    show('connect-panel',!connected||d.busy);show('workspace',connected&&!d.busy);
    if(!connected||d.busy){
      invalidate();lastEvents='';older=0;
      text('connect-state',d.busy?'IN USE':'CONNECT DEMO');
      text('connect-hint',d.busy?'Another browser is running the Demo bot on this server. Use the browser that started it.':'Open Delta Exchange Connection and verify your Demo key and secret here in the same browser.');
      return;
    }
    if(active())invalidate();
    show('setup',!active());show('current',!!d.session);
    const j=d.session;
    if(j){
      text('run-title','#'+j.run+' · '+j.strategy.name+' · '+j.strategy.symbol+' / '+j.strategy.timeframe);
      text('state',j.state);el('state').className='tag '+(j.state==='RUNNING'?'green':j.state==='REVIEW'?'live-mode':'amber');
      text('message',j.message);
      facts('run-data',[['Allocated margin',usd(j.allocation)],['Requested lots',j.requested],
        ['Bot position (signed lots)',j.owned],['Session ends',formatTime(j.ends)],
        ['Poll time',formatTime(j.checked)],['Last candle open',formatTime(j.bar)],
        ['Stop trigger',usd(j.stop)],['Target trigger',usd(j.target)],
        ...(active()?[['Next candle close',formatTime(j.next_close)],['Last mark',usd(j.mark)]]:[]),
        ...(j.pending?[['Unresolved order',j.pending.client_id]]:[])]);
      show('actions',active());show('stop-note',active());
      if(j.error&&active())error(j.error);
      if(active())el('strategy').value=String(j.strategy_id);
    }
    if(!older)timeline(d);
    syncButtons();
  }
  async function loadFills(){
    const sid=instrument(), seq=++fillsSeq;
    if(!sid||!connected){show('fills',false);return}
    show('fills',true);
    try{
      const out=await get('/fills/'+sid);
      if(seq!==fillsSeq||sid!==instrument())return;
      text('fills-scope',out.symbol+' · Up to 50 recent account fills for this contract, including trades outside this bot.');
      el('fill-rows').innerHTML=out.fills.map(f=>'<tr>'+[formatTime(f.created_at),f.order_id,f.side,f.size,f.price,f.commission,f.settling_asset_symbol].map(v=>'<td>'+safeText(v)+'</td>').join('')+'</tr>').join('')||
        '<tr><td colspan="7">No fills returned for this contract. An accepted order can remain unfilled.</td></tr>';
    }catch(e){if(seq===fillsSeq){text('fills-scope',e.message);el('fill-rows').textContent=''}}
  }
  async function refreshAccount(){
    const sid=instrument(), seq=++serial;
    if(!connected||current?.busy)return;
    const a=await get(sid?'/account/'+sid:'/wallet');
    if(seq!==serial||sid!==instrument())return;
    if(sid)account(a);else{wallet(a);show('position',false)}
    await loadFills();
  }
  async function refresh(full=false){
    if((!visible()&&!active()&&!full)||loading)return;
    loading=true;
    try{
      const d=await get('/status');
      const previously=active(), previousId=current?.events?.[0]?.id;
      render(d);
      if(visible()&&d.connected&&!d.busy&&(full||active()||previously||previousId!==d.events?.[0]?.id))await refreshAccount();
    }catch(e){error(e.message)}
    finally{loading=false}
  }
  function strategiesList(){
    const existing=el('strategy').value||selected;
    const valid=strategies.filter(s=>s.kind==='futures'&&s.risk?.risk_schema===2);
    picker('bot-strategy','Select a saved strategy',valid,existing);
    if(!valid.length)el('strategy').options[0].textContent='Create a USD-risk futures strategy first';
  }
  async function open(){
    invalidate();error('');older=0;lastEvents='';strategiesList();
    await refresh(true);
  }
  el('strategy').onchange=()=>{selected=instrument();invalidate();error('');show('position',false);show('fills',false);refreshAccount().catch(e=>error(e.message))};
  for(const id of ['lots','allocation'])el(id).oninput=invalidate;
  el('review').onclick=()=>busy(el('review'),async()=>{
    invalidate();
    const body={strategy_id:Number(picked('bot-strategy','a saved futures strategy')),allocation:num('bot-allocation'),lots:num('bot-lots')};
    const r=await post('/review',body);
    if(String(r.strategy_id)!==instrument()||Number(el('lots').value)!==r.requested||Number(el('allocation').value)!==r.allocation)throw Error('Inputs changed. Review the session again.');
    plan=r;account(r.account);
    const st=r.strategy,g=st.risk;
    facts('plan',[['Strategy',st.name],['Instrument',st.symbol+' / '+st.timeframe],['Allocated',usd(r.allocation)],['Lots requested',r.requested],
      ['Delta leverage',r.leverage+'×'],['Risk per trade',usd(g.risk_usd)],['Daily limit',usd(g.daily_loss_usd)],['Maximum lots',g.max_lots],
      ['Gross stop',usd(g.stop_usd)],['Gross target',usd(g.target_usd)],['Anomaly guard',g.ai_enabled?'On':'Off'],['Short entries',g.allow_short?'Allowed':'Disabled'],
      ['Next candle close',formatTime(r.next_close)],['Session limit',r.minutes+' min']]);
    show('window-warning',r.window_short);
    text('rules',json({strategy:st,global_caps:r.caps}));show('review-area',true);el('review-area').scrollIntoView({block:'start'});
  });
  el('phrase').oninput=syncButtons;
  el('discard').onclick=invalidate;
  el('start').onclick=()=>busy(el('start'),async()=>{
    if(!plan)return;
    const body={token:plan.token,confirmation:el('phrase').value};
    invalidate();
    const d=await post('/start',body);render(d);el('current').scrollIntoView({block:'start'});
    await refreshAccount();
  });
  for(const btn of el('actions').querySelectorAll('button')){
    btn.onclick=()=>busy(btn,async()=>{
      const a=btn.dataset.bot;
      if(['stop','close'].includes(a)&&!confirm('Stop entries and request a reduce-only close of the verified Demo position?'))return;
      try{const d=await post('/control/'+a,{run:current.session.run});render(d);await refreshAccount()}
      catch(e){await refresh(true);throw e}
    });
  }
  el('events').onclick=async event=>{
    const btn=event.target.closest('[data-why]');if(!btn)return;
    const id=btn.dataset.why;
    await busy(btn,async()=>{
      const r=await post('/explain/'+id,{});
      const out=el('events').querySelector('[data-answer="'+id+'"]');
      if(out)out.textContent=explanationText(r);
    });
  };
  el('latest').onclick=()=>{older=0;lastEvents='';refresh()};
  el('older').onclick=()=>{if(next)get('/events?before='+next).then(d=>{older=next;timeline(d);el('events').scrollTop=0}).catch(e=>error(e.message))};
  el('refresh').onclick=()=>busy(el('refresh'),async()=>{strategiesList();await refresh(true)});
  el('check-fills').onclick=()=>busy(el('check-fills'),loadFills);
  new MutationObserver(()=>{if(visible())open()}).observe(document.getElementById('page-auto'),{attributes:true,attributeFilter:['class']});
  new MutationObserver(strategiesList).observe(document.getElementById('p-strategy'),{childList:true});
  document.addEventListener('gb-demo-recover',()=>refresh(true));
  setInterval(()=>{if(visible()||active())refresh()},10000);
})();
