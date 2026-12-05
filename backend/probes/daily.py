exec(open('probes/datasets.py').read().split('windows=')[0])
save('bars_AAPL_full_1Day','https://data.alpaca.markets/v2/stocks/bars',alpaca_headers(),dict(symbols='AAPL',timeframe='1Day',start='2016-01-04',end='2026-11-11',feed='sip',adjustment='raw',limit=10000))
