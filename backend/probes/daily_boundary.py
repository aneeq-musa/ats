exec(open('probes/datasets.py').read().split('windows=')[0])
for label,start in [('midnight','2024-04-01T04:00:00Z'),('open','2024-04-01T13:30:00Z')]:
 body=save('daily_boundary_'+label,'https://data.alpaca.markets/v2/stocks/bars',alpaca_headers(),dict(symbols='AAPL',timeframe='1Day',start=start,end='2024-04-01T20:00:00Z',feed='sip',adjustment='raw',limit=10000))
 print(label,len(body.get('bars',{}).get('AAPL',[])))
