"""Bounded free reference probes; never save credentials or request headers."""
import json
import os
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'phase0'))
from run import load_dotenv
from common import http, alpaca_headers, redact
load_dotenv(Path('phase0/.env'))
checks = [
 ('sec_tickers', 'https://www.sec.gov/files/company_tickers_exchange.json', {'User-Agent': os.environ['SEC_USER_AGENT']}),
 ('alpaca_spcx', 'https://paper-api.alpaca.markets/v2/assets/SPCX', alpaca_headers()),
]
for name, url, headers in checks:
 try:
  r = http('GET', url, headers=headers, retries=0, timeout=30)
  try: body = r.json()
  except ValueError: body = {'non_json': True}
  Path(f'tests/fixtures/{name}.json').write_text(json.dumps(redact({'status':r.status_code,'body':body}), indent=2))
  if name == 'sec_tickers' and r.status_code == 200:
   print(name, r.status_code, 'SPCX rows:', [x for x in body['data'] if x[2]=='SPCX'])
  else: print(name, r.status_code, {k:body.get(k) for k in ('symbol','name','status','message')})
 except Exception as e:
  print(name, type(e).__name__)
