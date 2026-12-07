"""Free, bounded real-response recordings for adapter contracts and golden events."""
import json,os,sys,time
from pathlib import Path
sys.path.insert(0,str(Path('phase0').resolve()))
from run import load_dotenv
from common import http,alpaca_headers,redact
load_dotenv(Path('phase0/.env'))
root=Path('tests/fixtures'); root.mkdir(exist_ok=True)
def save(name,url,headers=None,params=None):
 r=http('GET',url,headers=headers,params=params,retries=0,timeout=60)
 try: body=r.json()
 except ValueError: body={'non_json':True}
 (root/f'{name}.json').write_text(json.dumps(redact({'status':r.status_code,'body':body,'fetched_at':__import__('datetime').datetime.now(__import__('datetime').UTC).isoformat()}),indent=2))
 print(name,r.status_code,flush=True)
 return body
windows=[('AAPL','2020-08-27','2020-09-02','1Day'),('GE','2021-07-28','2021-08-04','1Day'),('COST','2023-12-22','2023-12-29','1Day'),('META','2022-06-06','2022-06-11','1Day'),('GE','2022-12-28','2023-01-06','1Day'),('GEHC','2022-12-27','2023-01-06','1Day'),('BBBY','2023-04-24','2023-05-10','1Day'),('SPY','2020-03-09T13:30:00Z','2020-03-09T20:00:00Z','1Min'),('AAPL','2024-04-01T13:30:00Z','2024-04-01T14:31:00Z','1Min'),('SPY','2025-01-02','2025-01-08','1Day')]
for symbol,start,end,tf in windows:
 save(f'bars_{symbol}_{start[:10]}_{tf}','https://data.alpaca.markets/v2/stocks/bars',alpaca_headers(),dict(symbols=symbol,timeframe=tf,start=start,end=end,feed='sip',adjustment='raw',limit=10000))
for symbol,start,end in [('AAPL','2020-08-01','2020-09-15'),('GE','2021-07-01','2021-08-10'),('COST','2023-12-01','2024-01-15'),('GE','2022-12-01','2023-01-10'),('META','2022-06-01','2022-06-15'),('SPY','2025-01-01','2025-12-31')]:
 save(f'actions_{symbol}_{start}','https://data.alpaca.markets/v1/corporate-actions',alpaca_headers(),dict(symbols=symbol,start=start,end=end,limit=1000))
save('news_aapl','https://data.alpaca.markets/v1beta1/news',alpaca_headers(),dict(symbols='AAPL',start='2026-11-01',end='2026-11-11',limit=3,include_content='false'))
ua={'User-Agent':os.environ['SEC_USER_AGENT']}
for name,url in [('sec_submissions','https://data.sec.gov/submissions/CIK0000320193.json'),('sec_companyfacts','https://data.sec.gov/api/xbrl/companyfacts/CIK0000320193.json')]:
 save(name,url,ua);time.sleep(.5)
save('finnhub_earnings','https://finnhub.io/api/v1/stock/earnings',params={'symbol':'AAPL','token':os.environ['FINNHUB_API_KEY']})
save('finnhub_calendar','https://finnhub.io/api/v1/calendar/earnings',params={'symbol':'AAPL','from':'2026-11-01','to':'2026-12-01','token':os.environ['FINNHUB_API_KEY']})
save('marketaux_news','https://api.marketaux.com/v1/news/all',params={'symbols':'AAPL','limit':3,'api_token':os.environ['MARKETAUX_TOKEN']})
save('tiingo_daily','https://api.tiingo.com/tiingo/daily/aapl/prices',headers={'Authorization':'Token '+os.environ['TIINGO_TOKEN']},params={'startDate':'2026-11-05','endDate':'2026-11-06'})
