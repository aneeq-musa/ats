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

async function loadHealth() {
  const state = byId('health-status'); state.className = 'status'; state.textContent = 'Reading ATS status…';
  for (const id of ['overview','storage','providers','services','jobs']) byId(id).innerHTML='';
  try {
    const d = await getData('/api/health'); loaded.health = true;
    state.textContent = `Refreshed ${pretty(d.as_of)}`;
    const gateway = d.gateway;
    const sip=d.sip_gateway, sipRecent=sip && (Date.parse(d.as_of)-Date.parse(sip.updated_at))<90000;
    const sipColor=sipRecent?(sip.connected&&!sip.error_code?'good':'bad'):'';
    const sipText=!sip?'Delayed SIP status unavailable':!sipRecent?'Delayed SIP status stale':sip.connected?'Delayed SIP connected':'Delayed SIP disconnected';
    const age = gateway ? (Date.parse(d.as_of) - Date.parse(gateway.updated_at)) / 1000 : Infinity;
    const recent = age >= -5 && age <= 30;
    const quietPeriod=d.market_session?.regular_open===false && !d.subscriptions;
    const gcolor = quietPeriod ? '' : !gateway || !recent ? '' : gateway.connected && !gateway.error_code ? 'good' : 'bad';
    const connection = !gateway ? 'No gateway report' : !recent ? 'Gateway report is stale' : gateway.error_code ? 'Gateway reports an error' : gateway.connected ? 'Connected' : 'Disconnected';
    const gtext = quietPeriod ? `${d.market_session.label}; no active subscriptions · ${connection}` : connection;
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
    if (d.quarantine) overallIssues.push(`${d.quarantine} unresolved quarantine record(s)`);
    if (queue.failed_24h) overallIssues.push(`${queue.failed_24h} failed jobs updated in the last 24 hours`);
    byId('overview').innerHTML=`<div class="card"><h3>Attention now</h3>${overallIssues.length?dot('warn',`${overallIssues.length} ${overallIssues.length === 1 ? "signal" : "signals"} to review`)+`<ul>${overallIssues.map(x=>`<li>${esc(x)}</li>`).join('')}</ul>`:dot('','No listed signals detected')}<small>This snapshot cannot establish overall platform health.</small></div>
      <div class="card"><h3>Job backlog</h3><strong>${esc(queue.queued)} queued · ${esc(queue.running)} running</strong><br><small>${esc(queue.ready)} eligible to run now; oldest eligible since ${esc(pretty(queue.oldest_ready))}<br>Oldest running lock: ${esc(pretty(queue.oldest_running))}<br>${esc(queue.running_over_5m)} locked over 5 minutes; review, not proof a job is stuck.</small></div>
      <div class="card"><h3>Failures &amp; quarantine</h3><strong>${esc(queue.failed_24h)} failed jobs updated in 24h</strong><br><small>${esc(queue.failed_total)} jobs currently marked FAILED in all retained history<br>${esc(d.quarantine)} unresolved quarantine records<br>Retried failures that are no longer FAILED are not included.</small></div>`;
    const disk=d.local_disk;
    byId('storage').innerHTML=`<div class="card"><h3>Postgres database</h3><strong>${esc(size(d.database_bytes))}</strong><br><small>Current database size; growth history is not recorded here. Docker volume capacity is unknown.</small></div><div class="card"><h3>Parquet host filesystem</h3><strong>${disk?`${esc(size(disk.free))} free of ${esc(size(disk.total))}`:'Unknown'}</strong><br><small>Filesystem containing the repository's data/parquet folder, not Parquet-only size or Docker volume capacity. Growth history is unknown.</small></div><div class="card"><h3>Backups &amp; restore</h3>${dot('','Verification status unknown')}<br><small>No reliable latest successful backup or restore-test status is recorded for this dashboard. A local WAL archive is not an off-host backup.</small></div>`;
    const schedules = d.scheduled || [];
    const labels={daily:'Daily',close:'After close',news:'News',reference:'Reference',sip_recovery:'SIP recovery'};
    const scheduleCell=names=>{
      const jobs=names.map(name=>schedules.find(j=>j.name===name)).filter(Boolean);
      return jobs.length?jobs.map(j=>`<div>${dot(j.state==='DONE'?'good':j.state==='FAILED'?'bad':'warn',`${labels[j.name]||j.name}: ${readable(j.state)}`)}<small>Updated ${esc(pretty(j.updated_at))}${j.error?` · ${esc(j.error)}`:''}</small></div>`).join(''):'<span class="muted">None recorded</span>';
    };
    const usageCell=id=>{
      const u=d.usage.find(x=>x.provider_id===id), limits=d.limits?.[id]||{}, calls=u?.calls;
      if(limits.daily_calls==null) return '<span class="muted">No daily limit configured</span>';
      const n=calls==null?'Unknown':Number(calls).toLocaleString();
      const blocked=calls!=null && calls>=limits.background_cap;
      const total=calls!=null && calls>=limits.daily_calls;
      return `${dot(total?'bad':blocked?'warn':'',total?'Daily limit reached':blocked?'Scheduled requests blocked before sending':calls==null?'Usage unknown':'Within recorded limits')}<small>Daily calls: <strong>${n} / ${Number(limits.daily_calls).toLocaleString()}</strong><br>Scheduled-work threshold: <strong>${n} / ${Number(limits.background_cap).toLocaleString()}</strong><br>${limits.requests_per_min==null?'Rate limit: unknown':`Rate limit: ${esc(limits.requests_per_min)} requests/min; current rate not recorded`}</small>`;
    };
    const latestFor=(id,feed)=>d.coverage_activity.filter(a=>a.provider_id===id&&(!feed||a.feed===feed)).map(a=>a.last_reported).sort().at(-1);
    const alpaca=d.providers.find(p=>p.provider_id==='alpaca');
    const alpacaBreaker=alpaca?.open_until && Date.parse(alpaca.open_until)>Date.parse(d.as_of);
    const test=d.temporary_feed_test, pollTime=test?.polls?.map(p=>p.at).sort().at(-1);
    const testAge=pollTime?(Date.parse(d.as_of)-Date.parse(pollTime))/1000:Infinity;
    const pollErrors=test?.polls?.filter(p=>p.event==='sip_poll_error'||p.status!=='COMPLETE'||p.warnings?.length)||[];
    const stalePolls=test?.polls?.some(p=>(Date.parse(d.as_of)-Date.parse(p.at))/1000>600)||false;
    const pollColor=!test||test.finished||testAge>600||stalePolls?'':pollErrors.length?'warn':test.polls.length===4?'good':'';
    const testText=!test?'No temporary test':test.finished?'Temporary test ended':testAge>600||stalePolls?'Temporary test stale':pollErrors.length?'Temporary test needs attention':test.polls.length===4?'Temporary test polls complete':'Temporary test pending';
    const group=title=>`<tr class="section-row"><th colspan="5" scope="rowgroup">${esc(title)}</th></tr>`;
    let html=`<div class="scroll"><table class="provider-table"><thead><tr><th>Provider / feed</th><th>Connection</th><th>Latest activity</th><th>Related jobs</th><th>Quota and utilization</th></tr></thead><tbody>`;
    html+=group('Market data');
    html+=`<tr><td><strong>Alpaca · IEX</strong><small>Live stream</small></td><td>${dot(gcolor,gtext)}<small>Error: ${esc(gateway?.error_code||'None reported')}</small></td><td><small>Last gateway message<br><strong>${esc(pretty(gateway?.last_event_at))}</strong><br>Last gateway status update<br><strong>${esc(pretty(gateway?.updated_at))}</strong></small></td><td>${scheduleCell(['daily','close'])}</td><td><strong>${esc(d.subscriptions)}</strong><small>Active subscription records<br>Configured stream limit: ${esc(d.limits?.alpaca?.ws_slots??'Unknown')} distinct instrument/channel slots<br>Distinct slots used: not reported</small></td></tr>`;
    html+=`<tr><td><strong>Alpaca · SIP</strong><small>Delayed historical requests</small></td><td>${dot(alpacaBreaker?'bad':sipColor,alpacaBreaker?'Circuit breaker open':sipText)}<small>Configured delay: 15 minutes · ${esc(sip?.subscriptions??'Unknown')} subscribed symbols · Last stream event: ${esc(pretty(sip?.last_event_at))}</small></td><td><small>Latest bar fetch<br><strong>${esc(pretty(latestFor('alpaca','SIP')))}</strong><br>Last temporary test poll<br><strong>${esc(pretty(pollTime))}</strong></small></td><td>${dot(pollColor,testText)}<small>Recovery schedule status appears below; SIP stream remains delayed by Alpaca</small>${scheduleCell(['sip_recovery','daily','close'])}</td><td>${usageCell('alpaca')}<small>Shared across Alpaca services</small></td></tr>`;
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
      return `<tr><td><strong>${esc(({sec_edgar:'SEC EDGAR',openfigi:'OpenFIGI',fmp:'FMP',finnhub:'Finnhub',marketaux:'Marketaux',tiingo:'Tiingo'})[id]||id)}</strong></td><td>${dot(breaker?'bad':p?.failures?'warn':recentData?'good':'',breaker?'Circuit breaker open':p?.failures?'Failures recorded':recentData?'Data received in last 24 hours':'Current status unknown')}<small>Recorded failures: ${esc(p?.failures??'Unknown')}</small></td><td><small>Last ledger fetch<br><strong>${esc(pretty(latestFor(id)))}</strong><br>Last stored data<br><strong>${esc(pretty(observed))}</strong></small></td><td>${scheduleCell(related[id]||[])}</td><td>${usageCell(id)}${id==='tiingo'?'<small>Configured monthly limits: 500 unique symbols and 1 GB; utilization not tracked here.</small>':''}</td></tr>`;
    }
    html+='</tbody></table></div><p class="muted">ATS shared system allowance across providers: '+esc(d.system_consumer_calls??'Unknown')+' / '+esc(d.system_consumer_limit??'Unknown')+' requests for the database accounting day. Job results refer to shared scheduling jobs, which enqueue work and do not prove that every provider request succeeded. Usage is recorded for '+esc(d.usage_day)+' (database timezone). Scheduled-work threshold is 40% of the configured daily budget, applied to total provider calls. Limits and counts are ATS records, not provider-reported remaining quota.</p>';
    byId('providers').innerHTML=html;
    byId('services').innerHTML = d.services === null ? '<p class="error">Docker service status unavailable.</p>' : (['postgres','app','worker','gateway','delayed-sip','frontend'].map(name=>{const s=d.services.find(x=>x.Service===name);let label=!s?'Not reported':s.Health?`${s.State} / ${s.Health}`:s.State;return `<div class="card"><h3>${esc(name)}</h3>${dot(s?.Health==='healthy'?'good':s && s.State!=='running' && !(name==='gateway' && quietPeriod)?'bad':'',label)}<br><small>${name==='gateway' && quietPeriod?'Outside regular hours; no active subscriptions.':s?.Health ? 'Docker health check' : 'Container state only; application health is not verified.'}</small></div>`}).join(''));
    const groups=d.failure_groups||[];
    const jobNames={bars:'Historical bars',extended_backfill:'Extended-hours SIP backfill',sip_recovery:'SIP recovery',schedule_sip_recovery:'SIP recovery scheduling',daily:'Daily bars',content:'News and fundamentals',actions:'Corporate actions',hydrate:'Instrument setup',reconcile:'IEX reconciliation',refresh_daily:'Daily scheduling',refresh_news:'News scheduling',refresh_reference:'Reference scheduling'};
    const nameOf=kind=>jobNames[kind]||kind.replaceAll('_',' ');
    const errors={QUOTA_EXHAUSTED:'Request limit reached',INCOMPLETE_CHUNK:'Incomplete coverage',PROVIDER_UNAVAILABLE:'Provider unavailable',MALFORMED_RESPONSE:'Unexpected provider response',UNAUTHORIZED:'Authorization failed'};
    const reason=code=>errors[code]||code||'Not recorded';
    const scheduleRows=schedules.map(j=>`<tr><td>${esc(labels[j.name]||readable(j.name))}</td><td>${esc(readable(j.state))}</td><td>${esc(pretty(j.scheduled_for))}</td><td>${esc(pretty(j.updated_at))}</td><td>${esc(reason(j.error))}</td></tr>`).join('');
    const ext=d.extended_backfill;
    const recovery=d.sip_recovery;
    byId('jobs').innerHTML=`<p>Jobs are work requests; workers take eligible jobs from the queue. Completed scheduling jobs may create additional jobs. A running container does not prove its worker is processing normally.</p><div class="cards"><div class="card"><h3>Waiting</h3><strong>${esc(queue.queued)} queued</strong><br>${esc(queue.ready)} ready now<br>Oldest ready: ${esc(pretty(queue.oldest_ready))}</div><div class="card"><h3>Running</h3><strong>${esc(queue.running)} running</strong><br>${esc(queue.running_over_5m)} locked over five minutes<br>Oldest lock: ${esc(pretty(queue.oldest_running))}</div><div class="card"><h3>Failures to review</h3><strong>${esc(queue.failed_24h)} failed jobs updated in 24 hours</strong><br>${esc(queue.failed_total)} currently failed in retained history</div></div><h3>Failure reasons in the last 24 hours</h3>${groups.length?`<div class="scroll"><table class="provider-table"><thead><tr><th>Work</th><th>Reported reason</th><th>Jobs</th><th>Last update</th></tr></thead><tbody>${groups.map(g=>`<tr><td>${esc(nameOf(g.kind))}</td><td>${esc(reason(g.error))}<small>${esc(g.error||'')}</small></td><td>${esc(g.total)}</td><td>${esc(pretty(g.last_update))}</td></tr>`).join('')}</tbody></table></div>`:'<p>No currently failed jobs were updated in the last 24 hours.</p>'}<details><summary>Recent failed jobs (${d.recent_failed.length})</summary><div class="scroll"><table class="provider-table"><thead><tr><th>Job</th><th>Instrument / data</th><th>Reason</th><th>Attempts</th><th>Last update</th></tr></thead><tbody>${d.recent_failed.map(j=>`<tr><td>${esc(nameOf(j.kind))} · #${esc(j.id)}</td><td>${esc(val(j.instrument))} · ${esc(val(j.dataset))}</td><td>${esc(reason(j.error))}</td><td>${esc(j.attempts)}</td><td>${esc(pretty(j.updated_at))}</td></tr>`).join('')}</tbody></table></div></details><p class="muted">Counts are job records, not unique incidents. A failed content job may use several providers, so its error does not identify the responsible provider. Completion does not prove data is complete; worker heartbeats and automatic alerts are not currently recorded here.</p>`;

    byId('jobs').insertAdjacentHTML('afterbegin',`<h3>Scheduled job status</h3>${scheduleRows?`<div class="scroll"><table class="provider-table"><thead><tr><th>Schedule</th><th>Last parent status</th><th>Scheduled for</th><th>Updated</th><th>Reason</th></tr></thead><tbody>${scheduleRows}</tbody></table></div><small>Parent status does not establish that downstream jobs completed.</small>`:'<p>No scheduled runs recorded.</p>'}`);
    if(ext)byId('jobs').insertAdjacentHTML('afterbegin',`<h3>Extended-hours SIP backfill</h3><p>${esc(ext.queued)} queued · ${esc(ext.running)} running · ${esc(ext.done)} completed · ${esc(ext.failed)} failed<br>${Number(ext.reported_bars).toLocaleString()} reported bars saved · ${esc(ext.unverified_empty_windows)} empty windows need review<br><small>Last update: ${esc(pretty(ext.last_update))}. Finished jobs do not prove complete trade coverage.</small></p>`);
    if(recovery)byId('jobs').insertAdjacentHTML('afterbegin',`<h3>SIP recovery</h3><p>${esc(recovery.queued)} queued · ${esc(recovery.running)} running · ${esc(recovery.done)} completed · ${esc(recovery.failed)} failed<br>${esc(recovery.quota_wait)} waiting for ATS's request allowance<br><small>Last update: ${esc(pretty(recovery.last_update))}. Counts are job records; completion does not establish independent accuracy.</small></p>`);
  } catch(e) { state.className='status error'; state.textContent=e.message; }
}

let latestSort={key:'ticker',direction:1}, latestBusy=false, latestTimer;
function latestValue(row,key){
 const bar=row.bar||{},quote=row.quote||{},ref=row.previous_close?.close;
 const elapsed=(end,start,offset=0)=>{if(!end||!start)return null;const n=(Date.parse(end)-Date.parse(start))/1000-offset;return Number.isFinite(n)&&n>=0?n:null};
 const change=bar.close!=null && ref!=null && Number(ref)!==0?Number(bar.close)-Number(ref):null;
 return ({ticker:row.ticker,id:row.id,feed:row.feed,price:bar.close,change,
   percent:change==null?null:change/Number(ref)*100,bid:quote.bid,ask:quote.ask,
   volume:bar.volume,trades:bar.trade_count,market_time:bar.ts,received:bar.ingested_at,
   bar_delay:elapsed(bar.ingested_at,bar.ts,60),age:elapsed(loaded.latestAt,bar.ts),
   quote_time:quote.ts,quote_received:row.quote_received,quote_delay:elapsed(row.quote_received,quote.ts)})[key];
}
function renderBars(){
 const q=byId('bars-search').value.trim().toLowerCase(),{key,direction}=latestSort;
 const filtered=barData.filter(x=>JSON.stringify(x).toLowerCase().includes(q));
 filtered.sort((a,b)=>{const x=latestValue(a,key),y=latestValue(b,key);if(x==null)return y==null?0:1;if(y==null)return -1;return (typeof x==='number'&&typeof y==='number'?x-y:String(x).localeCompare(String(y),undefined,{numeric:true}))*direction});
 const elapsedText=n=>n==null?'Unknown':n<60?`${Math.round(n)} sec`:n<3600?`${Math.floor(n/60)} min`:n<86400?`${(n/3600).toFixed(1)} hr`:`${(n/86400).toFixed(1)} days`;
 const number=(x,d=2)=>x==null?'Unknown':Number(x).toLocaleString(undefined,{minimumFractionDigits:d,maximumFractionDigits:d});
 byId('bars-status').textContent=`${filtered.length} of ${barData.length} instrument / feed rows · Refreshed ${pretty(loaded.latestAt)}`;
 byId('bars-rows').innerHTML=filtered.map(row=>{
  const b=row.bar||{}, quote=row.quote||{},change=latestValue(row,'change'),pct=latestValue(row,'percent');
  const color=change>0?'price-up':change<0?'price-down':'';
  const signed=x=>x==null?'Unknown':`${x>0?'+':''}${number(x)}`;
  return `<tr><td><strong>${esc(val(row.ticker))}</strong></td><td>${esc(val(row.feed))}</td><td class="${color}">${esc(number(b.close))}</td><td class="${color}">${esc(signed(change))}</td><td class="${color}">${pct==null?'Unknown':esc(signed(pct))+'%'}</td><td>${esc(number(quote.bid))}</td><td>${esc(number(quote.ask))}</td><td>${b.volume==null?'Unknown':esc(Number(b.volume).toLocaleString())}</td><td>${b.trade_count==null?'Unknown':esc(Number(b.trade_count).toLocaleString())}</td><td>${esc(pretty(b.ts))}</td><td>${esc(pretty(b.ingested_at))}</td><td>${esc(elapsedText(latestValue(row,'bar_delay')))}</td><td>${esc(elapsedText(latestValue(row,'age')))}</td><td>${esc(pretty(quote.ts))}</td><td>${esc(pretty(row.quote_received))}</td><td>${esc(elapsedText(latestValue(row,'quote_delay')))}</td></tr>`;
 }).join('');
 document.querySelectorAll('.sort-latest').forEach(b=>b.textContent=b.textContent.replace(/ [↑↓]$/,'')+(b.dataset.sort===key?(direction===1?' ↑':' ↓'):''));
}
async function loadBars(){
 if(latestBusy)return;latestBusy=true;const s=byId('bars-status');if(!loaded.bars){s.className='status';s.textContent='Reading saved market data…'}
 try{const d=await getData('/api/latest-market');barData=d.rows;loaded.bars=true;loaded.latestAt=d.as_of;s.className='status';renderBars()}
 catch(e){s.className='status error';s.textContent=`Unable to refresh: ${e.message}. Previously shown values may be stale.`}finally{latestBusy=false}
}
document.querySelectorAll('.sort-latest').forEach(button=>button.addEventListener('click',()=>{const key=button.dataset.sort;latestSort={key,direction:latestSort.key===key?-latestSort.direction:1};renderBars()}));
byId('health-refresh').addEventListener('click',loadHealth);
byId('bars-refresh').addEventListener('click',loadBars);
byId('bars-search').addEventListener('input',renderBars);
latestTimer=setInterval(()=>{if(!byId('bars').hidden && !document.hidden)loadBars()},15000);
