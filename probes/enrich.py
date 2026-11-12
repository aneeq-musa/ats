import json, os, sys
from pathlib import Path
sys.path.insert(0,str(Path('phase0').resolve()))
from run import load_dotenv
from common import http, redact
load_dotenv(Path('phase0/.env'))
for symbol in ('QQQ','SPY','SPCX'):
 headers={'X-OPENFIGI-APIKEY':os.environ['OPENFIGI_API_KEY']} if os.environ.get('OPENFIGI_API_KEY') else {}
 # Use requests directly: harness http does not accept JSON payloads.
 import requests
 r=requests.post('https://api.openfigi.com/v3/mapping',headers=headers,json=[{'idType':'TICKER','idValue':symbol,'exchCode':'US'}],timeout=30)
 body=r.json()
 Path(f'tests/fixtures/figi_{symbol.lower()}.json').write_text(json.dumps(redact({'status':r.status_code,'body':body}),indent=2))
 print(symbol,r.status_code,[(v.get('ticker'),v.get('securityType'),v.get('name')) for v in body[0].get('data',[])][:3] if isinstance(body,list) else 'non-list')
