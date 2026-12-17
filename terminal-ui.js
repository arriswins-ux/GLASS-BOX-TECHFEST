/* Presentation only: reflect existing rendered session and connection information.
   No new network requests, timers, trading events, storage or application state. */
(() => {
  'use strict';
  const byId = id => document.getElementById(id);
  let demo=null;
  const update = () => {
    const active = document.querySelector('#paper-sessions [data-session-state="RUNNING"], #paper-sessions [data-session-state="PAUSED"]');
    const preferDemo=demo&&(!active||byId('page-auto').classList.contains('visible'));
    const session = preferDemo?{sessionId:demo.run,sessionName:demo.name,sessionState:demo.state,
      sessionSymbol:demo.symbol,sessionTimeframe:demo.timeframe}:active?.dataset;
    byId('terminal-session-label').textContent=preferDemo?'AUTOMATED DELTA DEMO':'ACTIVE PAPER SESSION';
    byId('terminal-session').textContent = session ? '#' + session.sessionId + ' · ' + session.sessionName + ' · ' + session.sessionState : 'None';
    byId('terminal-instrument').textContent = session ? session.sessionSymbol + ' / ' + session.sessionTimeframe : '—';
    const mode = byId('terminal-mode');
    const exchange = byId('page-demo').classList.contains('visible');
    const verified = byId('d-status-pill').textContent;
    const autoView = byId('page-auto').classList.contains('visible');
    const label = demo ? 'DEMO · '+demo.state+(active?' / PAPER':'') : autoView ? (verified==='DEMO VERIFIED'?'DEMO · TESTNET':'DEMO · CONNECT FIRST') : exchange
      ? (verified === 'LIVE VERIFIED' ? 'LIVE · VERIFIED' : verified === 'DEMO VERIFIED' ? 'DEMO · VERIFIED' : 'EXCHANGE · NOT CONNECTED')
      : (active || byId('page-paper').classList.contains('visible') || byId('page-journal').classList.contains('visible') ? 'PAPER · SIMULATED' : 'NO ACTIVE SESSION');
    mode.textContent = label;
    mode.className = 'tag ' + (demo?.state==='REVIEW'?'live-mode':demo?.state==='PAUSED'?'amber':label.startsWith('LIVE') ? 'live-mode' : label.startsWith('PAPER') || label.startsWith('EXCHANGE') || label.endsWith('CONNECT FIRST') ? 'amber' : label.startsWith('DEMO') ? 'green' : 'muted-tag');
    ['connection-badge','llm-state','ml-state','x-env'].forEach(id => {
      const el = byId(id);
      el.dataset.visualStatus = el.textContent.trim();
    });
    // A native select can clip long saved names; keep the exact selected label readable
    // below the control while retaining the same option, value and original callback.
    ['b-strategy','p-strategy','v-strategy','x-strategy','j-session','s-symbol'].forEach(id => {
      const el = byId(id);
      const full = byId(id+'-full-option');
      const option = el.selectedOptions[0];
      full.textContent = el.value && option ? option.textContent : '';
      full.hidden = !full.textContent;
    });
  };
  ['b-strategy','p-strategy','v-strategy','x-strategy','j-session','s-symbol'].forEach(id => {
    const el = byId(id);
    const full = document.createElement('small');
    full.id = id+'-full-option';
    full.className = 'full-option';
    full.dataset.uiOnly = '';
    full.hidden = true;
    el.insertAdjacentElement('afterend', full);
    el.addEventListener('change', update);
  });
  document.addEventListener('gb-demo-session',e=>{demo=e.detail;update()});
  const observer = new MutationObserver(update);
  ['paper-sessions', 'd-status-pill', 'breadcrumb-page', 'connection-badge', 'llm-state', 'ml-state', 'x-env', 'b-strategy', 'p-strategy', 'v-strategy', 'x-strategy', 'j-session', 's-symbol'].forEach(id =>
    observer.observe(byId(id), {childList:true, subtree:true, characterData:true})
  );
  update();
})();
