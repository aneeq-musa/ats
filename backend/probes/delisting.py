exec(open('probes/datasets.py').read().split('windows=')[0])
ua={'User-Agent':os.environ['SEC_USER_AGENT']}
subs=save('sec_bbby_submissions','https://data.sec.gov/submissions/CIK0000886158.json',ua)
all_rows=[subs.get('filings',{}).get('recent',{})]
for file in subs.get('filings',{}).get('files',[]):
 if file['filingFrom']<='2023-04-25'<=file['filingTo']:
  all_rows.append(save('sec_bbby_archive','https://data.sec.gov/submissions/'+file['name'],ua))
for arrays in all_rows:
 for i,accn in enumerate(arrays.get('accessionNumber',[])):
  if accn=='0001193125-23-115523':
   row={k:v[i] for k,v in arrays.items() if isinstance(v,list)}
   Path('tests/fixtures/sec_bbby_delisting_index.json').write_text(json.dumps(row,indent=2));print('delisting accepted',row['acceptanceDateTime'])
r=http('GET','https://www.sec.gov/Archives/edgar/data/886158/000119312523115523/d89202d8k.htm',headers=ua,timeout=30,retries=0)
print('primary filing',r.status_code)
if r.status_code==200: Path('tests/fixtures/sec_bbby_delisting.html').write_text(r.text)
