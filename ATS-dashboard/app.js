const byId = id => document.getElementById(id);
const dot = (color, text) => `<span class="dot ${color}"></span><strong>${esc(text)}</strong>`;
const pretty = date;
const list = a => a?.length ? a.map(esc).join(', ') : 'Unknown';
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
  for (const id of ['overview','freshness','usage','storage','providers','services','jobs']) byId(id).innerHTML='';
  try {
    const d = await getData('/api/health'); loaded.health = true;
    state.textContent = `Refreshed ${pretty(d.as_of)}`;
    const gateway = d.gateway;
    const age = gateway ? (Date.parse(d.as_of) - Date.parse(gateway.updated_at)) / 1000 : Infinity;
    const recent = age >= -5 && age <= 30;
    const gcolor = !gateway || !recent ? '' : gateway.connected ? 'good' : 'bad';
    const gtext = !gateway ? 'Unknown: no gateway report' : !recent ? 'Unknown: gateway report is stale' : gateway.connected ? 'Connected (gateway report)' : 'Disconnected (gateway report)';
    const queue=d.queue, openBreakers=d.providers.filter(p=>p.open_until && Date.parse(p.open_until)>Date.parse(d.as_of));
    const stopped=d.services?.filter(s=>s.State!=='running' || s.Health==='unhealthy') || [];
    const overallIssues=[];
    if (!gateway || !recent) overallIssues.push('IEX gateway report unavailable or stale');
    else if (!gateway.connected) overallIssues.push('IEX gateway reports disconnected');
    if (openBreakers.length) overallIssues.push(`${openBreakers.length} provider circuit breaker(s) open`);
    if (d.services===null) overallIssues.push('Docker service state unavailable');
    else if (stopped.length) overallIssues.push(`${stopped.length} container(s) stopped or unhealthy`);
    if (queue.running_over_5m) overallIssues.push(`${queue.running_over_5m} running job(s) locked over 5 minutes`);
    if (d.quarantine) overallIssues.push(`${d.quarantine} unresolved quarantine record(s)`);
    if (queue.failed_24h) overallIssues.push(`${queue.failed_24h} failed jobs updated in the last 24 hours`);
    byId('overview').innerHTML=`<div class="card"><h3>Attention now</h3>${overallIssues.length?dot('warn',`${overallIssues.length} ${overallIssues.length === 1 ? "signal" : "signals"} to review`)+`<ul>${overallIssues.map(x=>`<li>${esc(x)}</li>`).join('')}</ul>`:dot('','No listed signals detected')}<small>This snapshot cannot establish overall platform health.</small></div>
      <div class="card"><h3>Job backlog</h3><strong>${esc(queue.queued)} queued · ${esc(queue.running)} running</strong><br><small>${esc(queue.ready)} eligible to run now; oldest eligible since ${esc(pretty(queue.oldest_ready))}<br>Oldest running lock: ${esc(pretty(queue.oldest_running))}<br>${esc(queue.running_over_5m)} locked over 5 minutes; review, not proof a job is stuck.</small></div>
      <div class="card"><h3>Failures &amp; quarantine</h3><strong>${esc(queue.failed_24h)} failed jobs updated in 24h</strong><br><small>${esc(queue.failed_total)} jobs currently marked FAILED in all retained history<br>${esc(d.quarantine)} unresolved quarantine records<br>Retried failures that are no longer FAILED are not included.</small></div>`;
    byId('freshness').innerHTML=d.freshness.length?`<div class="scroll"><table><thead><tr><th>Ticker / instrument</th><th>Feed / timeframe</th><th>Last bar in manifest</th><th>Last file registered</th></tr></thead><tbody>${d.freshness.map(f=>`<tr><td><strong>${esc(val(f.ticker))}</strong><br><small><code>${esc(f.instrument_id)}</code></small></td><td>${esc(val(f.feed))} · ${esc(val(f.timeframe))}</td><td>${esc(pretty(f.last_bar))}</td><td>${esc(pretty(f.last_registered))}</td></tr>`).join('')}</tbody></table></div>`:'<p>No active file-manifest entries reported. Other data freshness is unknown.</p>';
    const usageIds=[...new Set([...(d.configured_providers||[]),...d.usage.map(u=>u.provider_id)])].sort();
    byId('usage').innerHTML=`<p class="muted">ATS recorded calls for database accounting date ${esc(d.usage_day)} (database timezone). Limits are configured daily budgets, not a provider-reported remaining quota; some job priorities have lower caps. No row means usage is unknown.</p><div class="scroll"><table><thead><tr><th>Provider</th><th>Recorded calls / configured budget</th><th>Recorded bytes</th></tr></thead><tbody>${usageIds.map(id=>{const u=d.usage.find(x=>x.provider_id===id), limit=d.budgets[id];return `<tr><td>${esc(id)}</td><td>${u?Number(u.calls).toLocaleString():'Unknown'} / ${limit==null?'Unknown':Number(limit).toLocaleString()}</td><td>${u?esc(size(u.bytes)):'Unknown'}</td></tr>`}).join('')}</tbody></table></div>`;
    const disk=d.local_disk;
    byId('storage').innerHTML=`<div class="card"><h3>Postgres database</h3><strong>${esc(size(d.database_bytes))}</strong><br><small>Current database size; growth history is not recorded here. Docker volume capacity is unknown.</small></div><div class="card"><h3>Parquet host filesystem</h3><strong>${disk?`${esc(size(disk.free))} free of ${esc(size(disk.total))}`:'Unknown'}</strong><br><small>Filesystem containing the repository's data/parquet folder, not Parquet-only size or Docker volume capacity. Growth history is unknown.</small></div><div class="card"><h3>Backups &amp; restore</h3>${dot('','Verification status unknown')}<br><small>No reliable latest successful backup or restore-test status is recorded for this dashboard. A local WAL archive is not an off-host backup.</small></div>`;
    let html = `<div class="card"><h3>Alpaca · IEX stream</h3>${dot(gcolor,gtext)}<br><small>Gateway update: ${esc(pretty(gateway?.updated_at))}<br>Last gateway message: ${esc(pretty(gateway?.last_event_at))}<br>Messages: ${esc(gateway?.messages ?? 'Unknown')} · Reconnects: ${esc(gateway?.reconnects ?? 'Unknown')} · Dropped: ${esc(gateway?.dropped ?? 'Unknown')}<br>Active subscription records: ${esc(d.subscriptions)}<br>Error: ${esc(val(gateway?.error_code))}</small></div>`;
    const sip = d.coverage_activity.filter(a => a.provider_id === 'alpaca' && a.feed === 'SIP').map(a=>a.last_reported).sort().at(-1);
    html += `<div class="card"><h3>Alpaca · SIP</h3>${dot('','Live connection unknown')}<br><small>Latest ledger fetch: ${esc(pretty(sip))}<br>Historical fetch time; not a live connection test.</small></div>`;
    const ids = [...new Set([...(d.configured_providers || []), ...d.providers.map(p=>p.provider_id), ...d.activity.map(a=>a.provider_id), ...d.coverage_activity.map(a=>a.provider_id)])].sort();
    for (const id of ids) {
      const p=d.providers.find(x=>x.provider_id===id), breaker=p?.open_until && Date.parse(p.open_until)>Date.parse(d.as_of);
      const activity=d.activity.filter(a=>a.provider_id===id).sort((a,b)=>Date.parse(b.last_stored)-Date.parse(a.last_stored));
      const news=activity.find(a=>a.dataset==='news');
      const latest=d.coverage_activity.filter(a=>a.provider_id===id).map(a=>a.last_reported).sort().at(-1);
      html += `<div class="card"><h3>${esc(id)}</h3>${dot(breaker?'bad':'',breaker?'Circuit breaker open':'Connection health unknown')}<br><small>Recorded failures: ${esc(p?.failures ?? 'Unknown')}<br>Last ledger fetch: ${esc(pretty(latest))}<br>Last stored data: ${esc(pretty(activity[0]?.last_stored))}${news?`<br>Last news stored: ${esc(pretty(news.last_stored))}`:''}<br>${id==='ats_derived'?'Local calculations, not an external connection.':'Failure counter and activity do not prove connectivity.'}</small></div>`;
    }
    byId('providers').innerHTML=html;
    byId('services').innerHTML = d.services === null ? '<p class="error">Docker service status unavailable.</p>' : (['postgres','app','worker','gateway','frontend'].map(name=>{const s=d.services.find(x=>x.Service===name);let label=!s?'Not reported':s.Health?`${s.State} / ${s.Health}`:s.State;return `<div class="card"><h3>${esc(name)}</h3>${dot(s?.Health==='healthy'?'good':s && s.State!=='running'?'bad':'',label)}<br><small>${s?.Health ? 'Docker health check' : 'Container state only; application health is not verified.'}</small></div>`}).join(''));
    let jobs=d.jobs.sort((a,b)=>a.kind.localeCompare(b.kind)||a.state.localeCompare(b.state));
    byId('jobs').innerHTML=`<p>Unresolved quarantine records: <b>${esc(d.quarantine)}</b>. Job totals include historical jobs, not just current activity.</p><div class="scroll"><table><thead><tr><th>Job type</th><th>State</th><th>Count</th><th>Last update</th></tr></thead><tbody>${jobs.map(j=>`<tr><td>${esc(j.kind)}</td><td>${esc(j.state)}</td><td>${esc(j.count)}</td><td>${esc(pretty(j.last_update))}</td></tr>`).join('')}</tbody></table></div><details><summary>Recent failed jobs (${d.recent_failed.length})</summary>${d.recent_failed.map(j=>`<div class="group">${esc(j.kind)} · ${esc(pretty(j.updated_at))} · ${esc(j.attempts)} attempts</div>`).join('') || '<p>No failed jobs reported.</p>'}</details>`;
  } catch(e) { state.className='status error'; state.textContent=e.message; }
}

function renderBars() {
  const q=byId('bars-search').value.trim().toLowerCase(), filtered=barData.filter(x=>JSON.stringify(x).toLowerCase().includes(q));
  byId('bars-status').textContent=`${filtered.length} of ${barData.length} coverage groups shown`;
  byId('bars-rows').innerHTML=filtered.map((b,index)=>{
    const first=index===0 || filtered[index-1].id!==b.id;
    const last=index===filtered.length-1 || filtered[index+1].id!==b.id;
    const issues=b.issues.map(w=>`<div class="group">${esc(pretty(w.start))} → ${esc(pretty(w.end))} (exclusive)<br>${esc(w.status)} · Reason: ${esc(val(w.reason))}<br><small>Ledger-reported rows: ${esc(w.rows)} · ${esc(w.quality)}</small></div>`).join('');
    return `<tr class="bar-group ${first?'bar-first':''} ${last?'bar-last':''}"><td><strong>${esc(val(b.ticker))}</strong><br>${esc(val(b.name))}<br><small>${esc(val(b.feed))} · ${esc(val(b.provider))}<br>ID: <code>${esc(b.id)}</code></small></td><td><strong>${esc(val(b.timeframe))}</strong> · ${esc(val(b.adjustment))}<br>${Number(b.ledger_rows).toLocaleString()} ledger-reported rows<br><small>${b.file_rows===null?'File manifest: not reported':`${Number(b.file_rows).toLocaleString()} file rows (${b.files} active files)`}</small></td><td>${esc(pretty(b.first_bar))}<br>to ${esc(pretty(b.last_bar))}</td><td>Status: ${list(b.statuses)}<br>Quality: ${list(b.qualities)}<br><small>${esc(b.intervals)} ledger intervals<br>Most recent recorded verification: ${esc(pretty(b.last_verified))}</small></td><td>${b.issue_total?`<details><summary>${esc(b.issue_total)} attention intervals</summary>${issues}<small>Showing up to 10 most recent.</small></details>`:'No non-COMPLETE ledger intervals reported'}<br><small>Missing bars: unknown</small></td></tr>`;
  }).join('');
}
async function loadBars(){const s=byId('bars-status');s.className='status';s.textContent='Reading bar inventory…';byId('bars-rows').innerHTML='';try{const d=await getData('/api/bars');barData=d.bars;loaded.bars=true;renderBars()}catch(e){s.className='status error';s.textContent=e.message}}
byId('health-refresh').addEventListener('click',loadHealth);
byId('bars-refresh').addEventListener('click',loadBars);
byId('bars-search').addEventListener('input',renderBars);
