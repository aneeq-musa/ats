exec(open('probes/datasets.py').read().split('windows=')[0])
from html.parser import HTMLParser
from datetime import UTC,datetime,timedelta
url='https://www.sec.gov/Archives/edgar/data/1661059/000110465926125188/nxtc-ex99d1.htm'
r=http('GET',url,headers={'User-Agent':os.environ['SEC_USER_AGENT']},timeout=30,retries=0)
print('private-reference exhibit',r.status_code)
if r.status_code!=200: raise SystemExit(1)
Path('tests/fixtures/sec_private_reference_exhibit.html').write_text(r.text)
class Text(HTMLParser):
 def __init__(self):super().__init__();self.parts=[]
 def handle_data(self,s):self.parts.append(s)
p=Text();p.feed(r.text);text=' '.join(' '.join(p.parts).split())
needle='Avere Therapeutics, Inc., a privately held'
assert needle in text and 'December 9, 2026' in text
registry=json.loads(Path('tests/fixtures/sec_tickers.json').read_text())['body']['data']
import re
assert not any(re.search(r'\bavere\b',row[1],re.I) for row in registry)
now=datetime.now(UTC)
entry={'name':'Avere Therapeutics, Inc.','aliases':['Avere','Avere Therapeutics'],
 'source':'sec_edgar','source_ref':url,'filing_acceptance':'2026-11-10T21:15:23+00:00',
 'verified_at':now.isoformat(),'valid_until':(now+timedelta(days=1)).isoformat(),
 'evidence':'SEC exhibit describes Avere as privately held; merger vote is scheduled for 2026-12-09; no Avere entry in the current SEC ticker registry.'}
Path('config/private_registry.json').write_text(json.dumps({'entries':[entry]},indent=2))
print('Verified private reference saved; no ticker assigned.')
