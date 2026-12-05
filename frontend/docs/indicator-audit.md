# Indicator verification ledger

All 25 catalog indicators have been worked through. **Done** means:

- values match a second, independently written implementation of the published definition, candle by candle, on generated one-minute data (`frontend/tests/indicators.test.mjs`);
- the settings listed are stored in the database, validated, and run at their numeric limits;
- the indicator was drawn on stored AAPL candles in a test copy of the app, with no calculation or console errors.

**Done does not mean compared value by value with a live TradingView chart.** That has not been done for any indicator. Rows marked **Done, differs** have a stated difference in method from TradingView.

| # | Indicator | Status | Settings | Checked | Differences and limits |
|---|---|---|---|---|---|
| 1 | Simple Moving Average (`sma`) | Done | Length, source, offset, smoothing (SMA, SMA + Bollinger Bands, EMA, SMMA, WMA, VWMA), calculation timeframe, wait for close | Every source and smoothing type compared. | Default length is 20; TradingView uses 9. |
| 2 | Simple Moving Average of Highs (`sma-high`) | Done | Length, source, offset, direction coloring and colors, calculation timeframe | Values and per-candle colors compared. | No TradingView built-in; checked against the average definition. |
| 3 | Simple Moving Average of Lows (`sma-low`) | Done | Same as SMA of Highs | Values and per-candle colors compared. | No TradingView built-in; checked against the average definition. |
| 4 | 200-bar Simple Moving Average (`sma-200`) | Done | Same as SMA | Compared at length 200; drawn after loading enough history. | Blank until 200 candles are loaded. |
| 5 | Exponential Moving Average (`ema`) | Done | Length, source, offset, smoothing, calculation timeframe | Seeded with the first value, as Pine `ta.ema` documents. | Default length is 20; TradingView uses 9. |
| 6 | Volume Weighted Moving Average (`vwma`) | Done | Length, source, offset, calculation timeframe | Compared with SMA(source × volume) / SMA(volume). | Textbook definition; the TradingView help address tried returned another article. |
| 7 | Weighted Moving Average (`wma`) | Done | Length, source, offset, calculation timeframe | Linear weights compared. | None found. |
| 8 | Volume Weighted Average Price (`vwap`) | Done | Anchor (Session to Century, Earnings, Dividends, Splits), source, offset, hide on daily and above, three bands (standard deviation or percentage) with fills, calculation timeframe | VWAP and bands compared; event anchors tested with fixed dates. Earnings anchor applied in the dialog against stored AAPL dates. | Event dates come from one source each; earnings use SEC acceptance times. A period older than the loaded candles is incomplete and the chart says so. |
| 9 | Relative Strength Index (`rsi`) | Done | Length, source, three levels, smoothing, regular divergence with pivot and range settings, calculation timeframe | Wilder smoothing, flat-market case and divergence markers compared. | Smoothing is off by default. Hidden divergence is not offered. Divergence markers appear only after the right-hand pivot candles exist. |
| 10 | Moving Average Convergence Divergence (`macd`) | Done | Fast, slow and signal lengths, source, EMA or SMA for both, four histogram colors, zero line, calculation timeframe | All four average combinations and histogram colors compared. | None found. |
| 11 | Bollinger Bands (`bb`) | Done | Length, basis type, source, deviations, offset, fill, calculation timeframe | Population standard deviation compared for every basis type. | Textbook definition. |
| 12 | Stochastic Oscillator (`stoch`) | Done | %K length and smoothing, %D smoothing, three levels, fill, calculation timeframe | %K and %D compared for several settings. | %K smoothing defaults to 3. |
| 13 | Average Directional Index (`adx`) | Done | DI length, ADX smoothing, trend level, calculation timeframe | ADX, +DI and −DI compared with the `ta.dmi` definition. Changed to use true range without the first candle, as TradingView does. | None found. |
| 14 | Average True Range (`atr`) | Done | Length, smoothing (RMA, SMA, EMA, WMA), calculation timeframe | Every smoothing compared. | None found. |
| 15 | Volume (`volume`) | Done | Up and down colors, color by previous close, moving average with length and type, calculation timeframe | Values, colors and averages compared. Replaces the default volume overlay while shown. | Appearance changed: own colors and its own pane. |
| 16 | Volume Profile (`profile`) | Done, differs | Range (all loaded, visible, last N), rows by count or price, total / up-down / delta, value area %, width, placement, row, POC and value area toggles, colors | Row volumes compared; value area checked by hand example. | **Estimate:** built from chart candles, not lower-timeframe or trade data, so it will not match TradingView. No session or anchored profiles, no developing POC. |
| 17 | Fibonacci Retracement (`fib`) | Done, differs | Lookback, twelve levels (toggle and ratio each), reverse, extend left, price labels, colors per level | Levels and direction compared. | **Not TradingView Auto Fib:** it takes the highest high and lowest low of a lookback; there is no zig-zag with deviation and depth. |
| 18 | Fibonacci Reference Levels (`fibonacci-levels`) | Done | Lookback (0 = all loaded), twelve levels, reverse, price labels | Level prices compared. | No TradingView built-in. Level names show on the price scale only with price labels on. |
| 19 | Support / Resistance (`support-resistance`) | Done | Length, wicks or closes, show support, show resistance, price labels | Both bases compared. | No TradingView built-in; levels are the lookback low and high only. |
| 20 | On Balance Volume (`obv`) | Done | Smoothing with optional Bollinger Bands, calculation timeframe | Running total and smoothing compared. | The total starts at the first loaded candle, so its absolute level depends on loaded history. |
| 21 | Commodity Channel Index (`cci`) | Done | Length, source, constant, three levels, fill, smoothing, calculation timeframe | Mean-deviation formula compared. | Default source is typical price (hlc3). TradingView's help page lists Close as the default but describes the typical-price formula. |
| 22 | Money Flow Index (`mfi`) | Done | Length, three levels, fill, calculation timeframe | Money flow ratio compared. | None found. |
| 23 | Rate of Change (`roc`) | Done | Length, source, zero line, calculation timeframe | Compared. | Default length is 12; TradingView uses 9. |
| 24 | Donchian Channels (`donchian`) | Done | Length, offset, fill, calculation timeframe | Upper, lower and midline compared. | Textbook definition; the TradingView help address tried returned another article. |
| 25 | Supertrend (`supertrend`) | Done | ATR length, factor, calculation timeframe, trend fills | Bands and direction compared with the published Pine reference at two settings. | Drawn as separate up and down plots. |

## Applies to all

- Offset, where listed, shifts plots and keeps values pushed past the newest candle.
- Calculation timeframe uses larger candles built from the loaded chart candles, without lookahead. Long lengths need more history.
- Style (color, plot type, width, line style, scale value, decimals) and timeframe visibility are saved per browser. These were exercised by tests and spot checks in the app, not clicked through for every indicator.
- Most settings were verified by tests, not by hand in the dialog.
- Alerts, TradingView-style plot data tables and multi-symbol inputs are not part of these indicators.

## Sources

TradingView help pages for [SMA](https://www.tradingview.com/support/solutions/43000696841-simple-moving-average/), [EMA](https://www.tradingview.com/support/solutions/43000502589-moving-average-exponential/), [RSI](https://www.tradingview.com/support/solutions/43000502338-relative-strength-index-rsi/), [VWAP](https://www.tradingview.com/support/solutions/43000502018-volume-weighted-average-price-vwap/), [Volume Profile](https://www.tradingview.com/support/solutions/43000502040-volume-profile-indicators-basic-concepts/), [Supertrend](https://www.tradingview.com/support/solutions/43000634738-supertrend/), [DMI](https://www.tradingview.com/support/solutions/43000502250-directional-movement-dmi/), [MFI](https://www.tradingview.com/support/solutions/43000502348-money-flow-index-mfi/), [CCI](https://www.tradingview.com/support/solutions/43000502001-commodity-channel-index-cci/), [Stochastic](https://www.tradingview.com/support/solutions/43000502332-stochastic-stoch/), [ATR](https://www.tradingview.com/support/solutions/43000501823-average-true-range-atr/), [ROC](https://www.tradingview.com/support/solutions/43000502343-rate-of-change-roc/), [OBV](https://www.tradingview.com/support/solutions/43000502593-on-balance-volume-obv/), [calculation timeframes](https://www.tradingview.com/support/solutions/43000591555-timeframes-in-indicators/) and [Auto Fib](https://www.tradingview.com/support/solutions/43000585089-auto-fib-retracement/). The others rest on standard textbook definitions.
