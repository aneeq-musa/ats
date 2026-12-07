"""Verify a private-company reference from an existing SEC provider, not model memory."""
exec(open('probes/datasets.py').read().split('windows=')[0])
from html.parser import HTMLParser
ua={'User-Agent':os.environ['SEC_USER_AGENT']}
subs=save('sec_nextcure_submissions','https://data.sec.gov/submissions/CIK0001661059.json',ua)
recent=subs['filings']['recent']
for i,form in enumerate(recent['form']):
 if form=='8-K' and recent['filingDate'][i]=='2026-11-10':
  accn=recent['accessionNumber'][i];doc=recent['primaryDocument'][i]
  base='https://www.sec.gov/Archives/edgar/data/1661059/'+accn.replace('-','')+'/'
  r=http('GET',base+doc,headers=ua,timeout=30,retries=0)
  Path('tests/fixtures/sec_private_reference_8k.html').write_text(r.text)
  print('8K',r.status_code,accn,recent['acceptanceDateTime'][i])
  import re
  links=re.findall(r'href="([^"]+)"',r.text,re.I)
  print('filing links',[u for u in links if u.endswith(('.htm','.html'))])
