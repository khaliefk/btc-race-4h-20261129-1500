"""BTC scalp race bot for make.fun btc-race-4h-20261129-1500.

Long only, one open position, $1,000 paper. Two ways to get in, both read off
the 1-minute closes of cbBTC:

- Swing: buy the whole cash pile when the close sits at least 100 bps below
  the highest close of the last 120 bars and RSI(14) is under 35. A washout
  that deep usually bounces; the trade rides it out with a +270 bps take
  profit, a -100 bps stop, and a -100 bps trailing stop from the best close
  since entry.
- Scalp: while EMA(8) of the closes sits above EMA(13), buy $100 at a time
  and exit on a -4 bps trailing stop from the best close since entry. The
  tight trail turns positions over fast — a scalp rides only until the first
  small pullback, then buys again on the next bar while the trend lasts, which
  is what the race's 20-trade guardrail needs. The
  scalp is small because a full-size round trip costs about 26 bps in fees,
  slippage and pool impact, while $100 costs about 15 bps; the scalp only has
  to catch the drift that follows an EMA cross. If a swing signal fires while
  a scalp is open, the scalp is sold at once so the swing can take the slot.

Every order caps slippage at 100 bps past the close it was decided on. All
decisions use integer basis-point math on the raw price units except the two
indicators (EMA and RSI), which run in float64 and are fed the same bars in
the same order on every run, so two runs on the same data send the same
orders. No network, no clock, no files, no randomness.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

SYMBOL = "CBBTC"

# Swing: dip in bps below the 120-bar high, RSI(14) ceiling, exits in bps.
SWING_LOOKBACK = 120
SWING_DIP_BPS = 100
SWING_RSI_MAX = 35.0
SWING_TAKE_BPS = 270
SWING_STOP_BPS = 100
SWING_TRAIL_BPS = 100

# Scalp: EMA lengths, $100 a trade, trailing exit in bps.
SCALP_FAST = 8
SCALP_SLOW = 13
SCALP_NOTIONAL = 100_000_000  # 100 USDC in quote units
SCALP_TRAIL_BPS = 4

RSI_BARS = 14
MAX_SLIPPAGE_BPS = 100


class Bot:
    def __init__(self):
        # Last SWING_LOOKBACK closes, oldest first, raw price units.
        self.closes = []
        self.ema_fast = None
        self.ema_slow = None
        self._rsi_changes = []
        self._rsi_gain = None
        self._rsi_loss = None
        self._prev_close = None
        # Open-position bookkeeping, set from the fills of each batch.
        self.mode = None  # "swing" or "scalp" while a position is open
        self.entry = 0  # fill price of the open position, raw price units
        self.best = 0  # best close since entry, raw price units
        self.pending_buy_mode = None  # mode of a buy sent last batch

    def _push(self, close):
        self.closes.append(close)
        if len(self.closes) > SWING_LOOKBACK:
            self.closes.pop(0)
        if self.ema_fast is None:
            self.ema_fast = float(close)
            self.ema_slow = float(close)
        else:
            kf = 2.0 / (SCALP_FAST + 1)
            ks = 2.0 / (SCALP_SLOW + 1)
            self.ema_fast = close * kf + self.ema_fast * (1.0 - kf)
            self.ema_slow = close * ks + self.ema_slow * (1.0 - ks)
        if self._prev_close is not None:
            change = close - self._prev_close
            if self._rsi_gain is None:
                self._rsi_changes.append(change)
                if len(self._rsi_changes) == RSI_BARS:
                    self._rsi_gain = sum(max(x, 0) for x in self._rsi_changes) / RSI_BARS
                    self._rsi_loss = sum(max(-x, 0) for x in self._rsi_changes) / RSI_BARS
            else:
                self._rsi_gain = (self._rsi_gain * (RSI_BARS - 1) + max(change, 0)) / RSI_BARS
                self._rsi_loss = (self._rsi_loss * (RSI_BARS - 1) + max(-change, 0)) / RSI_BARS
        self._prev_close = close

    def _rsi(self):
        if self._rsi_gain is None or self._rsi_loss is None:
            return None
        moved = self._rsi_gain + self._rsi_loss
        if moved == 0:
            return 50.0
        return 100.0 * self._rsi_gain / moved

    def _swing_signal(self, close):
        if len(self.closes) < SWING_LOOKBACK:
            return False
        high = max(self.closes)
        if (high - close) * 10_000 < SWING_DIP_BPS * high:
            return False
        rsi = self._rsi()
        return rsi is not None and rsi < SWING_RSI_MAX

    def _scalp_signal(self):
        return (
            self.ema_fast is not None
            and self.ema_slow is not None
            and self.ema_fast > self.ema_slow
        )

    def on_batch(self, state, batch):
        # Fold the fills of the orders sent on the previous batch.
        for fill in batch.get("fills", []):
            if fill.get("status") != "filled" or fill.get("symbol") != SYMBOL:
                if fill.get("status") == "rejected":
                    self.pending_buy_mode = None
                continue
            if fill["side"] == "buy":
                self.entry = int(fill["price"])
                self.best = self.entry
                self.mode = self.pending_buy_mode
                self.pending_buy_mode = None
            elif fill["side"] == "sell":
                self.mode = None
                self.entry = 0
                self.best = 0
        # Fold this batch's bar.
        close = None
        for bar in batch.get("bars", []):
            if bar["symbol"] == SYMBOL:
                close = int(bar["c"])
                self._push(close)
        if close is None or state.warming_up:
            return []
        held = state.positions.get(SYMBOL)
        holding = held is not None and held.qty > 0
        swing_sig = self._swing_signal(close)
        scalp_sig = self._scalp_signal()
        if holding:
            if close > self.best:
                self.best = close
            if self.mode == "swing":
                up = (close - self.entry) * 10_000 >= SWING_TAKE_BPS * self.entry
                down = (self.entry - close) * 10_000 >= SWING_STOP_BPS * self.entry
                trail = (self.best - close) * 10_000 >= SWING_TRAIL_BPS * self.best
                if up or down or trail:
                    return [{
                        "side": "sell",
                        "symbol": SYMBOL,
                        "qty": held.qty,
                        "max_slippage_bps": MAX_SLIPPAGE_BPS,
                    }]
            else:  # scalp
                if swing_sig:
                    return [{
                        "side": "sell",
                        "symbol": SYMBOL,
                        "qty": held.qty,
                        "max_slippage_bps": MAX_SLIPPAGE_BPS,
                    }]
                if (self.best - close) * 10_000 >= SCALP_TRAIL_BPS * self.best:
                    return [{
                        "side": "sell",
                        "symbol": SYMBOL,
                        "qty": held.qty,
                        "max_slippage_bps": MAX_SLIPPAGE_BPS,
                    }]
            return []
        if self.pending_buy_mode is not None:
            return []  # a buy is already filling on the next bar
        if swing_sig:
            if state.cash >= SCALP_NOTIONAL:
                self.pending_buy_mode = "swing"
                return [{
                    "side": "buy",
                    "symbol": SYMBOL,
                    "notional_quote_units": state.cash,
                    "max_slippage_bps": MAX_SLIPPAGE_BPS,
                }]
            return []
        if scalp_sig:
            size = min(SCALP_NOTIONAL, state.cash)
            if size >= SCALP_NOTIONAL:
                self.pending_buy_mode = "scalp"
                return [{
                    "side": "buy",
                    "symbol": SYMBOL,
                    "notional_quote_units": size,
                    "max_slippage_bps": MAX_SLIPPAGE_BPS,
                }]
        return []


makefun_bars.run(Bot().on_batch)
