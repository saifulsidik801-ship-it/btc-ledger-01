# STRATEGY.md — Patient Breakout Rider

## What the bot does

The bot trades ETH, SOL and RAY quoted in BTC on 15-minute candles (288
steps, 1 BTC of paper money, 0.3% fee per trade, fills at the next candle's
open). It is deliberately patient: most of a 3-day window is chop, and
churning there only pays fees.

## Entry — one rule

Buy 100% of total holdings when, for one asset:

1. the close breaks above the prior **96-step range high by 0.8%**,
2. on a green candle (close above open),
3. while the close is above the **96-step SMA** and that SMA is **rising**
   (compared with 24 steps ago).

The trend gate is skipped until 96 closes of history exist. No new entries in
the last 8 steps; an 8-step cooldown follows every exit; at most 3 concurrent
positions (in practice one, because a 100% buy takes all the cash).

## Exits — whichever comes first

* **Trailing stop:** close falls 2% below the highest close since entry.
* **SMA break:** close falls below the 96-step SMA.
* **Take-profit:** close rises 7.5% above the fill price.

## Why this shape (practice window Dec 1–4, 2026)

The practice window was flat (±1%) for ~216 steps, then ripped about +9% in
the last ~48 steps. Measured on an exact integer replica of the kit's ledger:

* Early / churny strategies bleed fees: a momentum baseline scores 0.621bn
  (440 trades); fine dip-scalpers score 0.83–0.99bn and mostly lose money.
* A small "scout" position (25% early, scaled up on the breakout) scores
  1.042bn — worse than no scout, because every scout is stopped out in the
  chop first, costing ~0.6% before the rally even starts.
* The plain breakout rider (buy 100% on the 0.8% breakout, 2% trail) scores
  **1.047bn** (final 1.0666 BTC, worst drawdown 1.81%, 1 trade).
* Adding the +7.5% take-profit scores **1.057bn** (final 1.0738 BTC,
  drawdown 1.53%, 2 trades): it banks the rally near its peak instead of
  giving the last dip back.

## Robustness (same replica)

* 4 non-overlapping 72-step sub-windows: 1.000 / 1.000 / 1.000 / 1.057bn
  (the first three are flat chop — the bot correctly does nothing there).
* 6 perturbed twins (each step's log-return scaled by 1 + N(0, 0.25) per
  asset): mean 1.028bn, min 1.001bn — the take-profit variant beats the
  plain breakout rider on twin mean (1.028 vs 1.020bn).
* Inverted (bear) window: 1.000bn, 0 trades — the bot loses nothing when the
  market falls instead of rallying.

## Honest gap

On the live development board this scores about 1.057bn. At the time of
writing the board's top 1 is ~1.245bn and 3rd place ~1.122bn, so this entry
does **not** chase the top prize on the practice window — the leaders find
more than one clean +9% ride (the top entry has 50 trades and +25% final).
This is the best *robust* variant found: every attempt to close the gap by
fitting the rally harder (tighter trails, earlier entries, dip-scalping,
scout positions) scores worse on perturbed twins or loses money outright.
The final window is a fresh 3 days; a patient breakout rider that never
trades the chop is the entry that survives it intact.
