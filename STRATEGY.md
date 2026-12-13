# AQ-LIVE // 12-STRATEGY PERSONAL SPECIFICATION (`aether_quant_live`)

## 1. Locked Capital, Risk & Concurrency Parameters
- **Account Mode:** `LIVE` Personal Compounding (`LIVE_ACCOUNT_SIZE = $1,000`+ baseline, `MT5_MAGIC = 430043`, `PORT = 8081`)
- **Sizing Formula:** `risk_budget = equity * 0.0150 * rscale` (`1.50%` base risk; `H_C_HGB` scales `rscale = 1.0` for `prob >= 0.49` or `0.7` for `0.43 <= prob < 0.49`; `MIN_LOT_FLOOR = True` clamps minimum volume to `0.01` lots)
- **Hedging & Pyramiding:** `ALLOW_HEDGING = True`, `ALLOW_PYRAMIDING = False` (strictly 1 open trade per strategy ID)
- **Profiles (`LIVE_PROFILE`):**
  - `GROWTH_MAX5` (`C5G_PLUS_OPT4_FUND_M5`, Default): `MaxOpen = 5`, `MaxSameDir = 3`. Priorities: `8-Bot (50..43)` > `M9_B5 (14)` > `T2_08/T3_11/T4_01 (4)`.
  - `SAFE_MAX3` (`C5G_OPT4_FUND_FIRST`): `MaxOpen = 3`, `MaxSameDir = 2`. Priorities: `Opt4 (60)` > `8-Bot (50..43)`.
- **No Funded Constraints:** No `-1.85%` daily flatten shield, no `3L/4h` cooldown, no `-9%` all-time floor, no `60m` directional cooldown.

## 2. Exit Mechanics by Strategy Group
1. **Opt4 Funded-Shield (`T2_08`, `T3_11`, `T4_01`, `M9_B5`):**
   - `1.25x` scaled Take Profit (`2.50R` on `T2_08`/`T3_11`/`T4_01`; `3.125R` on `M9_B5`).
   - Sub-second tick excursion monitor moves SL to net Break-Even (`entry +/- $0.20`) once floating gain reaches `+1.50R`.
   - Subject to Opt4 UTC blackouts (`{08,09,10,22} UTC`, Fri `>=16:00 UTC`, Wed `12:00–19:59 UTC`, `±5m ET` macro releases).
2. **`HYD5_CHAND_D1H4` (H1 Chandelier Runner):**
   - Initial `2.0x ATR` SL and `6.0x ATR (3.0R)` TP, NO break-even move.
   - At each subsequent closed `H1` bar (`bar_time > entry_bar_time`), updates `chand_best` (`max(chand_best, H)` for BUY / `min(chand_best, L)` for SELL) and monotonically tightens SL toward `chand_best -/+ 2.8 * H1_ATR14` (persisted in `data/live_state.json`).
3. **Remaining 7 Hydrogen `C5` Bots:**
   - Exempt from Opt4 blackouts (only `HYD5_BRT_LONG_LDN` filters `07..20 UTC` bar open hours).
   - Fixed broker-side SL/TP (`be_excursion_r = None`), gated by H1/H4 Micro Guard (`spread <= $0.35`, `spread/ATR <= 0.06`, `CHOP14 < 58.0`) and strictly causal `D1 EMA8/21 + H4 EMA50` (except `H_C_HGB`, which uses the frozen `engine/models/h_c_hgb.joblib` classifier trained strictly `< 2026-01-01 - 72h`).
