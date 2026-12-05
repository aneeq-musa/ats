exec(open('probes/datasets.py').read().split('windows=')[0])
for label,a,b in [('iso_offset','2026-11-10T00:00:00+00:00','2026-11-11T00:00:00+00:00'),('space_utc','2026-11-10T00:00:00','2026-11-11T00:00:00')]:
 body=save('marketaux_window_'+label,'https://api.marketaux.com/v1/news/all',params={'symbols':'AAPL','limit':3,'api_token':os.environ['MARKETAUX_TOKEN'],'published_after':a,'published_before':b})
 print(label,body.get('error',{}),flush=True)
 time.sleep(2)
