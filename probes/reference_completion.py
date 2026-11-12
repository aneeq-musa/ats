exec(open('probes/datasets.py').read().split('windows=')[0])
import requests
jobs=[]
figi=json.loads(Path('tests/fixtures/figi_qqq.json').read_text())['body'][0]['data'][0]['figi']
jobs=[{'idType':'ID_BB_GLOBAL','idValue':figi},{'idType':'ID_ISIN','idValue':'US0378331005','exchCode':'US'}]
headers={'X-OPENFIGI-APIKEY':os.environ['OPENFIGI_API_KEY']} if os.environ.get('OPENFIGI_API_KEY') else {}
r=requests.post('https://api.openfigi.com/v3/mapping',headers=headers,json=jobs,timeout=30)
Path('tests/fixtures/figi_ids.json').write_text(json.dumps(redact({'status':r.status_code,'body':r.json(),'jobs':jobs}),indent=2))
print('identifier mapping',r.status_code,[(x.get('data') or [{}])[0].get('ticker') for x in r.json()])
for symbol in ['AAPL','QQQ','SPCX']:
 save('fmp_profile_'+symbol,'https://financialmodelingprep.com/stable/profile',params={'symbol':symbol,'apikey':os.environ['FMP_API_KEY']})
 time.sleep(.5)
save('alpaca_qqq','https://paper-api.alpaca.markets/v2/assets/QQQ',alpaca_headers())
save('bars_SPCX_2026-06-12_1Day','https://data.alpaca.markets/v2/stocks/bars',alpaca_headers(),dict(symbols='SPCX',timeframe='1Day',start='2026-06-12',end='2026-06-13',feed='sip',adjustment='raw',limit=10000))
