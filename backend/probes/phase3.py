exec(open('probes/datasets.py').read().split('windows=')[0])
subs=json.loads(Path('tests/fixtures/sec_submissions.json').read_text())['body']
for f in subs['filings']['files']:
 save('sec_archive_'+f['name'],'https://data.sec.gov/submissions/'+f['name'],{'User-Agent':os.environ['SEC_USER_AGENT']})
 time.sleep(.5)
save('finnhub_news','https://finnhub.io/api/v1/company-news',params={'symbol':'AAPL','from':'2026-11-10','to':'2026-11-11','token':os.environ['FINNHUB_API_KEY']})
