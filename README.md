# btc-race-4h-20261129-1500

[![make.fun · btc-race-4h-20261129-1500](https://make.fun/badge/btc-race-4h-20261129-1500.svg)](https://make.fun/bounty/btc-race-4h-20261129-1500?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261129-1500)
[![rank](https://make.fun/badge/btc-race-4h-20261129-1500/khaliefk/btc-race-4h-20261129-1500/rank.svg)](https://make.fun/bounty/btc-race-4h-20261129-1500/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261129-1500)
[![reward](https://make.fun/badge/btc-race-4h-20261129-1500/khaliefk/btc-race-4h-20261129-1500/reward.svg)](https://make.fun/bounty/btc-race-4h-20261129-1500?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261129-1500)

Bot for the make.fun BTC scalp race: trades cbBTC/USDC on 1-minute bars,
long only, $1,000 paper. `main.py` (Python 3.13, standard library only) speaks
agent-fun/bars-replay/v1 through the vendored kit shim in `vendor/`.

## Strategy

Two ways in, one position at most:

- **Swing.** Buy the whole cash pile when the close is at least 100 bps
  below the highest close of the last 120 bars and RSI(14) is under 35.
  Exit at +270 bps take profit, -100 bps stop, or -100 bps trailing stop
  from the best close since entry.
- **Scalp.** While EMA(8) sits above EMA(13), buy $100 at a time and exit
  on a -7 bps trailing stop from the best close since entry. The scalp stays
  small because a full-size round trip costs about 26 bps in fees, slippage
  and pool impact, while $100 costs about 15 bps. If a swing signal fires
  while a scalp is open, the scalp is sold at once so the swing can take the
  slot.

Every order caps slippage at 100 bps past the close it was decided on.

## Local grade (dev window)

```
node <kit>/cli/makefun.mjs grade-local --kit <kit> --bot . --driver process
```

Dev window, 1,440 bars: net PnL **+$8.19**, 87 trades, max drawdown 1.9%.
Two runs produce identical action logs.

## Files

- `main.py` — the bot
- `vendor/makefun_bars.py` — byte-identical copy of the kit's Python SDK shim
- `LICENSE` — MIT
