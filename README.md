# AETHER QUANT // AQ-LIVE PERSONAL ENGINE
### Locked 12-Strategy Hybrid System for Spot Gold (XAUUSD)

---

## Architecture Overview

**Aether Quant AQ-Live** (`aether_quant_live`) combines the verified **4 `Opt4` Funded-Shield** bots with the **8 Hydrogen `C5` Growth** bots into a strictly causal, high-compounding personal XAUUSD execution engine (`$1,000`+ starting equity, `1.50%` compounding risk, `0.01` min-lot floor, hedging enabled):

- **Group A — 4 `Opt4` Funded-Shield Bots (Priority `4/14` in `GROWTH_MAX5`, `60` in `SAFE_MAX3`):**
  1. `T2_08_F2_MACD_H1_H4` — H1 MACD histogram 2–3 bar acceleration + `D1 EMA8/21` + `H4 EMA50/CHOP<=55` + `H1 CHOP<=52` + Bar Hygiene (`+1.5R` BE, `1.25x` TP -> `2.50R`).
  2. `T3_11_F2_MACD_H1_Solo` — Solo H1 MACD histogram 2–3 bar acceleration + `D1 EMA8/21` + `H4 CHOP<=55` + `H1 CHOP<=52` (`+1.5R` BE, `1.25x` TP -> `2.50R`).
  3. `T4_01_NR7_Squeeze_Classic` — H1 NR7 + `EMA200` + `MACD_HIST` + `D1 EMA8/21` + Full `H4 EMA50/200` slope (`+1.5R` BE, `1.25x` TP -> `2.50R`).
  4. `M9_B5_Bollinger_Squeeze_H1` — H1 Keltner/BB Squeeze release breakout + `EMA200` + `D1 EMA8/21` (`+1.5R` BE, `1.25x` TP -> `3.125R`).
  - *Opt4 Time Blackouts:* UTC `{8, 9, 10, 22}`, Friday `>= 16:00 UTC`, Wednesday NY `12:00–19:59 UTC`, and `±5m` ET US macro releases (`08:30`, `10:00`, `14:00` ET).

- **Group B — 8 Hydrogen `C5` Growth Bots (Priority `50..43`, Micro Guard, No Opt4 Blackouts, No BE Move):**
  - *Shared Micro Guard:* `Spread <= $0.35`, `Spread / ATR14 <= 0.06`, `CHOP14 < 58.0`.
  - *Shared Macro Gate (7 directional bots):* Completed `D1 EMA8 > EMA21` & `H4 Close > EMA50` (Long) / reversed (Short).
  1. `AETH_NR7_D1H4` (`P=50`) — H1 NR7 + `EMA200` + `MACD_HIST` + `CHOP<61.8` + `D1/H4` (`SL 1.5x / TP 3.0x ATR`).
  2. `H_C_HGB` (`P=49`) — Donchian20 / EMA50-RSI pullback filtered by frozen `HistGradientBoostingClassifier` (`engine/models/h_c_hgb.joblib`, trained `< 2026-01-01 - 72h`, `prob >= 0.43`, `rscale = 1.0` if `prob >= 0.49` else `0.7`, `SL 1.5x / TP 2.5x ATR`, no D1/H4 gate).
  3. `S054` (`P=48`) — Edge-triggered `KAMA(10,2,30)` + `ER > 0.4` + `D1/H4` (`SL 2.0x / TP 3.0x ATR`).
  4. `HYD3_H4_OTF` (`P=47`) — Closed **H4** 3-bar One-Time-Framing + `D1/H4` + `H4 Micro Guard` (`SL 1.5x / TP 2.5x H4 ATR`).
  5. `HYD5_CHAND_D1H4` (`P=46`) — `BBW(20,120 Q30)` squeeze + Pivot `(3,3)` + `D1/H4` + **H1-close `2.8x ATR` Chandelier trailing stop** (`SL 2.0x / TP 6.0x ATR`).
  6. `HYD5_S058_D1H4` (`P=45`) — Edge-triggered `Gann HiLo(10)` + `D1/H4` (`SL 2.0x / TP 3.0x ATR`).
  7. `HYD5_BRT_LONG_LDN` (`P=44`) — Long-only `07–20 UTC` Pivot `(3,3)` breakout + `ADX >= 18` + `|C-O| >= 0.5 ATR` + `D1/H4` (`SL 1.5x / TP 3.0x ATR`).
  8. `HYD5_S006_D1H4_TP3` (`P=43`) — Edge-triggered 4-day causal Dual Thrust (`S006-V01 k=0.7`) + `D1/H4` (`SL 2.0x / TP 3.0x ATR`).

- **Profiles (`LIVE_PROFILE` in `.env`):**
  - `GROWTH_MAX5` (Default — `C5G_PLUS_OPT4_FUND_M5`): Max `5` Open / Max `3` Same-Dir (`8-Bot 50..43 > M9_B5 14 > Opt3 4`). Locked `$1k -> $12,766.06` (`44.4%` DD, `$4,629` in 2025, `$4,541` in 2026; `$9,924.86` at `$0.30/side` stress).
  - `SAFE_MAX3` (`C5G_OPT4_FUND_FIRST`): Max `3` Open / Max `2` Same-Dir (`Opt4 60 > 8-Bot 50..43`). Locked `$1k -> $7,672.28` (`34.3%` DD, Sharpe `2.42`).

---

## Quickstart & Verification

```powershell
# 1. Configure isolated Live environment (Port 8081, Magic 430043)
copy .env.example .env

# 2. Run AQ-Live automated verification suite
.\venv\Scripts\pytest.exe tests -v

# 3. Run causal AQ-Live smoke simulation
.\venv\Scripts\python.exe run_backtest.py --profile GROWTH_MAX5 --account-size 1000

# 4. Run single closed-bar evaluation pass
.\venv\Scripts\python.exe cron\run_candle_eval.py

# 5. Launch Live Engine & Web Cockpit (http://localhost:8081)
.\venv\Scripts\python.exe run_live.py --port 8081
```
