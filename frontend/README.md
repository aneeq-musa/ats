# ATS research terminal

A local Next.js App Router interface for the ATS Python data foundation. The terminal starts on AAPL and supports other US equities and ETFs that the backend can resolve. The session date, instrument, start time, and interval travel in the URL.

## Start the terminal

From the repository root, run `docker compose up --build -d` and open [the workbench](http://127.0.0.1:3000). Set `ATS_UI_PORT` if port 3000 is occupied. Compose passes the consumer key only to the Next.js server and publishes the terminal on loopback. Keep the terminal within the existing personal development environment and provider licence boundaries.

For React development with hot reload in Docker, start the development frontend from the repository root:

```sh
docker compose -f docker-compose.yml -f docker-compose.dev.yml up --build -d app worker frontend
```

Open the same URL at [127.0.0.1:3000](http://127.0.0.1:3000). The development container mounts `app`, `components`, `lib`, and `modules` so source edits appear automatically. Rerun the command after editing dependencies or Next.js configuration.

For frontend development directly on your machine, start the Python services with `docker compose up --build -d app worker` at the repository root. If the Docker frontend is running on port 3000, stop it with `docker compose stop frontend`. With Node 22.13 or later, run these commands from `frontend/`:

```sh
npm ci
ATS_API_KEY="$(grep '^ATS_API_KEY=' ../.env | cut -d= -f2-)" npm run dev
```

The server reads `ATS_API_KEY` and accepts `ATS_API_URL`, defaulting to the Python API at port 8000 on loopback.

## Price and volume data

| Interval | Backend request | Chart window |
| --- | --- | --- |
| 2s | Historical SIP trades, grouped by two-second event-time buckets | One minute from the selected time |
| 1m | Raw regular-session SIP minute bars | One hour or the full trading session |
| 2m, 5m, 15m, 30m, 1h | OHLCV aggregation of the same minute bars, aligned to the session open | One hour or the full trading session |
| 1d, 1w, 1M | Raw daily prices grouped by trading week or calendar month | Initial range ending on the selected date |

Use the **Timeframe** row to change candle size. Drag toward the left edge or use **Pan earlier** to load older candles. Two-second history loads one minute of real trades at a time, using the previous session’s last available minute when crossing the open. Weekly and monthly candles on legacy links with explicit dates retain the selected range's boundary candles. Prices use the raw feed, including historical splits.

Scroll over a candle to zoom around it, drag to pan, or use the buttons below the chart. The chart opens on the latest 150 candles. **Fit range** shows all loaded bars. The price, volume, trend counts and table follow the visible bars. Double-click a weekly or monthly candle to see its daily bars, then double-click a day to inspect the full minute session. Keyboard users can focus the plot, select a candle with the arrows and press Enter. Browser Back returns to the previous range.

The initial window starts at 09:30 Eastern time on the most recent weekday whose opening hour should be available. Existing chart links can specify a historical date and session. Holidays and vendor gaps can produce empty windows. Morning sessions before 11:00 ET default to the preceding weekday. The refresh control re-reads the selected window.

Open and close prices follow event order. Volume is summed. Empty intervals remain gaps. The table marks partial aggregates with an asterisk. Two-second candles use all returned trade prints, while vendor minute bars follow the vendor’s eligibility rules. The server reads signed exports of up to 5,000 trades per page and retains the vendor continuation token. A 12-page request bound marks truncated tick results as partial. Price change compares the last close with the first open in the displayed window. All charts display historical observations. Live IEX streaming remains available separately from the Python service.

Expand source details for the feed, original fetch time, quality grade, and fallback attribution. The chart surfaces coverage and backend warnings. Company context loads the latest available company headlines, related stories, and fundamentals with the page. Each section retains its own sources and coverage. Pine and visual rules evaluate the selected research window. Candles loaded by scrolling add chart context.

## Pine scripts and indicators

Open **Strategy builder** and paste a Pine v5 or v6 script into the editor. Select **Run on chart** to add its plots. **Load example** inserts a moving-average crossover strategy. The backtest report links simulated fills to their chart candles and plots mark-to-market P&L per unit alongside a one-unit buy-and-hold benchmark. It assumes one unit per position, zero trading costs, and market fills at the next observed candle open by default. **Save script** stores the source in this browser so you can reopen it against another window.

The Pine interpreter supports common calculations, plots, and market entries and closes. The editor reports unsupported syntax with a line number. **Visual rules** opens the rule builder used in the workflow below.

Use **Indicators** on either chart to select studies. Open settings from a selected indicator’s chip to change **Inputs**, **Style**, or **Visibility**. The chart applies changes when you click **Apply**. Preferences are saved per browser and shared between the Market Workbench and Strategy Builder. **Reset defaults** restores the catalog settings after you apply it.

## Documentation

- [How indicators work](../docs/indicators.md): data flow, calculations, settings, adding and upgrading.
- [Formulas and chart rendering](docs/formulas-and-rendering.md): the formula functions and the frontend code behind them.
- [Indicator verification ledger](docs/indicator-audit.md): what has been checked and where each indicator differs from TradingView.

## Try the visual-rule workflow

1. In the workbench, click **+** beside Instruments, enter a ticker and open it. New tickers stay in this browser’s sidebar. Hover, tap or use the arrow keys on the focused chart to inspect a candle and its indicator values in the **Data Window**.
2. Choose **Build a strategy** and switch to **Visual rules**, or [open the SPY dip-bounce example](http://127.0.0.1:3000/strategy?symbol=SPY&date=2024-04-01&time=09%3A30&interval=5m&idea=bounce). The example uses five-minute candles starting at 09:30 ET on April 1, 2024. A falling candle followed by a lower low and a recovery above the previous close triggers a simulated buy at the next open.
3. Compare the **Passed**, **Failed** and **Insufficient data** examples. Each gives the reason. **Locate on chart** opens the exact candle in a new tab so you can keep editing the draft. Change the volume filter or exit settings to see the evidence update. Select **Save version**, then **Test this version**.
4. In Validation, select a later weekday, test length, round-trip cost and minimum trade count. **Run comparison** shows individual simulated trades, average returns and coverage for each date. Compare the strategy against buying every eligible candle under the same exit rules. Costs are charged once per round trip. Results describe the selected intraday windows.
5. Use **Save review** to keep the test dates, criteria, summary and your decision with the exact version. Saved instruments, strategies and reviews are local to this browser and origin.

### When prices are missing

For missing minute or daily history, the workbench requests a background fill. When the backend returns job IDs, the terminal polls their status, shows queued, running or failed jobs, and refreshes the chart when they finish. Existing bars remain visible during a partial fill. An unresolved ticker, an empty session and a failed data request have their own messages. Two-second trade requests use the historical tick provider directly.

## Research modules

| Module | Route | Responsibility |
| --- | --- | --- |
| Market workbench | `/` | Price chart, OHLCV table, window summary, provenance, company context |
| Strategy builder | `/strategy` | Apply Pine plots and backtest Pine market-order strategies, or build visual rules and inspect historical matches. Save scripts and rule versions in browser storage. |
| Validation | `/validation` | Apply a saved version to one, three, five, ten or twenty later weekdays using the original symbol, time and interval. Compare average net return per trade against the same exit rules applied to every eligible bar. |

Both optional sections can be detached. Set `ATS_RESEARCH_MODULES` to `strategy`, `validation`, or an empty value when starting the frontend. The default enables both. Disabled routes return 404 and disappear from navigation. Versions are scoped to the browser and origin. Validation can use existing versions with the builder disabled.

In **Visual rules**, select **Create a custom idea**, add conditions, name the idea and save a version. Saved custom ideas appear in the Trading idea menu on this browser. Each condition compares a price on the signal candle with a price on the previous candle. The optional volume filter must also pass. Choose the next open or require an additional up candle and buy at the following open. Set a maximum hold of 1–30 bars and enable a stop, target, both or neither.

Validation uses consecutive complete candles through the configured holding horizon. A gap through an exit level fills at the opening price. If both exit levels are reached inside one candle, the stop takes precedence. **Where the signals went** shows missing data, price rejections, volume rejections and confirmation failures. Expand **Inspect signal decisions** for timestamped examples. The baseline buys every eligible entry at the same offset with identical exits and round-trip costs. Each signal is an independent trade and holdings can overlap. **Download validation JSON** includes the rule version, test parameters, daily evidence, trades and summary for programmatic analysis.


## Code boundaries and verification

- `app/` contains page routes and the bounded chart and context read endpoints.
- `lib/client.ts` handles server-side authenticated calls to the existing REST operations. MCP and REST share the Python dispatcher.
- `lib/foundation.ts` normalizes historical rows, follows pagination, and preserves coverage. `lib/aggregate.ts` implements intraday OHLCV bucketing.
- `modules/` contains the research screens and navigation registry. `lib/research/` contains the shared rule evaluator and browser version store.
- `components/` supplies the shared workspace, instrument lookup and research-window controls.

Run `npm test`, `npm run typecheck`, and `npm run build` in this directory. To exercise both MCP transports against Compose, see the [backend guide](../backend/README.md).
