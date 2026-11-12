exec(open('probes/datasets.py').read().split('windows=')[0])
from datetime import UTC,datetime,timedelta
save('bars_AAPL_full_1Day','https://data.alpaca.markets/v2/stocks/bars',alpaca_headers(),dict(symbols='AAPL',timeframe='1Day',start='2016-01-04',end=(datetime.now(UTC)-timedelta(minutes=20)).isoformat(),feed='sip',adjustment='raw',limit=10000))
