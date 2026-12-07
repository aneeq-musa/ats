"""Server-side instrument discovery and administrator-confirmed onboarding.

Runs inside ATS app container; JSON on stdin/stdout. Never logs provider credentials.
"""
import json
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
from math import ceil
from bisect import bisect_left, bisect_right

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


def collapse_minute_gaps(items):
    """Combine adjacent ledger fragments before ignoring isolated minutes."""
    reason='No stored bar; review trade activity'
    other=[x for x in items if x['reason']!=reason]
    gaps=sorted((x for x in items if x['reason']==reason),key=lambda x:datetime.fromisoformat(x['start']))
    merged=[]
    for gap in gaps:
        if merged and datetime.fromisoformat(merged[-1]['end']) == datetime.fromisoformat(gap['start']):
            merged[-1]['end']=gap['end']
            merged[-1]['bars']+=gap['bars']
            merged[-1]['minutes']+=gap['minutes']
        else:
            merged.append(dict(gap))
    return other+[gap for gap in merged if gap['bars']>1]


def gaps(payload):
    sid=payload['id']; timeframe=payload['timeframe']; feed=payload['feed']
    provider=payload['provider']; adjustment=payload['adjustment']
    page=max(0,int(payload.get('page',0)))
    if timeframe not in ('1m','1d') or adjustment != 'RAW':
        raise ValueError('Validation is available for native 1m and 1d RAW bars only')
    with connect() as c:
        c.execute('SET TRANSACTION READ ONLY')
        instrument=c.execute("SELECT record->>'primary_exchange' AS exchange,record->>'listing_date' AS listing FROM instruments WHERE instrument_id=%s",(sid,)).fetchone()
        if not instrument: raise ValueError('Instrument not found')
        rows=c.execute("""SELECT lower(covered) AS start_at,upper(covered) AS end_at
            FROM data_coverage WHERE instrument_id=%s AND dataset='bars' AND timeframe=%s
            AND feed=%s AND provider_id=%s AND adjustment=%s
            ORDER BY lower(covered)""",(sid,timeframe,feed,provider,adjustment)).fetchall()
        files=c.execute("""SELECT path FROM bar_files WHERE instrument_id=%s AND timeframe=%s
            AND feed=%s AND superseded_by IS NULL""",(sid,timeframe,feed)).fetchall()
        quarantined=c.execute("""SELECT payload->>'ts' AS ts,reason FROM quarantine
            WHERE instrument_id=%s AND dataset='bars' AND provider_id=%s AND resolution IS NULL
            AND payload->>'timeframe'=%s AND payload->>'feed'=%s""",(sid,provider,timeframe,feed)).fetchall()
        stream=c.execute("""SELECT ts,payload FROM stream_bars WHERE instrument_id=%s AND feed=%s
            AND %s='1m' AND %s='alpaca'""",(sid,feed,timeframe,provider)).fetchall()
    import duckdb
    paths=[r['path'] for r in files]
    observations=[]
    if paths:
        with duckdb.connect() as db:
            table=db.execute("""SELECT ts,open,high,low,close,volume FROM (
                SELECT *,row_number() OVER(PARTITION BY ts ORDER BY
                  (source_kind='HISTORICAL') DESC,revision DESC,ingested_at DESC) AS rn
                FROM read_parquet(?,hive_partitioning=false,union_by_name=true)
                WHERE source=?) WHERE rn=1 ORDER BY ts""",(paths,provider)).to_arrow_table()
            observations=[(x['ts'],x['open'],x['high'],x['low'],x['close'],x['volume']) for x in table.to_pylist()]
    stored_ts={x[0] for x in observations}
    for row in stream:
        p=row['payload']
        if row['ts'] not in stored_ts and all(p.get(k) is not None for k in ('o','h','l','c','v')):
            observations.append((row['ts'],p['o'],p['h'],p['l'],p['c'],p['v']))
    observations.sort(key=lambda x:x[0])
    cal=ExchangeCalendar().for_exchange(instrument['exchange'])
    listing=date.fromisoformat(instrument['listing']) if instrument['listing'] else None
    seen={x[0] for x in observations}; ordered_seen=sorted(ts for ts in seen if not ts.second and not ts.microsecond); items=[]
    for item in quarantined:
        if item['ts']:
            items.append({'start':item['ts'],'end':item['ts'],'minutes':0,'bars':1,
                          'reason':'Rejected bar: '+item['reason']})
    if rows:
        first_day=min(row['start_at'] for row in rows).date()-timedelta(days=1)
        last_day=max(row['end_at'] for row in rows).date()+timedelta(days=1)
        sessions=(cal.intraday_sessions(first_day,last_day) if timeframe=='1m'
                  else cal.sessions(first_day,last_day))
        ends=[x.end for x in sessions]
    else:
        sessions=[]; ends=[]
    for row in rows:
        start,end=row['start_at'],row['end_at']
        index=bisect_right(ends,start)
        while index<len(sessions) and sessions[index].start<end:
            session=sessions[index]; index+=1
            local_day=session.start.astimezone(ZoneInfo('America/New_York')).date()
            if session.start.astimezone(ZoneInfo('America/New_York')).hour>=21:
                local_day=session.end.astimezone(ZoneInfo('America/New_York')).date()
            if listing and local_day<listing: continue
            first=max(start,session.start); last=min(end,session.end)
            if first>=last: continue
            if timeframe=='1d':
                if start <= session.start < end and session.start not in seen:
                    items.append({'start':session.start.isoformat(),'end':session.end.isoformat(),
                                  'minutes':(session.end-session.start).total_seconds()/60,'bars':1,'reason':'Daily bar not found'})
                continue
            cursor=first.replace(second=0,microsecond=0)
            if cursor<first: cursor+=timedelta(minutes=1)
            first_index=bisect_left(ordered_seen,cursor); last_index=bisect_left(ordered_seen,last)
            for present in ordered_seen[first_index:last_index]:
                if present>cursor:
                    minutes=int((present-cursor).total_seconds()/60)
                    items.append({'start':cursor.isoformat(),'end':present.isoformat(),'minutes':minutes,'bars':minutes,'reason':'No stored bar; review trade activity'})
                cursor=present+timedelta(minutes=1)
            if cursor<last:
                minutes=ceil((last-cursor).total_seconds()/60)
                final=cursor+timedelta(minutes=minutes)
                items.append({'start':cursor.isoformat(),'end':final.isoformat(),'minutes':minutes,'bars':minutes,'reason':'No stored bar; review trade activity'})
    if timeframe=='1m':
        items=collapse_minute_gaps(items)
    # Large moves are review signals only: real moves, splits and corrections can trigger them.
    previous=None
    for ts,o,h,l,close,volume in observations:
        if previous and (timeframe=='1d' or ts-previous[0]==timedelta(minutes=1)) and previous[1]>0:
            change=close/previous[1]-1
            threshold=.10 if timeframe=='1m' else .20
            if abs(change)>=threshold:
                items.append({'start':ts.isoformat(),'end':(ts+timedelta(minutes=1)).isoformat() if timeframe=='1m' else ts.isoformat(),
                              'minutes':1 if timeframe=='1m' else 0,'bars':1,
                              'reason':f'Large close-to-close move ({change:+.1%}); review corporate actions and source'})
        previous=(ts,close)
    items.sort(key=lambda x:x['start'],reverse=True)
    return {'items':items if payload.get('_all') else items[page*25:(page+1)*25],'total':len(items),'page':page,
            'note':'Scans stored bars within recorded coverage windows and applicable exchange sessions, including extended hours. Isolated single missing minutes are ignored. Longer gaps and large moves need review; they are not proof of bad data. Unattempted windows are not checked. 1m moves of 10% and daily moves of 20% or more are flagged.'}


def market_status():
    now=datetime.now(UTC)
    day=now.astimezone(ZoneInfo('America/New_York')).date()
    session=ExchangeCalendar().for_exchange('XNYS').bounds(day)
    return {'regular_open':bool(session and session.start <= now < session.end),
            'label':'Regular session open' if session and session.start <= now < session.end else 'Outside regular market hours'}


def latest_market():
    """Read snapshots already saved by ATS, without subscribing or making provider calls."""
    import duckdb
    with connect() as c:
        c.execute('SET TRANSACTION READ ONLY')
        instruments=c.execute('SELECT instrument_id,ticker,name FROM instruments ORDER BY ticker,instrument_id').fetchall()
        quotes=c.execute('SELECT instrument_id,payload,updated_at FROM live_quotes').fetchall()
        stream_rows=c.execute("""SELECT DISTINCT ON(instrument_id,feed) instrument_id,feed,ts,payload,received_at
            FROM stream_bars ORDER BY instrument_id,feed,ts DESC""").fetchall()
        files=c.execute("""SELECT instrument_id,timeframe,feed,path,min_ts,max_ts FROM bar_files
            WHERE superseded_by IS NULL AND timeframe IN ('1m','1d') AND feed IN ('SIP','IEX')
            ORDER BY max_ts DESC""").fetchall()
    grouped={}
    for f in files:
        grouped.setdefault((f['instrument_id'],f['timeframe'],f['feed']),[]).append(f)
    quote_by_id={q['instrument_id']:q for q in quotes}
    stream_by_key={(r['instrument_id'],r['feed']):r for r in stream_rows}
    output=[]
    with duckdb.connect() as db:
        for instrument in instruments:
            sid=instrument['instrument_id']; q=quote_by_id.get(sid)
            feeds={key[2] for key in grouped if key[0]==sid and key[1]=='1m'}
            feeds.update(key[1] for key in stream_by_key if key[0]==sid)
            if q and q['payload'].get('feed') in ('IEX','SIP'): feeds.add(q['payload']['feed'])
            if not feeds: feeds={'UNKNOWN'}
            for feed in sorted(feeds):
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
                quote=q if q and q['payload'].get('feed')==feed else None
                output.append({'id':sid,'ticker':instrument['ticker'],'name':instrument['name'],
                    'feed':feed,'bar':bar,'previous_close':reference,
                    'quote':quote['payload'] if quote else None,
                    'quote_received':quote['updated_at'] if quote else None})
    return {'rows':output,'as_of':datetime.now(UTC)}


def main():
    try:
        op=sys.argv[1]; payload=json.load(sys.stdin)
        result=assets() if op=='assets' else preview(payload['asset']) if op=='preview' else add(payload['preview']) if op=='add' else gaps(payload) if op=='gaps' else market_status() if op=='market' else latest_market() if op=='latest_market' else None
        if result is None: raise ValueError('INVALID_OPERATION')
        print(json.dumps({'ok':True,'data':result},default=str))
    except Exception as exc:
        print(json.dumps({'ok':False,'error':str(exc) if isinstance(exc,ValueError) else type(exc).__name__}))
        sys.exit(1)


if __name__ == '__main__':
    main()
