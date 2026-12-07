"""Single Basic-plan delayed-SIP stream; persist native minute bars and updates."""
import asyncio
import json
import os
from datetime import UTC, datetime

import websockets
from psycopg.types.json import Jsonb

from atsdata.runtime import create_service
from atsdata.stores.postgres.db import connect


def instruments():
    with connect() as c:
        rows=c.execute("""SELECT i.instrument_id,i.ticker FROM instruments i
            LEFT JOIN instrument_identity_alias a ON a.alias_id=i.instrument_id
            WHERE a.alias_id IS NULL AND i.record->>'status'='ACTIVE'
            AND EXISTS (SELECT 1 FROM instrument_provider_mapping m
                WHERE m.instrument_id=i.instrument_id AND m.provider_id='alpaca'
                AND m.identifier_type='ASSET_ID')
            AND i.ticker IS NOT NULL ORDER BY i.ticker,i.instrument_id""").fetchall()
    counts={}
    for row in rows: counts[row['ticker']]=counts.get(row['ticker'],0)+1
    # Ambiguous symbols are not silently assigned to an arbitrary identity.
    return {r['ticker']:r['instrument_id'] for r in rows if counts[r['ticker']]==1}


def state(connected,subscriptions=0,error=None,event=False,dropped=0):
    with connect() as c:
        c.execute("""INSERT INTO stream_gateway_state(feed,connected,updated_at,last_event_at,error_code,subscriptions,dropped)
          VALUES('DELAYED_SIP',%s,now(),CASE WHEN %s THEN now() END,%s,%s,%s)
          ON CONFLICT(feed) DO UPDATE SET connected=excluded.connected,updated_at=now(),
          last_event_at=coalesce(excluded.last_event_at,stream_gateway_state.last_event_at),
          error_code=excluded.error_code,subscriptions=excluded.subscriptions,
          dropped=stream_gateway_state.dropped+excluded.dropped""",(connected,event,error,subscriptions,dropped))


def save_bar(sid,raw,received):
    ts=datetime.fromisoformat(raw['t'].replace('Z','+00:00'))
    with connect() as c:
        c.execute("""INSERT INTO stream_bars(instrument_id,feed,ts,payload,received_at)
          VALUES(%s,'SIP',%s,%s,%s) ON CONFLICT(instrument_id,feed,ts)
          DO UPDATE SET payload=excluded.payload,received_at=excluded.received_at
          WHERE stream_bars.received_at<=excluded.received_at""",(sid,ts,Jsonb(raw),received))


async def persist(queue):
    while True:
        sid,raw,received=await queue.get()
        try:
            await asyncio.to_thread(save_bar,sid,raw,received)
        finally:
            queue.task_done()


async def run():
    create_service(1)  # Initialize schema and validate configured providers.
    queue=asyncio.Queue(maxsize=4096)
    writer=asyncio.create_task(persist(queue))
    with connect() as owner:
        if not owner.execute("SELECT pg_try_advisory_lock(198507) AS owns").fetchone()['owns']:
            raise RuntimeError('delayed SIP gateway already running')
        delay=1
        while True:
            ws=None
            try:
                async with websockets.connect('wss://stream.data.alpaca.markets/v2/delayed_sip',open_timeout=15,ping_interval=20,ping_timeout=20) as ws:
                    await asyncio.wait_for(ws.recv(),10)
                    await ws.send(json.dumps({'action':'auth','key':os.environ['ALPACA_KEY_ID'],'secret':os.environ['ALPACA_SECRET_KEY']}))
                    reply=json.loads(await asyncio.wait_for(ws.recv(),10))
                    if not any(x.get('msg')=='authenticated' for x in reply): raise RuntimeError('AUTHENTICATION_FAILED')
                    active={}; confirmed=set(); refresh=0.; delay=1; observed=False
                    while True:
                        if writer.done(): raise RuntimeError('PERSISTENCE_FAILED')
                        now=asyncio.get_running_loop().time()
                        if now>=refresh:
                            desired=await asyncio.to_thread(instruments)
                            if len(desired)>30: raise RuntimeError('SYMBOL_LIMIT_EXCEEDED')
                            remove=list(set(active)-set(desired)); add=list(set(desired)-set(active))
                            if remove: await ws.send(json.dumps({'action':'unsubscribe','bars':remove,'updatedBars':remove}))
                            if add: await ws.send(json.dumps({'action':'subscribe','bars':add,'updatedBars':add}))
                            active=desired; refresh=now+30
                            await asyncio.to_thread(state,True,len(confirmed),None,observed)
                            observed=False
                        try: messages=json.loads(await asyncio.wait_for(ws.recv(),1))
                        except asyncio.TimeoutError: continue
                        for raw in messages:
                            if raw.get('T')=='error': raise RuntimeError('UPSTREAM_ERROR_'+str(raw.get('code','UNKNOWN')))
                            if raw.get('T')=='subscription':
                                confirmed=set(raw.get('bars',[]))
                                await asyncio.to_thread(state,True,len(confirmed))
                                continue
                            if raw.get('T') not in ('b','u') or raw.get('S') not in active: continue
                            if queue.full():
                                await asyncio.to_thread(state,False,len(active),'PERSISTENCE_QUEUE_FULL',False,1)
                                raise RuntimeError('PERSISTENCE_QUEUE_FULL')
                            queue.put_nowait((active[raw['S']],raw,datetime.now(UTC)))
                            observed=True
            except Exception as exc:
                code=str(exc) if isinstance(exc,RuntimeError) and str(exc).startswith(('UPSTREAM_ERROR_','AUTHENTICATION_FAILED','PERSISTENCE_','SYMBOL_LIMIT_')) else type(exc).__name__
                await asyncio.to_thread(state,False,0,code)
                if writer.done():
                    raise RuntimeError('PERSISTENCE_FAILED') from None
                await asyncio.sleep(delay); delay=min(delay*2,30)


if __name__=='__main__':
    asyncio.run(run())
