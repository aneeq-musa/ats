exec(open('probes/datasets.py').read().split('windows=')[0])
for kind in ('trades','quotes'):
 save('alpaca_'+kind,'https://data.alpaca.markets/v2/stocks/AAPL/'+kind,alpaca_headers(),dict(start='2024-04-01T13:30:00Z',end='2024-04-01T13:30:01Z',feed='sip',limit=2))
save('alpaca_quote_latest','https://data.alpaca.markets/v2/stocks/AAPL/quotes/latest',alpaca_headers(),dict(feed='iex'))
