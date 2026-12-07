import asyncio,json,os,sys
from pathlib import Path
sys.path.insert(0,str(Path('phase0').resolve()))
from run import load_dotenv
from common import redact
load_dotenv(Path('phase0/.env'))
async def main():
 import websockets
 rows=[]
 async with websockets.connect('wss://stream.data.alpaca.markets/v2/iex',open_timeout=15) as ws:
  rows.extend(json.loads(await ws.recv()))
  await ws.send(json.dumps({'action':'auth','key':os.environ['ALPACA_KEY_ID'],'secret':os.environ['ALPACA_SECRET_KEY']}))
  rows.extend(json.loads(await ws.recv()))
  await ws.send(json.dumps({'action':'subscribe','trades':['AAPL'],'quotes':['AAPL']}))
  until=asyncio.get_running_loop().time()+8
  while asyncio.get_running_loop().time()<until:
   try: rows.extend(json.loads(await asyncio.wait_for(ws.recv(),2)))
   except asyncio.TimeoutError: pass
 Path('tests/fixtures/alpaca_stream.json').write_text(json.dumps(redact(rows),indent=2))
 print('stream types',sorted({r['T'] for r in rows}),'count',len(rows))
asyncio.run(main())
