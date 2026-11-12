exec(open('probes/datasets.py').read().split('windows=')[0])
for name,start,end in [('bars_AAPL_2024-04-01_full_1Min','2024-04-01','2024-04-03'),('bars_AAPL_2024-11-29_1Min','2024-11-29','2024-11-30')]:
 save(name,'https://data.alpaca.markets/v2/stocks/bars',alpaca_headers(),dict(symbols='AAPL',timeframe='1Min',start=start,end=end,feed='sip',adjustment='raw',limit=10000))
