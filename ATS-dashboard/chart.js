/* Chart tab: SIP-authoritative, IEX-overlaid candles over stored bars only.
   No provider requests beyond renewing a live IEX lease for the one charted
   instrument, the same mechanism the Real-time Quotes tab uses. */
const SIP_UP={body:'#27cc18',wick:'#fff'}, SIP_DOWN={body:'#ff0000',wick:'#fff'};
const IEX_UP={body:'#d9a73b',wick:'#d9a73b'}, IEX_DOWN={body:'#d9823b',wick:'#d9823b'};
const DAY_MS=86400000;
const LOAD_DAYS={'1m':3,'1d':600};
const VISIBLE_BARS=150;
let chartInstruments=[], chartSelected=null, chartTimeframe='1m';
let chartRangeStart=null, chartRangeEnd=null;
let lwChart=null, candleSeries=null, volumeSeries=null, quotePriceLine=null, chartBarCount=0;
let chartLoaded=false, chartRequestSeq=0, chartPollTimer=null, chartListLoaded=false;
let chartMergedByTime=new Map(), chartLatestTime=null;

function defaultChartRange(tf){
 const end=new Date();
 const start=new Date(end.getTime()-LOAD_DAYS[tf]*DAY_MS);
 return {start,end};
}
async function loadChartInstrumentList(){
 if(chartListLoaded)return;chartListLoaded=true;
 try{const d=await getData('/api/chart/instruments');chartInstruments=d.instruments||[]}
 catch(e){chartInstruments=[]}
 if(document.activeElement===byId('chart-search'))onChartSearchInput();
 if(!chartSelected){
  const def=chartInstruments.find(a=>(a.ticker||'').toUpperCase()==='AAPL');
  if(def)selectChartInstrument(def);
 }
}
function renderChartSearchResults(matches){
 const box=byId('chart-search-results');
 if(!matches.length){box.hidden=true;box.innerHTML='';return}
 box.innerHTML=matches.slice(0,15).map(a=>`<div data-id="${esc(a.id)}">${esc(a.ticker)}<small> ${esc(val(a.name))}</small></div>`).join('');
 box.hidden=false;
}
function onChartSearchInput(){
 const q=byId('chart-search').value.trim().toLowerCase();
 if(q.length<1){renderChartSearchResults([]);return}
 const matches=chartInstruments.filter(a=>(a.ticker||'').toLowerCase().includes(q)||(a.name||'').toLowerCase().includes(q))
   .sort((a,b)=>(!a.ticker.toLowerCase().startsWith(q))-(!b.ticker.toLowerCase().startsWith(q))||a.ticker.localeCompare(b.ticker));
 renderChartSearchResults(matches);
}
function estTimeFormatter(t){
 const opts={timeZone:'America/Toronto',year:'numeric',month:'short',day:'numeric'};
 if(chartTimeframe!=='1d'){opts.hour='numeric';opts.minute='2-digit';opts.hour12=true}
 return new Intl.DateTimeFormat('en-US',opts).format(t*1000);
}
function estTickFormatter(t){
 const opts=chartTimeframe==='1d'
   ?{timeZone:'America/Toronto',year:'2-digit',month:'numeric',day:'numeric'}
   :{timeZone:'America/Toronto',month:'numeric',day:'numeric',hour:'numeric',minute:'2-digit'};
 return new Intl.DateTimeFormat('en-US',opts).format(new Date(t*1000));
}
function ensureChart(){
 if(lwChart)return;
 const host=byId('chart-canvas');
 lwChart=LightweightCharts.createChart(host,{autoSize:true,
   layout:{background:{type:LightweightCharts.ColorType.Solid,color:'#131722'},textColor:'#d1d4dc',fontSize:12},
   grid:{vertLines:{color:'#1e222d'},horzLines:{color:'#1e222d'}},
   rightPriceScale:{borderColor:'#2a2e39',scaleMargins:{top:0.06,bottom:0.22}},
   localization:{timeFormatter:estTimeFormatter},
   timeScale:{borderColor:'#2a2e39',timeVisible:true,secondsVisible:false,rightOffset:2,
     tickMarkFormatter:estTickFormatter}});
 candleSeries=lwChart.addSeries(LightweightCharts.CandlestickSeries,{
   upColor:SIP_UP.body,downColor:SIP_DOWN.body,wickUpColor:SIP_UP.wick,wickDownColor:SIP_DOWN.wick,
   borderVisible:false});
 volumeSeries=lwChart.addSeries(LightweightCharts.HistogramSeries,{priceScaleId:'volume',priceFormat:{type:'volume'},
   lastValueVisible:false,priceLineVisible:false});
 lwChart.priceScale('volume').applyOptions({scaleMargins:{top:0.82,bottom:0}});
 lwChart.subscribeCrosshairMove(param=>renderDataWindow(param&&param.time?chartMergedByTime.get(param.time):null));
}
function resetChartView(){
 if(!lwChart||!chartBarCount)return;
 lwChart.timeScale().setVisibleLogicalRange({from:Math.max(0,chartBarCount-VISIBLE_BARS),to:chartBarCount+2});
}
function buildSeriesData(sip,iex,gaps){
 const merged=new Map();
 for(const b of sip)merged.set(b.ts,{...b,src:'SIP'});
 for(const b of iex)if(!merged.has(b.ts))merged.set(b.ts,{...b,src:'IEX'});
 const times=new Set([...merged.keys(),...gaps.map(g=>g.start)]);
 const sorted=[...times].sort();
 chartMergedByTime=new Map();
 chartLatestTime=null;
 const candles=[],volumes=[];
 for(const ts of sorted){
  const time=Math.floor(Date.parse(ts)/1000),bar=merged.get(ts);
  if(!bar){candles.push({time});volumes.push({time});continue}
  const up=bar.close>=bar.open,palette=bar.src==='SIP'?(up?SIP_UP:SIP_DOWN):(up?IEX_UP:IEX_DOWN);
  candles.push({time,open:bar.open,high:bar.high,low:bar.low,close:bar.close,
    color:palette.body,wickColor:palette.wick});
  volumes.push({time,value:bar.volume??0,color:palette.body+'77'});
  chartMergedByTime.set(time,{...bar,ts,time});
  chartLatestTime=time;
 }
 chartBarCount=candles.length;
 return {candles,volumes};
}
function renderDataWindow(bar){
 const box=byId('chart-datawindow');
 const b=bar||(chartLatestTime!=null?chartMergedByTime.get(chartLatestTime):null);
 if(!b){box.innerHTML='<span class="muted">No bar selected.</span>';return}
 const change=b.open?((b.close-b.open)/b.open*100):null;
 box.innerHTML=[
  ['Feed',esc(b.src)],['Time',esc(pretty(b.ts))],
  ['Open',esc(number(b.open))],['High',esc(number(b.high))],['Low',esc(number(b.low))],['Close',esc(number(b.close))],
  ['Change',change==null?'Unknown':`${change>0?'+':''}${change.toFixed(2)}%`],
  ['Volume',b.volume==null?'Unknown':Number(b.volume).toLocaleString()],
  ['Trades',b.trade_count==null?'Unknown':Number(b.trade_count).toLocaleString()],
  ['Received',esc(pretty(b.ingested_at))],
 ].map(([k,v])=>`<span><small>${k}</small><br>${v}</span>`).join('');
}
function chartLegend(d,gapCount){
 const sub=d.subscription,subNote=!sub||d.timeframe!=='1m'?'':sub.status==='SUBSCRIBED'?'':
   sub.status==='LIVE_LIMIT_REACHED'?` · Live lease: stream slot limit reached (${sub.slots_used}/${sub.limit})`:` · Live lease: ${readable(sub.status)}`;
 const unit=d.timeframe==='1d'?'session':'minute';
 return `${d.sip.length} SIP bar${d.sip.length===1?'':'s'} · ${d.iex.length} IEX bar${d.iex.length===1?'':'s'} not yet replaced by SIP · ${gapCount} missing ${unit}${gapCount===1?'':'s'} flagged${subNote}`;
}
async function loadChartBars(opts={}){
 if(!chartSelected)return;
 const seq=++chartRequestSeq, s=byId('chart-status');
 try{
  const params=new URLSearchParams({id:chartSelected.id,timeframe:chartTimeframe,
    from:chartRangeStart.toISOString(),to:chartRangeEnd.toISOString()});
  const response=await fetch('/api/chart/bars?'+params,{headers:{'X-ATS-Local':'1'},cache:'no-store'});
  const d=await response.json();
  if(!response.ok)throw Error(d.error||'Unable to load bars');
  if(seq!==chartRequestSeq)return;
  ensureChart();
  const prevBarCount=chartBarCount,prevRange=lwChart.timeScale().getVisibleLogicalRange();
  const {candles,volumes}=buildSeriesData(d.sip,d.iex,d.gaps);
  candleSeries.setData(candles);volumeSeries.setData(volumes);
  if(opts.resetView)resetChartView();
  else if(prevRange && prevBarCount && prevRange.to>=prevBarCount-5){
   const span=prevRange.to-prevRange.from,to=chartBarCount+2;
   lwChart.timeScale().setVisibleLogicalRange({from:to-span,to});
  }
  if(chartTimeframe==='1m' && d.quote && d.quote.bid!=null && d.quote.ask!=null){
   const mid=(Number(d.quote.bid)+Number(d.quote.ask))/2;
   const opts2={price:mid,color:IEX_UP.body,lineWidth:1,lineStyle:LightweightCharts.LineStyle.Dotted,
     axisLabelVisible:true,title:'IEX mid'+relativeAgo(d.quote_received)};
   if(quotePriceLine)quotePriceLine.applyOptions(opts2);else quotePriceLine=candleSeries.createPriceLine(opts2);
  }else if(quotePriceLine){candleSeries.removePriceLine(quotePriceLine);quotePriceLine=null}
  renderDataWindow(null);
  s.className='status';
  s.textContent=`${chartSelected.ticker} · ${chartTimeframe} · ${chartLegend({...d,timeframe:chartTimeframe},d.gaps.length)} · Refreshed ${dateRel(d.as_of)}`;
 }catch(e){if(seq===chartRequestSeq){s.className='status error';s.textContent=`Unable to refresh chart: ${e.message}`}}
}
function startChartPolling(){
 if(chartPollTimer)clearInterval(chartPollTimer);
 chartPollTimer=setInterval(()=>{if(!document.hidden)loadChartBars()},15000);
}
function selectChartInstrument(item){
 chartSelected=item;
 byId('chart-search').value=item.ticker;
 renderChartSearchResults([]);
 const r=defaultChartRange(chartTimeframe);chartRangeStart=r.start;chartRangeEnd=r.end;
 loadChartBars({resetView:true});startChartPolling();
}
function setChartTimeframe(tf){
 if(tf===chartTimeframe)return;
 chartTimeframe=tf;
 document.querySelectorAll('.tf-btn').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.tf===tf)));
 const r=defaultChartRange(tf);chartRangeStart=r.start;chartRangeEnd=r.end;
 if(chartSelected)loadChartBars({resetView:true});
}
function loadEarlierChart(){
 if(!chartSelected)return;
 const span=chartRangeEnd-chartRangeStart;
 chartRangeStart=new Date(chartRangeStart.getTime()-span);
 loadChartBars();
}
function initChart(){
 if(chartLoaded)return;chartLoaded=true;
 loadChartInstrumentList();
 byId('chart-search').addEventListener('input',onChartSearchInput);
 byId('chart-search').addEventListener('focus',onChartSearchInput);
 document.addEventListener('click',e=>{if(!e.target.closest('.chart-search-wrap'))renderChartSearchResults([])});
 byId('chart-search-results').addEventListener('click',e=>{
  const row=e.target.closest('[data-id]');if(!row)return;
  const item=chartInstruments.find(a=>a.id===row.dataset.id);if(item)selectChartInstrument(item);
 });
 document.querySelectorAll('.tf-btn').forEach(b=>b.addEventListener('click',()=>setChartTimeframe(b.dataset.tf)));
 byId('chart-load-earlier').addEventListener('click',loadEarlierChart);
 byId('chart-reset-view').addEventListener('click',resetChartView);
 byId('chart-status').textContent='Search for a ticker above to load its chart.';
}
document.querySelectorAll('[role=tab]').forEach(button=>button.addEventListener('click',()=>{
 if(button.dataset.tab==='chart')initChart();
}));
if(document.querySelector('[data-tab="chart"]')?.getAttribute('aria-selected')==='true')initChart();
