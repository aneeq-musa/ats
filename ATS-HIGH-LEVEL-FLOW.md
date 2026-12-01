# ATS: high-level component and data flow

This is a map of the current code, intended as a starting point for designing test cases. Arrows describe implemented paths, not a guarantee that a provider, job or data stream is currently working.

```mermaid
flowchart TB
    User["User / tester"]
    Dashboard["Research dashboard<br/>Charts, news, fundamentals,<br/>strategy and validation"]
    Clients["MCP client / CLI / Python SDK"]
    REST["REST API<br/>Authentication and access scopes"]
    MCP["MCP server<br/>Tool schemas and dispatcher"]
    Service["Shared ATS data service<br/>Resolve, validate, plan and return data<br/>with coverage, source and warnings"]

    User --> Dashboard
    User --> Clients
    Dashboard -->|"Server-side REST requests"| REST
    Clients -->|"MCP tools"| MCP
    Clients -->|"CLI / SDK"| Service
    MCP --> Service
    REST --> Service

    Registry["Instrument registry / resolver<br/>Identifiers, aliases and metadata"]
    DataCheck["Historical planner and coverage check<br/>Trading sessions, missing ranges,<br/>feed identity and adjustment"]
    Jobs["Postgres job queue<br/>Deduplication and priorities"]
    Worker["Worker pools and scheduler<br/>Hydration, refresh, retries,<br/>gap repair and reconciliation"]
    DB[("Postgres<br/>Registry, coverage, jobs,<br/>content and provider controls")]
    Files[("Parquet bar files<br/>Read through DuckDB")]

    Service -->|"Resolve ticker; enrich if unknown"| Registry
    Registry <--> DB
    Service -->|"Historical data requested"| DataCheck
    DataCheck -->|"Read stored bars and coverage"| Files
    DataCheck <--> DB
    DataCheck -->|"Missing data: bounded fetch or queue"| Jobs
    Service -->|"First resolved mention: may queue hydration"| Jobs
    Service -->|"Read news / fundamentals;<br/>queue missing content"| DB
    Service -->|"Content or hydration request"| Jobs
    Jobs --> Worker
    Worker -->|"Record results, coverage and job state"| DB
    Worker -->|"Write historical bars"| Files
    Worker -->|"Scheduled work for configured universe"| Jobs

    Controls["Provider adapters and HTTP transport<br/>Credentials, rate reservations, quotas,<br/>retries and circuit breaker"]
    Alpaca["Alpaca<br/>Historical bars and ticks, news,<br/>corporate actions, reference"]
    Others["Other providers<br/>SEC EDGAR, OpenFIGI, FMP,<br/>Finnhub, Marketaux, Tiingo"]
    Registry -->|"Reference enrichment"| Controls
    DataCheck -->|"Eligible synchronous fetch"| Controls
    Worker --> Controls
    Controls <--> DB
    Controls <--> Alpaca
    Controls <--> Others

    Stream["Alpaca IEX WebSocket<br/>Live trades and quotes"]
    Gateway["Single live gateway<br/>Subscriptions, reconnects,<br/>provisional 1-minute bars"]
    Live["Live event delivery<br/>Postgres event bridge / SSE / SDK"]
    Service -->|"Subscribe / renewable lease"| Gateway
    Stream <--> Gateway
    Gateway --> Live
    Live -->|"Streaming consumers"| Clients
    Gateway -->|"Finalized provisional bars: IEX"| Files
    Gateway -->|"Disconnect gap jobs"| Jobs
    Worker -->|"Same-feed historical reconciliation"| Files
```

- **New ticker:** ATS first searches the registry. If it cannot resolve the symbol, its enrichment path queries reference providers; a successful first resolution may queue background hydration. Adding a ticker to the dashboard does not itself add it to the scheduler's configured universe.
- **Historical vs live:** Historical requests commonly use Alpaca SIP; the live gateway uses IEX and keeps its feed identity separate. The dashboard currently presents historical chart windows; the separate live stream should not be assumed to update those charts automatically.
- **Reliability:** Jobs can be pending, incomplete or failed, and provider access depends on credentials, entitlements and configured limits. Check returned coverage and provenance rather than treating a successful API response as proof of complete data.
