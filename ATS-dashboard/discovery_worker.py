"""Server-side instrument discovery and administrator-confirmed onboarding.

Runs inside ATS app container; JSON on stdin/stdout. Never logs provider credentials.
"""
import json
import sys
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml
from psycopg.types.json import Jsonb
from ulid import ULID

from atsdata.domain.models import Identifier, Instrument
from atsdata.planner.windows import monthly_chunks, parse_time
from atsdata.providers.calendar import ExchangeCalendar
from atsdata.providers.fmp import FMPReference
from atsdata.service.transport import Transport
from atsdata.stores.postgres.control import ProviderControl
from atsdata.stores.postgres.db import connect

CONFIG = yaml.safe_load(Path('config/providers.yaml').read_text())


def transport():
    return Transport(ProviderControl(CONFIG), priority=1)


def assets():
    data=transport()('alpaca','GET','https://paper-api.alpaca.markets/v2/assets',params={'status':'active','asset_class':'us_equity'})
    return [{'id':a.get('id'),'symbol':a.get('symbol'),'name':a.get('name'),
             'exchange':a.get('exchange'),'asset_class':a.get('class'),'status':a.get('status'),
             'price_increment':a.get('price_increment'),'currency':a.get('currency')}
            for a in data if a.get('id') and a.get('symbol')]


def preview(asset):
    t=transport(); symbol=asset['symbol']
    result={'asset':asset,'sec':[],'profile':None,'warnings':[]}
    try:
        profile=FMPReference(t,CONFIG['providers']['fmp']).profile(symbol)
        if profile and str(profile.get('symbol','')).upper()==symbol.upper():
            keys=['symbol','companyName','exchange','exchangeShortName','ipoDate','isEtf','sector','industry','country','currency','description','website']
            result['profile']={k:profile.get(k) for k in keys}
        else: result['warnings'].append('FMP profile not available for this symbol')
    except Exception as e: result['warnings'].append('FMP lookup unavailable: '+type(e).__name__)
    try:
        is_fund=(result['profile'] or {}).get('isEtf') is True
        url='https://www.sec.gov/files/company_tickers_mf.json' if is_fund else 'https://www.sec.gov/files/company_tickers_exchange.json'
        reg=t('sec_edgar','GET',url)
        names=[str(f).lower().replace('_','') for f in reg.get('fields',[])]
        for raw in reg.get('data',[]):
            row=dict(zip(names,raw))
            ticker=row.get('symbol') or row.get('ticker')
            if str(ticker).upper()!=symbol.upper(): continue
            if is_fund:
                result['sec'].append({'cik':str(row.get('cik')),'name':(result['profile'] or {}).get('companyName') or symbol,'symbol':ticker,'exchange':None,'kind':'fund','series_id':row.get('seriesid'),'class_id':row.get('classid'),'source_url':url})
            else:
                result['sec'].append({'cik':str(row.get('cik')),'name':row.get('name'),'symbol':ticker,'exchange':row.get('exchange'),'kind':'company','source_url':url})
    except Exception as e: result['warnings'].append('SEC lookup unavailable: '+type(e).__name__)
    if len(result['sec'])>1:
        result['warnings'].append('Multiple SEC candidates require identity review before adding')
    elif result['sec'] and result['sec'][0].get('kind')!='fund':
        exchange_map={'NASDAQ':'XNAS','NYSE':'XNYS','ARCA':'ARCX','NYSEARCA':'ARCX','AMEX':'XASE','BATS':'BATS','IEX':'IEXG'}
        sec_map={'Nasdaq':'XNAS','NYSE':'XNYS','CBOE':'XCBO','TXSE':'TXSE'}
        if sec_map.get(result['sec'][0]['exchange']) != exchange_map.get(asset.get('exchange'),asset.get('exchange')):
            result['warnings'].append('SEC and Alpaca exchange differ; SEC identity will remain unlinked')
    elif not result['sec']:
        result['warnings'].append('No SEC ticker match; issuer identity will remain unlinked')
    return result


def add(item):
    asset=item['asset']; symbol=asset['symbol']; asset_id=asset['id']
    if not symbol or not asset_id: raise ValueError('INVALID_ASSET')
    now=datetime.now(UTC); profile=item.get('profile') or {}; sec=item.get('sec') or []
    if len(sec)>1: raise ValueError('AMBIGUOUS_SEC_MATCH')
    exchange={'NASDAQ':'XNAS','NYSE':'XNYS','ARCA':'ARCX','NYSEARCA':'ARCX','AMEX':'XASE','BATS':'BATS','IEX':'IEXG'}.get(asset.get('exchange'),asset.get('exchange') or 'UNKNOWN')
    sec_ex={'Nasdaq':'XNAS','NYSE':'XNYS','CBOE':'XCBO','TXSE':'TXSE'}
    fund=sec[0] if len(sec)==1 and sec[0].get('kind')=='fund' else None
    cik=sec[0]['cik'] if len(sec)==1 and (fund or sec_ex.get(sec[0]['exchange'])==exchange) else None
    inception=None
    try:
        if profile.get('ipoDate'): inception=date.fromisoformat(profile['ipoDate'])
    except (TypeError,ValueError): pass
    sid=str(ULID()); instrument=Instrument(instrument_id=sid,issuer_id=(f"SEC_FUND:{fund['series_id']}" if fund and fund.get('series_id') else f'CIK:{cik}' if cik else f'ALPACA:{asset_id}'),
        ticker=symbol,name=asset.get('name') or symbol,primary_exchange=exchange,cik=cik,
        source='alpaca',fetched_at=now,listing_date=inception,
        instrument_type='ETF' if profile.get('isEtf') is True else 'COMMON_STOCK' if profile.get('isEtf') is False else 'UNKNOWN',
        country=profile.get('country'),currency=profile.get('currency') or asset.get('currency'),sector=profile.get('sector'),industry=profile.get('industry'),
        tick_size=float(asset['price_increment']) if asset.get('price_increment') else None,
        tick_size_source='alpaca' if asset.get('price_increment') else None,
        description=profile.get('description'),website=profile.get('website'),taxonomy='FMP' if profile else None)
    if profile:
        fields={name:getattr(instrument,name) for name in ('country','currency','sector','industry','description','website','taxonomy')}
        instrument.context_history.append({'available_at':now.isoformat(),'provider':'fmp','fields':fields})
        instrument.reference_provenance.append({'provider':'fmp','fetched_at':now.isoformat(),'fields':list(fields)})
    cal=ExchangeCalendar().for_exchange(exchange); available=now-timedelta(minutes=16)
    start=max(date(2023,1,3),inception) if inception else date(2023,1,3)
    daily_start=max(date(2016,1,4),inception) if inception else date(2016,1,4)
    closed=[x for x in cal.sessions((now-timedelta(days=14)).date(),now.date()) if x.end<=available]
    end=closed[-1].end if closed else available
    jobs=[]
    with connect() as c:
        c.execute('LOCK TABLE instruments,instrument_provider_mapping,jobs IN SHARE ROW EXCLUSIVE MODE')
        if c.execute('SELECT 1 FROM instruments WHERE upper(ticker)=upper(%s)',(symbol,)).fetchone(): raise ValueError('TICKER_ALREADY_EXISTS')
        c.execute('INSERT INTO instruments(instrument_id,ticker,name,record) VALUES(%s,%s,%s,%s)',(sid,symbol,instrument.name,Jsonb(instrument.model_dump(mode='json'))))
        identifiers=[('TICKER',symbol,'alpaca'),('VENDOR:alpaca',symbol,'alpaca')]+([('CIK',cik,'sec_edgar')] if cik else [])
        for typ,value,source in identifiers:
            c.execute('INSERT INTO instrument_identifier(instrument_id,id_type,id_value,source) VALUES(%s,%s,%s,%s)',(sid,typ,value,source))
        for typ,value in [('SYMBOL',symbol),('ASSET_ID',asset_id)]:
            c.execute('INSERT INTO instrument_provider_mapping(instrument_id,provider_id,identifier_type,identifier_value,verification_source,verified_at) VALUES(%s,%s,%s,%s,%s,%s)',(sid,'alpaca',typ,value,'Alpaca asset selected by administrator',now))
        if cik:
            c.execute('INSERT INTO instrument_provider_mapping(instrument_id,provider_id,identifier_type,identifier_value,verification_source,verified_at) VALUES(%s,%s,%s,%s,%s,%s)',(sid,'sec_edgar','CIK',cik,'SEC candidate and exchange reviewed at onboarding',now))
        if fund:
            for typ,value in [('SEC_FUND_SERIES',fund.get('series_id')),('SEC_FUND_CLASS',fund.get('class_id'))]:
                if value: c.execute('INSERT INTO instrument_identifier(instrument_id,id_type,id_value,source) VALUES(%s,%s,%s,%s)',(sid,typ,value,'sec_edgar'))
            ref={**fund,'natural_key':'sec-fund:'+str(fund.get('class_id')),'event_time':now.isoformat(),'available_at':now.isoformat()}
            c.execute('INSERT INTO records(instrument_id,dataset,natural_key,event_time,available_at,provider_id,payload) VALUES(%s,%s,%s,%s,%s,%s,%s)',(sid,'fund_reference',ref['natural_key'],now,now,'sec_edgar',Jsonb(ref)))
        if profile:
            c.execute('INSERT INTO instrument_provider_mapping(instrument_id,provider_id,identifier_type,identifier_value,verification_source,verified_at) VALUES(%s,%s,%s,%s,%s,%s)',(sid,'fmp','SYMBOL',symbol,'FMP profile selected by administrator',now))
        def enqueue(kind,priority,key,payload):
            row=c.execute('INSERT INTO jobs(kind,priority,dedupe_key,payload) VALUES(%s,%s,%s,%s) RETURNING id',(kind,priority,key,Jsonb(payload))).fetchone();jobs.append(row['id'])
        base={'instrument':sid,'start':daily_start.isoformat(),'end':end.isoformat()}
        enqueue('daily',1,'onboard:daily:'+sid,{**base,'feed':'SIP','provider':'alpaca'})
        enqueue('actions',1,'onboard:actions:'+sid,base)
        enqueue('asset_reference',1,'onboard:asset_reference:'+sid,{'instrument':sid})
        for dataset in ('fundamentals','earnings','news','sentiment'):
            enqueue('content',2,'onboard:'+dataset+':'+sid,{'instrument':sid,'dataset':dataset})
        if start<=available.astimezone(ZoneInfo('America/New_York')).date():
            for chunk in reversed(list(monthly_chunks(parse_time(start.isoformat(),'America/New_York'),available))):
                enqueue('bars',2,'onboard:minute:'+sid+':'+chunk.start.isoformat(),{'instrument':sid,'timeframe':'1m','start':chunk.start.isoformat(),'end':chunk.end.isoformat(),'feed':'SIP','provider':'alpaca'})
            for chunk in monthly_chunks(parse_time(start.isoformat(),'America/New_York'),available):
                enqueue('extended_backfill',2,'extended:'+sid+':'+chunk.start.isoformat(),{'instrument':sid,'start':chunk.start.isoformat(),'end':chunk.end.isoformat()})
    return {'instrument_id':sid,'ticker':symbol,'jobs':jobs,'minute_start':start.isoformat(),'daily_start':daily_start.isoformat(),'end':end.isoformat(),'sec_linked':bool(cik)}


def gaps(payload):
    """Manual, on-demand full rescan (unlike the nightly job, not incremental).

    Kept only for ad-hoc debugging via direct docker exec; the dashboard reads
    pre-computed results from quality_checks instead of calling this.
    """
    from atsdata.workers.quality import scan_stream
    page=max(0,int(payload.get('page',0)))
    result=scan_stream(payload['id'],payload['timeframe'],payload['feed'],payload['provider'],payload['adjustment'])
    gap_items=result['gap_items']
    return {**result,'gap_items':gap_items if payload.get('_all') else gap_items[page*25:(page+1)*25],'page':page}


def quality_detail(payload):
    """Paginated read of one stream's stored quality/gap items; no rescan."""
    page=max(0,int(payload.get('page',0)))
    kind='quality_items' if payload.get('kind')=='quality' else 'gap_items'
    with connect() as c:
        row=c.execute(
            """SELECT quality_total,gap_total,quality_items,gap_items,note,updated_at FROM quality_checks
               WHERE instrument_id=%s AND timeframe=%s AND feed=%s AND provider_id=%s AND adjustment=%s""",
            (payload['id'],payload['timeframe'],payload['feed'],payload['provider'],payload['adjustment']),
        ).fetchone()
    if not row:
        return {'quality_total':0,'gap_total':0,'items':[],'page':page,'note':None}
    items=row[kind]
    return {'quality_total':row['quality_total'],'gap_total':row['gap_total'],
            'items':items[page*25:(page+1)*25],'page':page,'note':row['note'],
            'updated_at':row['updated_at'].isoformat() if row['updated_at'] else None}


IEX_CLOSE_HOUR_ET = 18  # stated assumption (not yet confirmed against Alpaca's own IEX session docs)


def feed_status(now=None):
    """Per-feed open/closed status, so a quiet feed can be labeled rather than left looking stale.

    IEX has no extended-session calendar of its own here; it is treated as
    active 4am-IEX_CLOSE_HOUR_ET ET on any exchange trading day. SIP reuses
    ExchangeCalendar.intraday_sessions, which already models the overnight
    trading windows (pre-market, regular, after-hours, and - from the
    2026-12-07 cutover - the overnight session); outside all of those windows
    (e.g. the gap between after-hours close and the next overnight open) SIP
    has nothing to report either.
    """
    now = now or datetime.now(UTC)
    zone = ZoneInfo('America/New_York')
    local = now.astimezone(zone)
    cal = ExchangeCalendar()
    session = cal.bounds(local.date())
    regular_open = bool(session and session.start <= now < session.end)
    iex_active = bool(cal.bounds(local.date())) and time(4) <= local.time() < time(IEX_CLOSE_HOUR_ET)
    windows = cal.intraday_sessions(local.date() - timedelta(days=1), local.date())
    sip_active = any(w.start <= now < w.end for w in windows)
    return {'regular_open': regular_open,
            'label': 'Regular session open' if regular_open else 'Outside regular market hours',
            'iex_active': iex_active, 'iex_label': None if iex_active else 'IEX closed',
            'sip_active': sip_active, 'sip_label': None if sip_active else 'Market closed'}


def market_status():
    return feed_status()


def next_scheduled_runs(now=None):
    """Next fire time for each named scheduler slot, mirroring workers.scheduler.tick's own cadence."""
    from atsdata.workers.scheduler import EOD_HOUR_ET
    now = now or datetime.now(UTC)
    hourly = (now.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)).isoformat()
    daily_utc = (now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)).isoformat()
    zone = ZoneInfo('America/New_York')
    cal = ExchangeCalendar()
    local = now.astimezone(zone)
    anchor = local.replace(hour=EOD_HOUR_ET, minute=30, second=0, microsecond=0)
    probe = local.date() if local < anchor else local.date() + timedelta(days=1)
    eod_next = None
    for _ in range(14):
        if cal.bounds(probe):
            eod_next = datetime.combine(probe, anchor.time(), zone).astimezone(UTC).isoformat()
            break
        probe += timedelta(days=1)
    return {'news': hourly, 'sip_recovery': hourly, 'daily': daily_utc, 'reference': daily_utc,
            'close': eod_next, 'quality_check': eod_next}


def latest_market():
    """Read snapshots already saved by ATS, and renew a live IEX lease for the
    instruments shown.

    Always reports one IEX row and one SIP row per instrument: IEX is the
    single-exchange, low-latency feed shown to gauge real-time pipeline
    latency, while the consolidated SIP feed (15 minutes delayed) is
    authoritative. Missing data on either feed shows as Unknown rather than
    omitting the row.

    Unlike every other call in this file, this one does take out a provider
    subscription: it renews the same renewable 5-minute live lease a live
    chart would use, so the gateway actually streams trades and quotes for
    these instruments while this tab keeps polling. The lease is released by
    its own expiry a few minutes after polling stops; it is capped by the
    configured 30 instrument/channel stream-slot limit, shared with any other
    live consumer.
    """
    import duckdb
    from atsdata.stores.postgres.live import LiveState
    FEEDS = ('IEX', 'SIP')
    with connect() as c:
        c.execute('SET TRANSACTION READ ONLY')
        instruments=c.execute('SELECT instrument_id,ticker,name FROM instruments ORDER BY ticker,instrument_id').fetchall()
        quotes=c.execute('SELECT instrument_id,payload,updated_at FROM live_quotes').fetchall()
        stream_rows=c.execute("""SELECT DISTINCT ON(instrument_id,feed) instrument_id,feed,ts,payload,received_at
            FROM stream_bars ORDER BY instrument_id,feed,ts DESC""").fetchall()
        files=c.execute("""SELECT instrument_id,timeframe,feed,path,min_ts,max_ts FROM bar_files
            WHERE superseded_by IS NULL AND timeframe IN ('1m','1d') AND feed IN ('SIP','IEX')
            ORDER BY max_ts DESC""").fetchall()
    try:
        subscription=LiveState().subscribe('ats_dashboard',instruments,['trades','quotes'],limit=30)
    except Exception as exc:
        subscription={'status':'SUBSCRIBE_FAILED','error':type(exc).__name__}
    grouped={}
    for f in files:
        grouped.setdefault((f['instrument_id'],f['timeframe'],f['feed']),[]).append(f)
    quote_by_id={q['instrument_id']:q for q in quotes}
    stream_by_key={(r['instrument_id'],r['feed']):r for r in stream_rows}
    output=[]
    with duckdb.connect() as db:
        for instrument in instruments:
            sid=instrument['instrument_id']; q=quote_by_id.get(sid)
            for feed in FEEDS:
                candidates=grouped.get((sid,'1m',feed),[])
                bar=None; reference=None
                if candidates:
                    latest=candidates[0]['max_ts']
                    paths=[x['path'] for x in candidates if x['min_ts']<=latest<=x['max_ts']]
                    table=db.execute("""SELECT ts,close,volume,trade_count,ingested_at,source,source_kind
                      FROM read_parquet(?,hive_partitioning=false,union_by_name=true)
                      WHERE feed=? ORDER BY ts DESC,(source_kind='HISTORICAL') DESC,
                      revision DESC,ingested_at DESC LIMIT 1""",(paths,feed)).to_arrow_table()
                    values=table.to_pylist(); bar=values[0] if values else None
                streamed=stream_by_key.get((sid,feed))
                if streamed and (not bar or streamed['ts']>bar['ts']):
                    raw=streamed['payload']
                    bar={'ts':streamed['ts'],'close':raw.get('c'),'volume':raw.get('v'),
                         'trade_count':raw.get('n'),'ingested_at':streamed['received_at'],
                         'source':'alpaca','source_kind':'DELAYED_STREAM'}
                if bar:
                    day=bar['ts'].astimezone(ZoneInfo('America/New_York')).date()
                    daily=grouped.get((sid,'1d','SIP'),[])
                    eligible=[x['path'] for x in daily if x['min_ts'].date() <= day]
                    if eligible:
                        table=db.execute("""SELECT close,session_date FROM read_parquet(?,hive_partitioning=false,union_by_name=true)
                          WHERE feed='SIP' AND session_date<? ORDER BY session_date DESC,
                          (source_kind='HISTORICAL') DESC,revision DESC,ingested_at DESC LIMIT 1""",(eligible,day)).to_arrow_table()
                        found=table.to_pylist(); reference=found[0] if found else None
                quote=q if feed=='IEX' and q and q['payload'].get('feed')=='IEX' else None
                output.append({'id':sid,'ticker':instrument['ticker'],'name':instrument['name'],
                    'feed':feed,'bar':bar,'previous_close':reference,
                    'quote':quote['payload'] if quote else None,
                    'quote_received':quote['updated_at'] if quote else None})
    return {'rows':output,'as_of':datetime.now(UTC),'subscription':subscription,'feed_status':feed_status()}


def chart_bars(payload):
    """Read stored bars for one instrument for the Chart tab, SIP and IEX together.

    Read-only against stored data; for timeframe='1m' it also renews the same
    kind of live IEX lease latest_market() takes out, scoped to just this one
    instrument, so the chart can show live NBBO alongside stored bars. Once a
    SIP bar exists for a minute it is authoritative and the IEX bar for that
    same minute is dropped from the output; expected-but-missing minutes
    (within the instrument's trading sessions) are reported as gaps so the
    chart can render a visible blank stretch instead of silently compressing.
    """
    import duckdb
    from atsdata.providers.calendar import ExchangeCalendar
    from atsdata.stores.postgres.live import LiveState
    sid=payload['id']; timeframe=payload.get('timeframe','1m')
    if timeframe not in ('1m','1d'):
        raise ValueError('Unsupported timeframe')
    start=datetime.fromisoformat(payload['from']); end=datetime.fromisoformat(payload['to'])
    feeds=('SIP',) if timeframe=='1d' else ('SIP','IEX')
    with connect() as c:
        c.execute('SET TRANSACTION READ ONLY')
        instrument=c.execute("SELECT instrument_id,ticker,name,record->>'primary_exchange' AS exchange FROM instruments WHERE instrument_id=%s",(sid,)).fetchone()
        if not instrument:
            raise ValueError('Instrument not found')
        files=c.execute("""SELECT feed,path FROM bar_files WHERE instrument_id=%s AND timeframe=%s
            AND feed=ANY(%s) AND superseded_by IS NULL AND min_ts<%s AND max_ts>=%s""",
            (sid,timeframe,list(feeds),end,start)).fetchall()
        quote=None
        if timeframe=='1m':
            quote=c.execute('SELECT payload,updated_at FROM live_quotes WHERE instrument_id=%s',(sid,)).fetchone()
    by_feed={}
    for f in files:
        by_feed.setdefault(f['feed'],[]).append(f['path'])
    bars={}
    with duckdb.connect() as db:
        for feed in feeds:
            paths=by_feed.get(feed)
            if not paths:
                bars[feed]=[]; continue
            table=db.execute("""SELECT ts,open,high,low,close,volume,trade_count,ingested_at FROM (
                SELECT *,row_number() OVER (PARTITION BY ts ORDER BY
                  (source_kind='HISTORICAL') DESC,revision DESC,ingested_at DESC) AS rn
                FROM read_parquet(?,hive_partitioning=false,union_by_name=true)
                WHERE feed=? AND ts>=? AND ts<?) WHERE rn=1 ORDER BY ts""",
                [paths,feed,start,end]).to_arrow_table()
            bars[feed]=table.to_pylist()
    sip_ts={b['ts'] for b in bars.get('SIP',[])}
    iex=[b for b in bars.get('IEX',[]) if b['ts'] not in sip_ts] if timeframe=='1m' else []
    missing=[]
    exchange=instrument['exchange']
    if exchange and exchange!='UNKNOWN':
        cal=ExchangeCalendar().for_exchange(exchange)
        sessions=(cal.intraday_sessions(start.date(),end.date()) if timeframe=='1m'
                  else cal.sessions(start.date(),end.date()))
        present=sip_ts|{b['ts'] for b in bars.get('IEX',[])} if timeframe=='1m' else sip_ts
        for session in sessions:
            first=max(start,session.start); last=min(end,session.end)
            if first>=last: continue
            if timeframe=='1d':
                if session.start not in present:
                    missing.append({'start':session.start.isoformat(),'end':session.end.isoformat()})
                continue
            cursor=first.replace(second=0,microsecond=0)
            if cursor<first: cursor+=timedelta(minutes=1)
            while cursor<last:
                if cursor not in present:
                    missing.append({'start':cursor.isoformat(),'end':(cursor+timedelta(minutes=1)).isoformat()})
                cursor+=timedelta(minutes=1)
    try:
        subscription=LiveState().subscribe('ats_dashboard',[instrument],['trades','quotes'],limit=30) if timeframe=='1m' else None
    except Exception as exc:
        subscription={'status':'SUBSCRIBE_FAILED','error':type(exc).__name__}
    return {'ticker':instrument['ticker'],'name':instrument['name'],'exchange':exchange,
        'sip':bars.get('SIP',[]),'iex':iex,'gaps':missing,
        'quote':quote['payload'] if quote else None,
        'quote_received':quote['updated_at'] if quote else None,
        'subscription':subscription,'as_of':datetime.now(UTC)}


def main():
    try:
        op=sys.argv[1]; payload=json.load(sys.stdin)
        result=assets() if op=='assets' else preview(payload['asset']) if op=='preview' else add(payload['preview']) if op=='add' else gaps(payload) if op=='gaps' else quality_detail(payload) if op=='quality_detail' else market_status() if op=='market' else latest_market() if op=='latest_market' else chart_bars(payload) if op=='chart_bars' else next_scheduled_runs() if op=='next_scheduled_runs' else None
        if result is None: raise ValueError('INVALID_OPERATION')
        print(json.dumps({'ok':True,'data':result},default=str))
    except Exception as exc:
        print(json.dumps({'ok':False,'error':str(exc) if isinstance(exc,ValueError) else type(exc).__name__}))
        sys.exit(1)


if __name__ == '__main__':
    main()
