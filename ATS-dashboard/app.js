const byId = id => document.getElementById(id);
const dot = (color, text) => `<span class="dot ${color}"></span><strong>${esc(text)}</strong>`;
const pretty = date;
const list = a => a?.length ? a.map(esc).join(', ') : 'Unknown';
const readable = value => String(value ?? 'Unknown').toLowerCase().replaceAll('_', ' ');
const size = n => n == null ? 'Unknown' : n < 1024 ? `${n} B` : n < 1024**3 ? `${(n/1024**2).toFixed(1)} MiB` : `${(n/1024**3).toFixed(2)} GiB`;
let barData = [], loaded = {};

document.querySelectorAll('[role=tab]').forEach(button => button.addEventListener('click', () => {
  document.querySelectorAll('[role=tab]').forEach(b => b.setAttribute('aria-selected', String(b === button)));
  document.querySelectorAll('[role=tabpanel]').forEach(p => p.hidden = p.id !== button.dataset.tab);
  if (button.dataset.tab === 'health' && !loaded.health) loadHealth();
  if (button.dataset.tab === 'bars' && !loaded.bars) loadBars();
}));

async function getData(path) {
  const response = await fetch(path, {cache:'no-store'}), data = await response.json();
  if (!response.ok) throw new Error(data.error || 'Unable to load data');
  return data;
}

function chip(color,label,value,sub,detailHtml){
  const id=detailHtml?'chip-'+Math.random().toString(36).slice(2,8):'';
  return `<div class="stat-chip${detailHtml?' chip-expandable':''}">${detailHtml?`<button type="button" class="chip-open" data-detail="${id}" aria-expanded="false">`:''}<span class="dot ${color}"></span><div><strong>${esc(label)}</strong><div class="stat-value">${value}</div>${sub?`<small>${sub}</small>`:''}</div>${detailHtml?'</button>':''}${detailHtml?`<div class="chip-detail" id="${id}" hidden>${detailHtml}</div>`:''}</div>`;
}
async function loadHealth() {
  const state = byId('health-status'); state.className = 'status'; state.textContent = 'Reading ATS status…';
  for (const id of ['alerts','status-row','providers','jobs']) byId(id).innerHTML='';
  try {
    const d = await getData('/api/health'); loaded.health = true;
    state.textContent = `Refreshed ${dateRel(d.as_of)}`;
    const gateway = d.gateway;
    const sip=d.sip_gateway, sipRecent=sip && (Date.parse(d.as_of)-Date.parse(sip.updated_at))<90000;
    const sipQuiet=d.market_session?.sip_active===false;
    const sipColor=sipQuiet?'':sipRecent?(sip.connected&&!sip.error_code?'good':'bad'):'';
    const sipText=sipQuiet?d.market_session.sip_label:!sip?'Delayed SIP status unavailable':!sipRecent?'Delayed SIP status stale':sip.connected?'Delayed SIP connected':'Delayed SIP disconnected';
    const age = gateway ? (Date.parse(d.as_of) - Date.parse(gateway.updated_at)) / 1000 : Infinity;
    const recent = age >= -5 && age <= 30;
    const quietPeriod=d.market_session?.iex_active===false && !d.subscriptions;
    const gcolor = quietPeriod ? '' : !gateway || !recent ? '' : gateway.connected && !gateway.error_code ? 'good' : 'bad';
    const connection = !gateway ? 'No gateway report' : !recent ? 'Gateway report is stale' : gateway.error_code ? 'Gateway reports an error' : gateway.connected ? 'Connected' : 'Disconnected';
    const gtext = quietPeriod ? `${d.market_session.iex_label}; no active subscriptions · ${connection}` : connection;
    const alpaca=d.providers.find(p=>p.provider_id==='alpaca');
    const alpacaBreaker=alpaca?.open_until && Date.parse(alpaca.open_until)>Date.parse(d.as_of);
    const queue=d.queue, openBreakers=d.providers.filter(p=>p.open_until && Date.parse(p.open_until)>Date.parse(d.as_of));
    const stopped=d.services?.filter(s=>(s.State!=='running' || s.Health==='unhealthy') && !(quietPeriod && s.Service==='gateway')) || [];
    const overallIssues=[];
    if (d.system_consumer_calls!=null && d.system_consumer_limit!=null && d.system_consumer_calls>=d.system_consumer_limit) overallIssues.push('ATS shared daily system request allowance reached');
    if (d.scheduled_universe===null) overallIssues.push('Scheduled ticker configuration unavailable');
    else if (!d.scheduled_universe?.length) overallIssues.push('No active instruments are available for scheduled maintenance');
    if (!quietPeriod && (!gateway || !recent)) overallIssues.push('IEX gateway report unavailable or stale');
    else if (!quietPeriod && !gateway.connected) overallIssues.push('IEX gateway reports disconnected');
    if (openBreakers.length) overallIssues.push(`${openBreakers.length} provider circuit breaker(s) open`);
    if (d.services===null) overallIssues.push('Docker service state unavailable');
    else if (stopped.length) overallIssues.push(`${stopped.length} container(s) stopped or unhealthy`);
    if (queue.running_over_5m) overallIssues.push(`${queue.running_over_5m} running job(s) locked over 5 minutes`);
    if (d.quarantine) overallIssues.push({text:`${d.quarantine} unresolved quarantine record(s)`,jump:'quarantine'});
    if (queue.failed_24h) overallIssues.push({text:`${queue.failed_24h} failed jobs updated in the last 24 hours`,jump:'failed-24h'});
    byId('alerts').innerHTML=overallIssues.length
      ?`<div class="alert-strip">${overallIssues.map(x=>typeof x==='string'
          ?`<span class="alert-pill bad">${esc(x)}</span>`
          :`<button type="button" class="alert-pill bad alert-link" data-jump="${x.jump}">${esc(x.text)} ›</button>`
        ).join('')}</div>`
      :`<div class="alert-strip"><span class="alert-pill good">All clear — no signals detected</span></div>`;
    const disk=d.local_disk;
    const servicesOk=d.services===null?null:d.services.length-stopped.length;
    const servicesDetail=d.services===null?'':['postgres','app','worker','gateway','delayed-sip','frontend'].map(name=>{
      const s=d.services.find(x=>x.Service===name);
      const label=!s?'Not reported':s.Health?`${s.State} / ${s.Health}`:s.State;
      const ok=s?.Health==='healthy'||(!s?.Health&&s?.State==='running')||(name==='gateway'&&quietPeriod);
      return `<div>${dot(ok?'good':s&&s.State!=='running'?'bad':'',`${name}: ${label}`)}</div>`;
    }).join('');
    const queueDetail=`Oldest ready: ${dateRel(queue.oldest_ready)}<br>Oldest running lock: ${dateRel(queue.oldest_running)}<br>${esc(queue.running_over_5m)} locked over 5 minutes<br>${esc(queue.failed_total)} failed in all retained history`;
    byId('status-row').innerHTML=[
      chip(gcolor,'IEX gateway',esc(gtext),gateway?`Last message ${dateRel(gateway.last_event_at)}`:'No report'),
      chip(alpacaBreaker?'bad':sipColor,'Delayed SIP',esc(alpacaBreaker?'Circuit breaker open':sipText),sip?`Last event ${dateRel(sip.last_event_at)}`:'No report'),
      chip(servicesOk===null?'':stopped.length?'bad':'good','Services',servicesOk===null?'Unknown':`${servicesOk}/${d.services.length} running`,stopped.length?`${esc(stopped.length)} stopped or unhealthy`:'',servicesDetail),
      chip(queue.failed_24h?'warn':'','Job queue',`${esc(queue.queued)} queued · ${esc(queue.running)} running`,`${esc(queue.failed_24h)} failed in 24h`,queueDetail),
      chip(d.quarantine?'warn':'','Quarantine',`${esc(d.quarantine)} unresolved`,'Rejected bars awaiting review'),
      chip(d.system_consumer_calls!=null&&d.system_consumer_limit!=null&&d.system_consumer_calls>=d.system_consumer_limit?'bad':'','ATS allowance',`${esc(d.system_consumer_calls??'Unknown')} / ${esc(d.system_consumer_limit??'Unknown')}`,'Shared daily request budget'),
      chip('','Database',esc(size(d.database_bytes)),disk?`${esc(size(disk.free))} free on host`:'Disk unknown'),
    ].join('');
    const schedules = d.scheduled || [];
    const labels={daily:'Daily',close:'After close',news:'News',reference:'Reference',sip_recovery:'SIP recovery',quality_check:'Quality check'};
    const scheduleCell=names=>{
      const jobs=names.map(name=>schedules.find(j=>j.name===name)).filter(Boolean);
      return jobs.length?jobs.map(j=>`<div>${dot(j.state==='DONE'?'good':j.state==='FAILED'?'bad':'warn',`${labels[j.name]||j.name}: ${readable(j.state)}`)}<small>${dateRel(j.updated_at)}${j.error?` · ${esc(j.error)}`:''}</small></div>`).join(''):'<span class="muted">None recorded</span>';
    };
    const usageCell=id=>{
      const u=d.usage.find(x=>x.provider_id===id), limits=d.limits?.[id]||{}, calls=u?.calls;
      if(limits.daily_calls==null) return '<span class="muted">No daily limit configured</span>';
      const n=calls==null?'Unknown':Number(calls).toLocaleString();
      const pct=calls==null?0:Math.min(100,calls/limits.daily_calls*100);
      const blocked=calls!=null && calls>=limits.background_cap;
      const total=calls!=null && calls>=limits.daily_calls;
      const barColor=total?'bad':blocked?'warn':'';
      return `${dot(barColor,total?'Daily limit reached':blocked?'Scheduled work blocked':calls==null?'Usage unknown':'Within limits')}<small>${n} / ${Number(limits.daily_calls).toLocaleString()} calls today${limits.requests_per_min==null?'':` · ${esc(limits.requests_per_min)}/min limit`}</small><div class="usage-bar"><div class="usage-fill ${barColor}" style="width:${pct}%"></div></div>`;
    };
    const latestFor=(id,feed)=>d.coverage_activity.filter(a=>a.provider_id===id&&(!feed||a.feed===feed)).map(a=>a.last_reported).sort().at(-1);
    const group=title=>`<tr class="section-row"><th colspan="5" scope="rowgroup">${esc(title)}</th></tr>`;
    let html=`<div class="scroll"><table class="provider-table"><thead><tr><th>Provider / feed</th><th>Connection</th><th>Latest activity</th><th>Related jobs</th><th>Quota and utilization</th></tr></thead><tbody>`;
    html+=group('Market data');
    html+=`<tr><td><strong>Alpaca · IEX</strong><small>Live stream</small></td><td>${dot(gcolor,gtext)}</td><td><small>${dateRel(gateway?.last_event_at)}</small></td><td>${scheduleCell(['daily','close'])}</td><td><strong>${esc(d.subscriptions)}</strong> subscriptions<small> / ${esc(d.limits?.alpaca?.ws_slots??'Unknown')} slots</small></td></tr>`;
    html+=`<tr><td><strong>Alpaca · SIP</strong><small>Delayed 15 min</small></td><td>${dot(alpacaBreaker?'bad':sipColor,alpacaBreaker?'Circuit breaker open':sipText)}</td><td><small>${dateRel(latestFor('alpaca','SIP'))}</small></td><td>${scheduleCell(['sip_recovery','daily','close'])}</td><td>${usageCell('alpaca')}</td></tr>`;
    const ids=[...new Set([...(d.configured_providers||[]),...d.providers.map(p=>p.provider_id),...d.activity.map(a=>a.provider_id),...d.coverage_activity.map(a=>a.provider_id)])].filter(id=>!['alpaca','ats_derived'].includes(id));
    const related={sec_edgar:['reference','daily'],openfigi:['reference'],fmp:['reference'],marketaux:['news'],finnhub:['news'],tiingo:[]};
    const categories=[['Reference and fundamentals',['sec_edgar','openfigi','fmp']],['News and other providers',['finnhub','marketaux','tiingo']]];
    const ordered=new Set();
    for(const [title,known] of categories){
      const members=known.filter(id=>ids.includes(id)); if(!members.length) continue; html+=group(title);
      for(const id of members){ordered.add(id);html+=providerRow(id)}
    }
    const remaining=ids.filter(id=>!ordered.has(id)).sort(); if(remaining.length){html+=group('Other providers'); for(const id of remaining) html+=providerRow(id)}
    function providerRow(id){
      const p=d.providers.find(x=>x.provider_id===id),breaker=p?.open_until&&Date.parse(p.open_until)>Date.parse(d.as_of);
      const activity=d.activity.filter(a=>a.provider_id===id).sort((a,b)=>Date.parse(b.last_stored)-Date.parse(a.last_stored));
      const reference=d.reference_activity?.find(a=>a.provider_id===id)?.last_stored;
      const observed=[activity[0]?.last_stored,reference].filter(Boolean).sort().at(-1);
      const recentData=observed && Date.parse(d.as_of)-Date.parse(observed)<=86400000;
      return `<tr><td><strong>${esc(({sec_edgar:'SEC EDGAR',openfigi:'OpenFIGI',fmp:'FMP',finnhub:'Finnhub',marketaux:'Marketaux',tiingo:'Tiingo'})[id]||id)}</strong></td><td>${dot(breaker?'bad':p?.failures?'warn':recentData?'good':'',breaker?'Circuit breaker open':p?.failures?`${esc(p.failures)} failure(s) recorded`:recentData?'Data received in last 24h':'Status unknown')}</td><td><small>${dateRel(observed)}</small></td><td>${scheduleCell(related[id]||[])}</td><td>${usageCell(id)}</td></tr>`;
    }
    html+='</tbody></table></div>';
    byId('providers').innerHTML=html;
    byId('about-extra').textContent=`Usage recorded for ${d.usage_day} (database timezone). Scheduled-work threshold is 40% of the configured daily budget, applied to total provider calls. Tiingo's configured monthly limits (500 unique symbols, 1 GB) are not tracked here. No backup or restore verification is currently tracked.`;
    const groups=d.failure_groups||[];
    const jobNames={bars:'Historical bars',extended_backfill:'Extended-hours SIP backfill',sip_recovery:'SIP recovery',schedule_sip_recovery:'SIP recovery scheduling',daily:'Daily bars',content:'News and fundamentals',actions:'Corporate actions',hydrate:'Instrument setup',reconcile:'IEX reconciliation',refresh_daily:'Daily scheduling',refresh_news:'News scheduling',refresh_reference:'Reference scheduling',quality_scan:'Data quality scan'};
    const nameOf=kind=>jobNames[kind]||kind.replaceAll('_',' ');
    const errors={QUOTA_EXHAUSTED:'Request limit reached',INCOMPLETE_CHUNK:'Incomplete coverage',PROVIDER_UNAVAILABLE:'Provider unavailable',MALFORMED_RESPONSE:'Unexpected provider response',UNAUTHORIZED:'Authorization failed'};
    const reason=code=>errors[code]||code||'Not recorded';
    const nextRuns=d.next_scheduled_runs||{};
    const scheduleRows=schedules.map(j=>`<tr><td>${esc(labels[j.name]||readable(j.name))}<small> job #${esc(j.id)}</small></td><td>${dot(j.state==='DONE'?'good':j.state==='FAILED'?'bad':'warn',readable(j.state))}</td><td><small>${dateRel(j.scheduled_for)}</small></td><td><small>${nextRuns[j.name]?dateRel(nextRuns[j.name]):'Unknown'}</small></td><td>${esc(reason(j.error))}</td></tr>`).join('');
    const ext=d.extended_backfill;
    const recovery=d.sip_recovery;
    const extLine=ext?`<span>Extended-hours backfill: ${esc(ext.queued)}q · ${esc(ext.running)}r · ${esc(ext.done)} done · ${ext.failed?`<strong class="bad-text">${esc(ext.failed)} failed</strong>`:'0 failed'}${ext.unverified_empty_windows?` · ${esc(ext.unverified_empty_windows)} empty windows to review`:''}</span>`:'';
    const recoveryLine=recovery?`<span>SIP recovery: ${esc(recovery.queued)}q · ${esc(recovery.running)}r · ${esc(recovery.done)} done · ${recovery.failed?`<strong class="bad-text">${esc(recovery.failed)} failed</strong>`:'0 failed'}${recovery.quota_wait?` · ${esc(recovery.quota_wait)} waiting on allowance`:''}</span>`:'';
    byId('jobs').innerHTML=`<div class="stat-inline"><span>${esc(queue.queued)} queued</span><span>${esc(queue.running)} running${queue.running_over_5m?` (<strong class="bad-text">${esc(queue.running_over_5m)} over 5m</strong>)`:''}</span>${queue.failed_24h?`<button type="button" class="stat-link" data-jump="failed-24h"><strong class="bad-text">${esc(queue.failed_24h)} failed in 24h</strong> ›</button>`:'<span>0 failed in 24h</span>'}<span>${esc(queue.failed_total)} failed in history</span>${extLine}${recoveryLine}</div><h3>Scheduled job status</h3>${scheduleRows?`<div class="scroll"><table class="provider-table"><thead><tr><th>Schedule</th><th>Status</th><th>Last run at</th><th>Next scheduled run at</th><th>Reason</th></tr></thead><tbody>${scheduleRows}</tbody></table></div>`:'<p>No scheduled runs recorded.</p>'}<h3>Failure reasons in the last 24 hours</h3>${groups.length?`<div class="scroll"><table class="provider-table"><thead><tr><th>Work</th><th>Reason</th><th>Jobs</th><th>Last update</th></tr></thead><tbody>${groups.map(g=>`<tr><td>${esc(nameOf(g.kind))}</td><td>${esc(reason(g.error))}</td><td>${esc(g.total)}</td><td><small>${dateRel(g.last_update)}</small></td></tr>`).join('')}</tbody></table></div>`:'<p>No currently failed jobs were updated in the last 24 hours.</p>'}<details><summary>Recent failed jobs (${d.recent_failed.length})</summary><div class="scroll"><table class="provider-table"><thead><tr><th>Job</th><th>Instrument / data</th><th>Reason</th><th>Updated</th></tr></thead><tbody>${d.recent_failed.map((j,i)=>`<tr class="failed-row" data-detail="failed-${i}"><td>${esc(nameOf(j.kind))} · #${esc(j.id)}</td><td>${esc(val(j.instrument))} · ${esc(val(j.dataset))}</td><td>${esc(reason(j.error))}</td><td><small>${dateRel(j.updated_at)}</small></td></tr><tr class="failed-detail" id="failed-${i}" hidden><td colspan="4">Attempts: ${esc(j.attempts)}<br>Raw error: ${esc(j.error||'Not recorded')}<br>Last update: ${esc(pretty(j.updated_at))}</td></tr>`).join('')}</tbody></table></div></details><details id="failed-24h-detail"><summary>All failed jobs in the last 24 hours (${esc(queue.failed_24h)})</summary><div id="failed-24h-table" class="scroll"><p class="muted">Loading…</p></div></details>`;
    const qu=byId('quarantine-detail-summary'); if(qu)qu.textContent=`Unresolved quarantine records (${esc(d.quarantine)})`;
    byId('failed-24h-detail').addEventListener('toggle',function once(){
      if(this.open){loadFailedJobsDetail();this.removeEventListener('toggle',once)}
    });
  } catch(e) { state.className='status error'; state.textContent=e.message; }
}
async function loadFailedJobsDetail(){
  const box=byId('failed-24h-table');
  try{
    const d=await getData('/api/failed-jobs');
    const jobs=d.jobs||[];
    const jobNames={bars:'Historical bars',extended_backfill:'Extended-hours SIP backfill',sip_recovery:'SIP recovery',schedule_sip_recovery:'SIP recovery scheduling',daily:'Daily bars',content:'News and fundamentals',actions:'Corporate actions',hydrate:'Instrument setup',reconcile:'IEX reconciliation',refresh_daily:'Daily scheduling',refresh_news:'News scheduling',refresh_reference:'Reference scheduling',quality_scan:'Data quality scan'};
    const errors={QUOTA_EXHAUSTED:'Request limit reached',INCOMPLETE_CHUNK:'Incomplete coverage',PROVIDER_UNAVAILABLE:'Provider unavailable',MALFORMED_RESPONSE:'Unexpected provider response',UNAUTHORIZED:'Authorization failed'};
    const nameOf=kind=>jobNames[kind]||kind.replaceAll('_',' ');
    const reason=code=>errors[code]||code||'Not recorded';
    box.innerHTML=jobs.length?`<table class="provider-table"><thead><tr><th>Job</th><th>Instrument / data</th><th>Reason</th><th>Attempts</th><th>Updated</th></tr></thead><tbody>${jobs.map((j,i)=>`<tr class="failed-row" data-detail="failed-24h-${i}"><td>${esc(nameOf(j.kind))} · #${esc(j.id)}</td><td>${esc(val(j.instrument))} · ${esc(val(j.dataset))}</td><td>${esc(reason(j.error))}</td><td>${esc(j.attempts)}</td><td><small>${dateRel(j.updated_at)}</small></td></tr><tr class="failed-detail" id="failed-24h-${i}" hidden><td colspan="5">Raw error: ${esc(j.error||'Not recorded')}<br>Created: ${esc(pretty(j.created_at))}<br>Last update: ${esc(pretty(j.updated_at))}</td></tr>`).join('')}</tbody></table>`:'<p class="muted">No failed jobs in the last 24 hours.</p>';
  }catch(e){box.innerHTML=`<p class="error">Unable to load failed jobs: ${esc(e.message)}</p>`}
}
async function loadQuarantineDetail(){
  const box=byId('quarantine-table');
  try{
    const d=await getData('/api/quarantine');
    const rows=d.quarantine||[];
    box.innerHTML=rows.length?`<table class="provider-table"><thead><tr><th>Ticker</th><th>Dataset</th><th>Provider</th><th>Reason</th><th>Recorded</th></tr></thead><tbody>${rows.map((q,i)=>`<tr class="failed-row" data-detail="quarantine-${i}"><td>${esc(q.ticker)}</td><td>${esc(q.dataset)}</td><td>${esc(q.provider_id)}</td><td>${esc(q.reason)}</td><td><small>${dateRel(q.created_at)}</small></td></tr><tr class="failed-detail" id="quarantine-${i}" hidden><td colspan="5">${esc(JSON.stringify(q.payload))}</td></tr>`).join('')}</tbody></table>`:'<p class="muted">No unresolved quarantine records.</p>';
  }catch(e){box.innerHTML=`<p class="error">Unable to load quarantine records: ${esc(e.message)}</p>`}
}

let latestSort={key:'ticker',direction:1}, latestBusy=false, latestTimer;
function latestValue(row,key){
 const bar=row.bar||{},quote=row.quote||{},ref=row.previous_close?.close;
 const change=bar.close!=null && ref!=null && Number(ref)!==0?Number(bar.close)-Number(ref):null;
 const latencyMs=row.feed!=='SIP' && quote.ts && row.quote_received?Date.parse(row.quote_received)-Date.parse(quote.ts):null;
 return ({ticker:row.ticker,id:row.id,feed:row.feed,price:bar.close,bar_time:bar.ts,change,
   percent:change==null?null:change/Number(ref)*100,bid:quote.bid,ask:quote.ask,
   volume:bar.volume,trades:bar.trade_count,quote_latency:Number.isFinite(latencyMs)&&latencyMs>=0?latencyMs:null})[key];
}
function relativeAgo(v){
 const ms=Date.now()-Date.parse(v);
 if(!Number.isFinite(ms)||ms<0)return '';
 const s=ms/1000;
 return s<60?' (just now)':s<3600?` (${Math.round(s/60)} min ago)`:s<86400?` (${Math.round(s/3600)} hr ago)`:` (${Math.round(s/86400)} d ago)`;
}
const dateRel=v=>v?pretty(v)+relativeAgo(v):'Unknown';
const number=(x,d=2)=>x==null?'Unknown':Number(x).toLocaleString(undefined,{minimumFractionDigits:d,maximumFractionDigits:d});
const quoteCell=(isSip,price,size,closed)=>isSip||closed?'--':price==null?'Unknown':`${number(price)}${size==null?'':` × ${Number(size).toLocaleString()}`}`;
function priceCell(b,closed){
 return b.close==null?(closed?'--':'Unknown'):number(b.close);
}
function barTimeCell(b,closedLabel){
 return b.ts?`${pretty(b.ts)}<small>${relativeAgo(b.ts)}</small>`:(closedLabel||'Unknown');
}
function quoteLatencyCell(row,closed){
 if(row.feed==='SIP'||closed)return '--';
 const ms=latestValue(row,'quote_latency');
 if(ms==null)return 'Unknown';
 const latency=ms<1000?`${Math.round(ms)} ms`:`${(ms/1000).toFixed(1)} s`;
 return `${latency}<small>${relativeAgo(row.quote_received)}</small>`;
}
function renderBars(){
 const q=byId('bars-search').value.trim().toLowerCase(),{key,direction}=latestSort;
 const filtered=barData.filter(x=>JSON.stringify(x).toLowerCase().includes(q));
 filtered.sort((a,b)=>{const x=latestValue(a,key),y=latestValue(b,key);if(x==null)return y==null?0:1;if(y==null)return -1;return (typeof x==='number'&&typeof y==='number'?x-y:String(x).localeCompare(String(y),undefined,{numeric:true}))*direction});
 const sub=loaded.subscription,subNote=!sub||sub.status==='SUBSCRIBED'?'':sub.status==='LIVE_LIMIT_REACHED'?` · Live IEX lease: stream slot limit reached (${sub.slots_used}/${sub.limit})`:` · Live IEX lease: ${readable(sub.status)}`;
 byId('bars-status').textContent=`${filtered.length} of ${barData.length} instrument / feed rows · Refreshed ${dateRel(loaded.latestAt)}${subNote}`;
 byId('bars-rows').innerHTML=filtered.map(row=>{
  const b=row.bar||{}, quote=row.quote||{},isSip=row.feed==='SIP',change=latestValue(row,'change'),pct=latestValue(row,'percent');
  const color=change>0?'price-up':change<0?'price-down':'';
  const closedLabel=isSip?loaded.feedStatus?.sip_label:loaded.feedStatus?.iex_label;
  const closed=Boolean(closedLabel);
  const signed=x=>x==null?(closed?'--':'Unknown'):`${x>0?'+':''}${number(x)}`;
  return `<tr><td><strong>${esc(val(row.ticker))}</strong></td><td>${esc(val(row.feed))}</td><td class="${color}">${priceCell(b,closed)}</td><td>${barTimeCell(b,closedLabel)}</td><td class="${color}">${esc(signed(change))}</td><td class="${color}">${pct==null?(closed?'--':'Unknown'):esc(signed(pct))+'%'}</td><td>${quoteCell(isSip,quote.bid,quote.bid_size,closed)}</td><td>${quoteCell(isSip,quote.ask,quote.ask_size,closed)}</td><td>${b.volume==null?(closed?'--':'Unknown'):esc(Number(b.volume).toLocaleString())}</td><td>${b.trade_count==null?(closed?'--':'Unknown'):esc(Number(b.trade_count).toLocaleString())}</td><td>${quoteLatencyCell(row,closed)}</td></tr>`;
 }).join('');
 document.querySelectorAll('.sort-latest').forEach(b=>b.textContent=b.textContent.replace(/ [↑↓]$/,'')+(b.dataset.sort===key?(direction===1?' ↑':' ↓'):''));
}
async function loadBars(){
 if(latestBusy)return;latestBusy=true;const s=byId('bars-status');if(!loaded.bars){s.className='status';s.textContent='Reading saved market data…'}
 try{const d=await getData('/api/latest-market');barData=d.rows;loaded.bars=true;loaded.latestAt=d.as_of;loaded.subscription=d.subscription;loaded.feedStatus=d.feed_status;s.className='status';renderBars()}
 catch(e){s.className='status error';s.textContent=`Unable to refresh: ${e.message}. Previously shown values may be stale.`}finally{latestBusy=false}
}
document.querySelectorAll('.sort-latest').forEach(button=>button.addEventListener('click',()=>{const key=button.dataset.sort;latestSort={key,direction:latestSort.key===key?-latestSort.direction:1};renderBars()}));
byId('health-refresh').addEventListener('click',loadHealth);
byId('status-row').addEventListener('click',e=>{
  const btn=e.target.closest('.chip-open'); if(!btn) return;
  const panel=byId(btn.dataset.detail), open=!panel.hidden;
  panel.hidden=open; btn.setAttribute('aria-expanded',String(!open));
});
byId('jobs').addEventListener('click',e=>{
  const row=e.target.closest('.failed-row'); if(!row) return;
  const panel=byId(row.dataset.detail); panel.hidden=!panel.hidden;
});
byId('quarantine-table').addEventListener('click',e=>{
  const row=e.target.closest('.failed-row'); if(!row) return;
  const panel=byId(row.dataset.detail); panel.hidden=!panel.hidden;
});
byId('quarantine-detail').addEventListener('toggle',function once(){
  if(this.open){loadQuarantineDetail();this.removeEventListener('toggle',once)}
});
byId('health').addEventListener('click',e=>{
  const btn=e.target.closest('.alert-link,.stat-link'); if(!btn) return;
  const target=byId(btn.dataset.jump+'-detail'); if(!target) return;
  if(!target.open)target.open=true;
  target.scrollIntoView({behavior:'smooth',block:'start'});
});
byId('bars-search').addEventListener('input',renderBars);
loadBars();
latestTimer=setInterval(()=>{if(!document.hidden)loadBars()},3000);
