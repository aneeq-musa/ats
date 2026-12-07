# Market workbench: layout decisions

An existing research tool, so the work is hierarchy and craft. No loader, WebGL or new
motion. The current tokens (graphite ramp, one blue accent, green and red for direction,
sans plus mono for numbers) stay.

## Reading order

1. What am I looking at, and what did it do: instrument, price, change, window stats.
2. The chart, with the selected candle's values beside it.
3. The evidence behind it: bar table and company news, side by side.
4. Provenance: data source details, last and quiet.

## Wireframe (wide)

```
| Name  TICKER                         347.57   [Build a strategy] |
| venue, stamp                         -2.19 (-0.63%)              |
| Open | High | Low | Range ---[##]--- | Volume | Up/Down/Flat     |

| timeframes                           indicators  | Data window   |
| indicator chips                                  | candle OHLCV  |
| price chart                                      | indicators    |
|                                                  | history       |

| Bar explorer                        | News | Related | Funds     |
| table                               | scrolling list             |

| Data source: provider, feed, coverage              Details v     |
```

Below 1100px the lower pair stacks. Below 980px the data window moves under the chart.
Expanding the chart hides the side column and returns the data window to the chart card.

## Rules

- One primary action per page, in the instrument header.
- A side column never sets the row height; it scrolls inside the main column's height.
- A value appears once. The header price is the last close.
