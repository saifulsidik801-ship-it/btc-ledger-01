#!/usr/bin/env python3
"""BTC Ledger bot — patient breakout rider with take-profit.

Strategy (see STRATEGY.md for the full write-up):
  * Trade only ETH / SOL / RAY quoted in BTC, 15-minute candles, 288 steps.
  * Stay flat through the chop. Enter 100% of holdings when a close breaks
    above the prior 96-step range high by 0.8% (and above the 96-step SMA,
    which must itself be rising).
  * Exit on a 2% trailing stop below the peak, on a close below the 96-step
    SMA, or on a +7.5% take-profit from the fill price.
  * One position at a time in practice (a 100% buy takes all the cash);
    8-step cooldown after an exit; no new entries in the last 8 steps.

The bot mirrors its own ledger exactly (integer pBTC, 0.3% fee, fills at the
next candle's open), so its buy sizing always matches what the engine will
accept. No randomness, no network, standard library only.
"""
import json
import sys

STEP_MS = 15 * 60 * 1000
PBTC = 10 ** 12
FEE_NUM = 9970
FEE_DEN = 10000
TOTAL_STEPS = 288

RANGE_H = 96          # breakout range length (closes)
BREAKOUT_BPS = 0.8    # close must clear the prior range high by this %
SMA_LONG = 96         # slow SMA length (closes)
SMA_RISE_LOOKBACK = 24
TRAIL_PCT = 2.0       # trailing stop below the peak, %
TAKE_PROFIT_PCT = 7.5  # take-profit above the fill price, %
COOLDOWN = 8          # steps to wait after an exit before re-entering
NO_NEW_LAST = 8       # no new entries in the last N steps

# Tuned on the Dec 1-4 practice window: breakout 0.8% / trail 2.0% / TP 7.5%.
# Scout entries and dip-scalping were measured and rejected (see STRATEGY.md).


def after_fee(x):
    return (x * FEE_NUM) // FEE_DEN


class Bot:
    def __init__(self):
        self.hist = {}        # asset -> list of closes (ints)
        self.latest = {}      # asset -> latest close
        self.held = {}        # asset -> bool
        self.pending = {}     # asset -> (side, amount, t)
        self.entry = {}       # asset -> fill open at entry
        self.peak = {}        # asset -> max close since entry
        self.cool_until = {}  # asset -> step
        self.btc = PBTC       # mirror BTC balance
        self.qty = {}         # asset -> quantity (1e-12 units)
        self.t0 = None
        self.step = -1

    # -- ledger mirror -----------------------------------------------------
    def equity(self):
        e = self.btc
        for a, q in self.qty.items():
            if q > 0:
                e += (q * self.latest[a]) // PBTC
        return e

    def cash_avail(self):
        waiting = sum(amt for (side, amt, _t) in self.pending.values()
                      if side == "buy")
        return self.btc - waiting

    def observe(self, cd):
        a, t = cd["asset"], int(cd["t"])
        if self.t0 is None:
            self.t0 = t
        self.step = (t - self.t0) // STEP_MS
        c = int(cd["close"])
        self.hist.setdefault(a, []).append(c)
        self.latest[a] = c
        pend = self.pending.get(a)
        if pend is not None:
            side, amt, pt = pend
            if t == pt + STEP_MS:
                o = int(cd["open"])
                if side == "buy":
                    q = (after_fee(amt) * PBTC) // o
                    if q > 0:
                        self.btc -= amt
                        self.qty[a] = self.qty.get(a, 0) + q
                        if not self.held.get(a):
                            self.held[a] = True
                            self.entry[a] = o
                            self.peak[a] = o
                else:
                    gross = (amt * o) // PBTC
                    self.btc += after_fee(gross)
                    self.qty[a] = self.qty.get(a, 0) - amt
                    if self.qty.get(a, 0) <= 0:
                        self.qty[a] = 0
                        self.held[a] = False
            self.pending.pop(a, None)
        if self.held.get(a) and c > self.peak.get(a, 0):
            self.peak[a] = c

    # -- indicators ---------------------------------------------------------
    def sma(self, a, n):
        h = self.hist.get(a, [])
        if len(h) < n:
            return None
        return sum(h[-n:]) / n

    # -- decisions -----------------------------------------------------------
    def decide(self, cd):
        self.observe(cd)
        a = cd["asset"]
        t, o, c = int(cd["t"]), int(cd["open"]), int(cd["close"])
        h = self.hist[a]
        n = len(h)
        sma_l = self.sma(a, SMA_LONG)

        # ---- exits ----
        if self.held.get(a):
            if c < self.peak[a] * (1 - TRAIL_PCT / 100.0):
                return self._sell(a, t)
            if sma_l is not None and c < sma_l:
                return self._sell(a, t)
            if c > self.entry[a] * (1 + TAKE_PROFIT_PCT / 100.0):
                return self._sell(a, t)
            return {"action": "hold"}

        # ---- entries ----
        if self.step >= TOTAL_STEPS - NO_NEW_LAST:
            return {"action": "hold"}
        if self.step < self.cool_until.get(a, -1):
            return {"action": "hold"}
        n_pos = sum(1 for v in self.held.values() if v) + sum(
            1 for (s, _amt, _t) in self.pending.values() if s == "buy")
        if n_pos >= 3:
            return {"action": "hold"}
        # trend gate: price above the slow SMA and the slow SMA rising.
        # Skipped while history is shorter than the SMA.
        if sma_l is not None:
            rising = True
            if len(h) >= SMA_LONG + SMA_RISE_LOOKBACK:
                prev = sum(h[-SMA_LONG - SMA_RISE_LOOKBACK:-SMA_RISE_LOOKBACK]) / SMA_LONG
                rising = sma_l > prev
            if not (c > sma_l and rising):
                return {"action": "hold"}
        # breakout: close above the prior 96-step range high by 0.8%,
        # on a green candle (close above open).
        if n <= RANGE_H:
            return {"action": "hold"}
        prior_high = max(h[-RANGE_H - 1:-1])
        if c <= prior_high * (1 + BREAKOUT_BPS / 100.0):
            return {"action": "hold"}
        if c <= o:
            return {"action": "hold"}
        e = self.equity()
        if e <= 0:
            return {"action": "hold"}
        max_pct = (self.cash_avail() * 100) // e
        pct = min(100, max_pct)
        if pct < 20:
            return {"action": "hold"}
        spend = (e * pct) // 100
        self.pending[a] = ("buy", spend, t)
        return {"action": "buy", "pct": pct}

    def _sell(self, a, t):
        self.cool_until[a] = self.step + COOLDOWN
        q = self.qty.get(a, 0)
        self.pending[a] = ("sell", q, t)
        return {"action": "sell", "pct": 100}


def main():
    bot = Bot()
    out = sys.stdout
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            cd = json.loads(line)
            d = bot.decide(cd)
        except Exception:
            d = {"action": "hold"}
        out.write(json.dumps(d) + "\n")
        out.flush()


if __name__ == "__main__":
    main()
