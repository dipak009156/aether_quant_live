import React, { useState } from 'react'
import { RiskProfile } from '../../types'
import { safeFixed } from '../../utils/format'
import {
  Cpu,
  Database,
  Activity,
  Scale,
  Target,
  ChevronDown,
  ChevronUp,
  Layers,
  Award,
  Archive,
} from 'lucide-react'

interface DiscardedLiveStrategySpec {
  id: string
  family: string
  filterPack: string
  standaloneStats: string
  portfolioImpact: string
  reasonDiscarded: string
}

const LIVE_DISCARDED_PROFITABLE: DiscardedLiveStrategySpec[] = [
  {
    id: 'S084 (ADX / Vol Expansion)',
    family: 'Rescued Crash-Shield',
    filterPack: 'F6_CRASH_SHIELD_BE12',
    standaloneStats: '72t · 59.7% WR · PF 1.75 · +21.8R · 4.0R DD · Crash 0.0R',
    portfolioImpact: 'GROWTH_MAX5 (13-bot + S084): $88,870 (+6.6k) vs $82,283 base, but Max DD jumped 46.11% → 47.88%.',
    reasonDiscarded: 'Violated Golden Rule: increased portfolio Max Drawdown (+1.77% DD) relative to the selected S160 + S076-V01 baseline.',
  },
  {
    id: 'S040 (80/20 Sweep Reversal)',
    family: 'Rescued Liquidity Sweep',
    filterPack: 'F6_CRASH_SHIELD_BE12',
    standaloneStats: '91t · 56.0% WR · PF 1.67 · +26.7R · 3.67R DD · 24/25/26 all +',
    portfolioImpact: 'GROWTH_MAX5 (13-bot + S040): $84,845, but Max DD rose to 48.24% (highest DD among rescued finalists).',
    reasonDiscarded: 'Superseded by S076-V01 ($87,179 at lower 43.59% Max DD — cutting portfolio DD by 2.52% while raising return).',
  },
  {
    id: 'S021 (LinReg Pullback)',
    family: 'Rescued Statistical MR',
    filterPack: 'F3_MR_MACRO_PULLBACK_BE12',
    standaloneStats: '56t · 67.9% WR · PF 2.68 · +30.2R · 3.0R DD · 33m consistent',
    portfolioImpact: 'GROWTH_MAX5 (13-bot + S021): $86,383 at 45.50% DD (vs S076-V01 $87,179 at 43.59% DD).',
    reasonDiscarded: 'Profitable standalone, but overlapped heavily with S076-V01 and yielded lower equity + higher drawdown in 14-bot slot competition.',
  },
  {
    id: 'M9_C3_Keltner_Rejection',
    family: 'M9 Mean-Reversion (In AQ-Funded)',
    filterPack: 'STRICT_D1_H4_CHOP55',
    standaloneStats: '70t · 51.4% WR · PF 1.59 · +20.0R · 6.0R DD · Crash +1.5R',
    portfolioImpact: 'GROWTH_MAX5 (12-bot + M9_C3): dropped equity $56,418 → $50,071 (-$6,347) and SAFE_MAX3 $18,561 → $17,738.',
    reasonDiscarded: 'Lowered compounding return in full 12-bot AQ-Live Max5/Max3 tests due to slot competition; kept exclusively inside AQ-Funded.',
  },
  {
    id: 'S056 (Supertrend Adaptive)',
    family: 'Trend Breakout',
    filterPack: 'D1_H4_STRICT_BE',
    standaloneStats: '44t · 56.8% WR · PF 1.97 · +18.5R · 3.0R DD · Crash +0.5R',
    portfolioImpact: 'GROWTH_MAX5 (12-bot + S056): $66,453 (+10k, DD 42.99%), SAFE_MAX3: $18,489 (-$72 vs base).',
    reasonDiscarded: 'Helped GROWTH_MAX5 slightly, hurt SAFE_MAX3 slightly, and was superseded when S160 delivered +$25.9k ($82,283) cleanly on top of 12-bot.',
  },
  {
    id: 'S069 (Momentum Pullback)',
    family: 'Momentum / Trend',
    filterPack: 'D1_H4_STRICT_BE',
    standaloneStats: '82t · 50.0% WR · PF 1.50 · +20.5R · 6.5R DD · Crash +1.5R',
    portfolioImpact: 'GROWTH_MAX5 (12-bot + S069): $63,005 at 43.92% DD; SAFE_MAX3: dropped $18,561 → $17,773 (27.49% DD).',
    reasonDiscarded: 'Lowered SAFE_MAX3 equity and PF (1.40 vs 1.42) while offering weaker 2025 stability (+2.0R in 2025).',
  },
  {
    id: 'M9_A2_Supertrend_Breakout',
    family: 'Supertrend Family',
    filterPack: 'D1_H4_STRICT_BE',
    standaloneStats: '44t · 56.8% WR · PF 2.12 · +21.2R · 3.99R DD · Crash +1.5R',
    portfolioImpact: 'GROWTH_MAX5 (12-bot + M9_A2): $58,738 (45.25% DD); WIN3 (S160+M9_C3+M9_A2) $75,164 at higher 47.23% DD.',
    reasonDiscarded: 'Modest solo uplift on 8-bot, diluted full 12-bot + S160 synergy and raised drawdown in multi-bot stacks.',
  },
  {
    id: 'M9_D1_Liquidity_Sweep',
    family: 'Liquidity Sweep',
    filterPack: 'D1_H4_STRICT_BE',
    standaloneStats: '129t · 49.6% WR · PF 1.67 · +43.3R · 9.0R DD · Crash +6.0R',
    portfolioImpact: 'GROWTH_MAX5 (12-bot + M9_D1): $59,216, but DD rose 46.56% → 48.09%; CORE3 raised DD to 50.0%.',
    reasonDiscarded: 'Strong raw +43.3R, but consistently expanded portfolio Max DD (to 48–50% GROWTH / 29.7% SAFE) due to 9.0R standalone swings.',
  },
  {
    id: 'AQ_FVG_OrderFlow_Classic',
    family: 'Fair Value Gap',
    filterPack: 'D1_H4_STRICT_BE',
    standaloneStats: '120t · 48.3% WR · PF 1.58 · +36.0R · 5.5R DD · Crash +9.51R',
    portfolioImpact: 'GROWTH_MAX5 (12-bot + FVG): dropped $56,418 → $52,410 (DD 47.30%); CRASH4 pushed DD to 50.79%.',
    reasonDiscarded: 'Weak 2024 (+0.7R) and crowded 12-bot slots, dropping full-portfolio equity & PF while inflating DD.',
  },
  {
    id: 'S031 / S031-V01 (FVG Retrace)',
    family: 'Rescued FVG',
    filterPack: 'F5_FUND_CORE_SESS_BE',
    standaloneStats: '115t · 49.6% WR · PF 1.64 · +37.0R · 7.33R DD',
    portfolioImpact: 'GROWTH_MAX5 (13-bot + S031-V01): dropped equity $82,283 → $73,979 (-$8.3k) and PF 1.41 → 1.39.',
    reasonDiscarded: 'Reduced compounded ending equity by $8,304 on 13-bot AQ-Live despite lower 42.45% DD.',
  },
  {
    id: 'S004 & S003 (ORB / IB)',
    family: 'Opening Range Breakouts',
    filterPack: 'D1_H4_STRICT_BE',
    standaloneStats: 'S004: 57t · 61.4% · PF 2.58 · +34.7R | S003: 70t · 60.0% · PF 2.32 · +37.0R',
    portfolioImpact: 'GROWTH_MAX5 (12-bot): +S004 dropped eq to $54,660 (47.29% DD); +S003 dropped eq to $50,574.',
    reasonDiscarded: 'London session entries overlapped heavily with existing HYD5_BRT / C5 bots inside AQ-Live, lowering 12-bot equity.',
  },
  {
    id: 'AQ_NR7_Squeeze_Classic',
    family: 'Rescued NR7 Cousin',
    filterPack: 'F5_FUND_CORE_SESS_BE',
    standaloneStats: '92t · 53.3% WR · PF 1.81 · +34.9R · 5.43R DD',
    portfolioImpact: 'GROWTH_MAX5 (13-bot): $80,605 vs $82,283 base (-$1,678).',
    reasonDiscarded: 'Direct cousin of T4_01_NR7_Squeeze_Classic & AETH_NR7_D1H4 already inside AQ-Live; adding it reduced net compounding.',
  },
  {
    id: 'S057, S059, M9_A1, S034, S021-V01',
    family: 'Rescued Batch Survivors',
    filterPack: 'F3 / F4 / F6 Rescued',
    standaloneStats: 'PF 1.56 – 2.65 · +18.3R to +29.6R across 2024–2026',
    portfolioImpact: 'All 5 lowered 13-bot GROWTH_MAX5 ending equity ($68k–$79.8k vs $82,283 base).',
    reasonDiscarded: 'Passed individual rescue filters, but did not beat the 13-bot+S076-V01 portfolio ($87,179 @ 43.59% DD).',
  },
]

interface AqLiveStrategySpec {
  id: string
  name: string
  group: 'HYDROGEN_C5' | 'AQ42_OPT4_SHIELD'
  tf: string
  mtf: string
  slAtr: number
  tpDesc: string
  exitDesc: string
  growthPriority: number
  safePriority: number
  desc: string
  conditions: string[]
}

const AQ_LIVE_STRATEGIES: AqLiveStrategySpec[] = [
  // Group B: 10 Hydrogen C5 Bots
  {
    id: 'AETH_NR7_D1H4',
    name: 'AETH_NR7_D1H4',
    group: 'HYDROGEN_C5',
    tf: 'H1',
    mtf: 'D1 + H4',
    slAtr: 1.5,
    tpDesc: '3.0x ATR (2.00R)',
    exitDesc: 'Native Fixed SL/TP (No BE)',
    growthPriority: 50,
    safePriority: 50,
    desc: 'H1 Narrowest-Range-7 contraction + EMA200 + MACD Hist + CHOP < 61.8 gated by D1 EMA8/21 & H4 EMA50.',
    conditions: ['NR7 range < prev 6 bars', 'Close >/< EMA200, MACD_HIST sign, CHOP14 < 61.8', 'D1 EMA8/21 + H4 EMA50 aligned', 'H1 Micro Guard (Sp <= $0.35, Sp/ATR <= 6%, CHOP < 58)'],
  },
  {
    id: 'H_C_HGB',
    name: 'H_C_HGB_Meta_ML',
    group: 'HYDROGEN_C5',
    tf: 'H1',
    mtf: 'ML Meta-Filter',
    slAtr: 1.5,
    tpDesc: '2.5x ATR (1.67R)',
    exitDesc: 'rscale 1.0 (p>=0.49) / 0.7 (0.43..0.49)',
    growthPriority: 49,
    safePriority: 49,
    desc: 'Donchian20 / EMA50-RSI pullback gated strictly by frozen HistGradientBoostingClassifier trained < 2026-01-01 - 72h.',
    conditions: ['Setup: Donchian20 breakout OR EMA50 RSI(14) 42/58 reversal + edge trigger', '8 causal features scored via frozen h_c_hgb.joblib (threshold >= 0.43)', 'Dynamic risk scaling: 1.0x (p >= 0.49) or 0.7x (0.43 <= p < 0.49)', 'H1 Micro Guard (No D1/H4 macro block)'],
  },
  {
    id: 'S054',
    name: 'KAMA_Adaptive_Trend',
    group: 'HYDROGEN_C5',
    tf: 'H1',
    mtf: 'D1 + H4',
    slAtr: 2.0,
    tpDesc: '3.0x ATR (1.50R)',
    exitDesc: 'Native Fixed SL/TP (No BE)',
    growthPriority: 48,
    safePriority: 48,
    desc: 'Edge-triggered Kaufman Adaptive Moving Average (10,2,30) with Efficiency Ratio > 0.40 + D1/H4 macro.',
    conditions: ['KAMA(10,2,30) close cross + Efficiency Ratio > 0.40', 'Edge-triggered transitions only', 'D1 EMA8/21 + H4 EMA50 aligned', 'H1 Micro Guard (CHOP < 58, Sp <= $0.35, Sp/ATR <= 6%)'],
  },
  {
    id: 'HYD3_H4_OTF',
    name: 'H4_One_Time_Framing',
    group: 'HYDROGEN_C5',
    tf: 'H4',
    mtf: 'D1 + H4',
    slAtr: 1.5,
    tpDesc: '2.5x H4 ATR (1.67R)',
    exitDesc: 'Native Fixed SL/TP (No BE)',
    growthPriority: 47,
    safePriority: 47,
    desc: 'Closed H4 3-bar One-Time-Framing structure continuation synchronized on H4 bar close boundaries.',
    conditions: ['3 consecutive higher H4 lows (Long) or lower H4 highs (Short)', 'Triggered strictly on closed H4 candle boundary', 'D1 EMA8/21 + H4 EMA50 aligned', 'H4 Micro Guard (H4 CHOP < 58, Sp <= $0.35, Sp/H4_ATR <= 6%)'],
  },
  {
    id: 'HYD5_CHAND_D1H4',
    name: 'Chandelier_Squeeze_Trail',
    group: 'HYDROGEN_C5',
    tf: 'H1',
    mtf: 'D1 + H4',
    slAtr: 2.0,
    tpDesc: '6.0x ATR (3.00R)',
    exitDesc: 'H1-Close 2.8x ATR Chandelier Trail',
    growthPriority: 46,
    safePriority: 46,
    desc: 'BBW(20, 120 Q30) squeeze breakout past confirmed Pivot(3,3) managed by H1-close 2.8x ATR Chandelier trailing SL.',
    conditions: ['BBW(20) < rolling 120-bar Q30 on t-1 + Pivot(3,3) breakout', 'D1/H4 gate applied before edge trigger', 'Monotonic H1-close Chandelier SL tightening (best -/+ 2.8x H1 ATR14)', 'H1 Micro Guard enforced'],
  },
  {
    id: 'HYD5_S058_D1H4',
    name: 'Gann_HiLo_10_D1H4',
    group: 'HYDROGEN_C5',
    tf: 'H1',
    mtf: 'D1 + H4',
    slAtr: 2.0,
    tpDesc: '3.0x ATR (1.50R)',
    exitDesc: 'Native Fixed SL/TP (No BE)',
    growthPriority: 45,
    safePriority: 45,
    desc: 'Edge-triggered 10-bar shifted SMA High/Low Gann HiLo channel breakout filtered by D1/H4 & Micro Guard.',
    conditions: ['Close > SMA(High,10).shift(1) or Close < SMA(Low,10).shift(1)', 'D1 EMA8/21 + H4 EMA50 aligned', 'H1 Micro Guard enforced'],
  },
  {
    id: 'HYD5_BRT_LONG_LDN',
    name: 'London_NY_Long_Breakout',
    group: 'HYDROGEN_C5',
    tf: 'H1',
    mtf: 'D1 + H4',
    slAtr: 1.5,
    tpDesc: '3.0x ATR (2.00R)',
    exitDesc: 'Native Fixed SL/TP (No BE)',
    growthPriority: 44,
    safePriority: 44,
    desc: 'Long-only London/NY breakout (07–20 UTC) past Pivot(3,3) with ADX14 >= 18, body >= 0.5 ATR & anti-chase cap.',
    conditions: ['Long-only · H1 open hour 07..20 UTC · ADX14 >= 18', 'Close > PivotHigh(3,3), |C-O| >= 0.5 ATR, C > EMA200, dist/ATR <= 4.0', 'D1 EMA8/21 + H4 EMA50 gate before edge trigger', 'H1 Micro Guard enforced'],
  },
  {
    id: 'HYD5_S006_D1H4_TP3',
    name: 'S006_Dual_Thrust_D1H4',
    group: 'HYDROGEN_C5',
    tf: 'H1',
    mtf: 'D1 + H4',
    slAtr: 2.0,
    tpDesc: '3.0x ATR (1.50R)',
    exitDesc: 'Native Fixed SL/TP (No BE)',
    growthPriority: 43,
    safePriority: 43,
    desc: 'Causal 4-day UTC Dual Thrust (S006-V01 k=0.7) edge breakout with D1/H4 trend alignment and H1 Micro Guard.',
    conditions: ['Daily OHLC 4-day range strictly .shift(1) prior completed UTC days', 'D1 EMA8/21 + H4 EMA50 aligned', 'H1 Micro Guard enforced'],
  },
  {
    id: 'S160',
    name: 'S160_Session_Closing_Drift',
    group: 'HYDROGEN_C5',
    tf: 'H1',
    mtf: 'D1 + H4',
    slAtr: 1.2,
    tpDesc: '1.8x ATR (1.50R)',
    exitDesc: '+1.5R -> Net BE (+$0.20)',
    growthPriority: 2,
    safePriority: 2,
    desc: '19:00 UTC session closing drift vs EMA50 gated by D1 EMA8/21, H4 EMA50 & CHOP<=55, and H1 hygiene.',
    conditions: ['H1 open hour == 19 UTC · Close >/< EMA50', 'D1 EMA8/21 + H4 EMA50 + H4 CHOP<=55 + H1 CHOP<=55', 'ATR<=1.5x med(50), Range<=2.0x ATR, ClosePos>=0.55', 'Spread <= $0.35 & Sp/ATR <= 6% · +1.5R BE'],
  },
  {
    id: 'S076-V01',
    name: 'S076_V01_Connors_RSI2_Pullback',
    group: 'HYDROGEN_C5',
    tf: 'H1',
    mtf: 'D1 + H4',
    slAtr: 1.5,
    tpDesc: '2.0x ATR (1.33R)',
    exitDesc: '+1.25R -> Net BE (+$0.20)',
    growthPriority: 1,
    safePriority: 1,
    desc: 'Connors 2-period RSI < 30 / > 70 pullback aligned with D1 EMA8/21 & H4 EMA50 and crash-knife volatility guard.',
    conditions: ['Wilder RSI(2) cross < 30 (BUY) or > 70 (SELL) · 07..20 UTC', 'D1 EMA8/21 + H4 EMA50 aligned (trend pullback)', 'H1 CHOP<=62, ATR<=1.4x med(50), Range<=1.9x ATR, ClosePos>=0.45', 'Spread <= $0.35 & Sp/ATR <= 6% · +1.25R BE (P=1 Non-Blocking)'],
  },
  // Group A: 4 Opt4 Funded-Shield Bots
  {
    id: 'T2_08_F2_MACD_H1_H4',
    name: 'F2_MACD_Hist_Acceleration',
    group: 'AQ42_OPT4_SHIELD',
    tf: 'H1',
    mtf: 'D1 + H4',
    slAtr: 1.5,
    tpDesc: '2.0R × 1.25 = 2.50R',
    exitDesc: '+1.5R -> Net BE (+$0.20)',
    growthPriority: 4,
    safePriority: 60,
    desc: 'Opt4 Shield: H1 MACD histogram 2–3 bar acceleration aligned with D1 EMA8/21 and H4 EMA50 momentum.',
    conditions: ['D1 EMA8/21 + H4 EMA50 + H4 CHOP<=55 + H1 CHOP<=52', 'ATR <= 1.5x med(50), Range <= 2.0x ATR, ClosePos >= 0.55', 'Opt4 blackouts enforced (hr 8,9,10,22 UTC, Fri>=16, Wed NY, News±5m)'],
  },
  {
    id: 'T3_11_F2_MACD_H1_Solo',
    name: 'F2_MACD_Hist_Acceleration',
    group: 'AQ42_OPT4_SHIELD',
    tf: 'H1',
    mtf: 'D1 + H4 CHOP',
    slAtr: 1.5,
    tpDesc: '2.0R × 1.25 = 2.50R',
    exitDesc: '+1.5R -> Net BE (+$0.20)',
    growthPriority: 4,
    safePriority: 60,
    desc: 'Opt4 Shield: Solo H1 MACD histogram 2–3 bar acceleration gated by D1 EMA8/21 and H4/H1 chop limits.',
    conditions: ['D1 EMA8/21 + H4 CHOP<=55 + H1 CHOP<=52', 'MACD acceleration streak strictly 2..3 bars', 'Opt4 blackouts enforced'],
  },
  {
    id: 'T4_01_NR7_Squeeze_Classic',
    name: 'NR7_Squeeze_Classic',
    group: 'AQ42_OPT4_SHIELD',
    tf: 'H1',
    mtf: 'D1 + H4 Full',
    slAtr: 1.5,
    tpDesc: '2.0R × 1.25 = 2.50R',
    exitDesc: '+1.5R -> Net BE (+$0.20)',
    growthPriority: 4,
    safePriority: 60,
    desc: 'Opt4 Shield: H1 NR7 volatility contraction aligned with D1 EMA8/21 and full H4 EMA50/200 slope.',
    conditions: ['NR7 + Close vs EMA200 + MACD_HIST sign', 'D1 EMA8/21 + Full H4 EMA50/200 4-bar slope', 'Opt4 blackouts + H1 hygiene enforced'],
  },
  {
    id: 'M9_B5_Bollinger_Squeeze_H1',
    name: 'M9_B5_Bollinger_Squeeze',
    group: 'AQ42_OPT4_SHIELD',
    tf: 'H1',
    mtf: 'D1 EMA8/21',
    slAtr: 2.0,
    tpDesc: '2.5R × 1.25 = 3.125R',
    exitDesc: '+1.5R -> Net BE (+$0.20)',
    growthPriority: 14,
    safePriority: 60,
    desc: 'Opt4 Shield: H1 Keltner/Bollinger Squeeze release breakout confirmed by EMA200 & D1 EMA8/21.',
    conditions: ['Squeeze[t-1] (BB inside KC 1.5x ATR) + BB breakout + EMA200', 'D1 EMA8/21 macro alignment', 'Opt4 blackouts enforced'],
  },
]

export const Strategy: React.FC<{ riskProfile?: RiskProfile | null }> = ({ riskProfile }) => {
  const [subTab, setSubTab] = useState<'strategies' | 'discarded' | 'architecture' | 'profiles'>('strategies')
  const [expandedId, setExpandedId] = useState<string | null>(null)

  const profile = riskProfile?.live_profile || 'GROWTH_MAX5'
  const isSafe = profile === 'SAFE_MAX3'

  return (
    <div style={{ fontFamily: 'Inter, sans-serif' }} className="flex flex-col gap-6 max-w-[1500px] mx-auto select-none pb-12 font-exo">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-[#1a1d24] pb-4">
        <div>
          <div className="flex items-center gap-2.5">
            <Cpu size={22} className="text-[#38bdf8]" />
            <h1 className="text-2xl font-bold text-white tracking-wide font-zilla">
              STRATEGY ENGINE // AQ-LIVE 14-BOT PORTFOLIO
            </h1>
          </div>
          <p className="text-xs text-[#8e95a5] mt-1 font-exo">
            10 Hydrogen C5 Growth Bots (incl. S160 &amp; S076-V01) + 4 AQ42 Opt4 Funded-Shield Bots · {safeFixed(riskProfile?.live_risk_pct ?? 1.5, 2)}% Compounding × rscale · Hedging ON · Profile: {profile}
          </p>
        </div>

        <div className="flex items-center gap-1.5 bg-[#0a0c0f] border border-[#1a1d24] p-1 rounded-lg font-mono text-xs shrink-0">
          {[
            { id: 'strategies', label: '14 Locked Bots', icon: Layers },
            { id: 'discarded', label: `Discarded (${LIVE_DISCARDED_PROFITABLE.length})`, icon: Archive },
            { id: 'architecture', label: 'Data & Execution', icon: Database },
            { id: 'profiles', label: 'Profiles & Config', icon: Scale },
          ].map(({ id, label, icon: Icon }) => (
            <button
              key={id}
              onClick={() => setSubTab(id as typeof subTab)}
              className={`flex items-center gap-1.5 px-3 py-1.5 rounded transition-colors cursor-pointer ${
                subTab === id ? 'bg-[#38bdf8] text-black font-bold' : 'text-[#8e95a5] hover:text-white'
              }`}
            >
              <Icon size={13} />
              <span>{label}</span>
            </button>
          ))}
        </div>
      </div>

      {/* TAB 1: 14 LOCKED STRATEGIES */}
      {subTab === 'strategies' && (
        <div className="flex flex-col gap-3">
          {AQ_LIVE_STRATEGIES.map((st) => {
            const isExpanded = expandedId === st.id
            const isC5 = st.group === 'HYDROGEN_C5'
            const prio = isSafe ? st.safePriority : st.growthPriority
            return (
              <div
                key={st.id}
                className="bg-[#0d0f12] border border-[#1a1d24] rounded-lg overflow-hidden transition-colors hover:border-[#2a2f3a]"
              >
                <button
                  onClick={() => setExpandedId(isExpanded ? null : st.id)}
                  className="w-full px-5 py-3.5 flex flex-col md:flex-row md:items-center justify-between gap-3 text-left cursor-pointer"
                >
                  <div className="flex items-center gap-3 flex-wrap">
                    <span
                      className={`text-[10px] font-mono font-bold px-2 py-0.5 rounded border uppercase ${
                        isC5
                          ? 'bg-[#38bdf8]/15 text-[#38bdf8] border-[#38bdf8]/30'
                          : 'bg-[#D4AF37]/15 text-[#D4AF37] border-[#D4AF37]/30'
                      }`}
                    >
                      {isC5 ? 'HYDROGEN C5' : 'OPT4 SHIELD'}
                    </span>
                    <span className="text-sm font-bold text-white font-mono">{st.id}</span>
                    <span className="text-[11px] font-mono text-[#8e95a5] bg-[#181b22] px-2 py-0.5 rounded">
                      {st.tf} · {st.mtf}
                    </span>
                  </div>

                  <div className="flex items-center gap-4 font-mono text-xs shrink-0 flex-wrap">
                    <span className="text-[#c8ccd4]">SL {st.slAtr.toFixed(1)}x ATR</span>
                    <span className="text-[#22c55e]">TP {st.tpDesc}</span>
                    <span className="text-[#D4AF37]">{st.exitDesc}</span>
                    <span className="px-2 py-0.5 rounded bg-white/5 text-[#e8e8ea]">P={prio}</span>
                    {isExpanded ? <ChevronUp size={14} className="text-[#8e95a5]" /> : <ChevronDown size={14} className="text-[#8e95a5]" />}
                  </div>
                </button>

                {isExpanded && (
                  <div className="px-5 pb-4 pt-2 border-t border-[#181b22] bg-[#0a0c0f] flex flex-col gap-3 text-xs">
                    <p className="text-[#c8ccd4] leading-relaxed">{st.desc}</p>
                    <div>
                      <p className="text-[10px] font-mono uppercase tracking-widest text-[#555b6a] mb-1.5">
                        Entry &amp; Causal Filter Stack
                      </p>
                      <ul className="grid grid-cols-1 md:grid-cols-2 gap-1.5 font-mono text-[11px] text-[#8e95a5]">
                        {st.conditions.map((c) => (
                          <li key={c} className="flex items-center gap-1.5">
                            <span className="w-1.5 h-1.5 rounded-full bg-[#38bdf8] shrink-0" />
                            <span>{c}</span>
                          </li>
                        ))}
                      </ul>
                    </div>
                  </div>
                )}
              </div>
            )
          })}

          <div className="bg-[#0d0f12] border border-[#1a1d24] rounded-lg px-5 py-3.5 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div className="flex items-center gap-2 text-xs text-[#8e95a5]">
              <Archive size={15} className="text-[#f59e0b] shrink-0" />
              <span>
                <strong className="text-white">{LIVE_DISCARDED_PROFITABLE.length} profitable strategy groups</strong> cleared standalone walk-forward checks (2024–2026) but were discarded from AQ-Live 14-bot after failing portfolio return/DD tests against S160 + S076-V01.
              </span>
            </div>
            <button
              onClick={() => setSubTab('discarded')}
              className="text-xs font-mono font-bold px-3 py-1.5 rounded bg-[#f59e0b]/15 text-[#f59e0b] border border-[#f59e0b]/30 hover:bg-[#f59e0b]/25 shrink-0 cursor-pointer"
            >
              View Profitable Discarded ({LIVE_DISCARDED_PROFITABLE.length}) →
            </button>
          </div>
        </div>
      )}

      {/* TAB: PROFITABLE DISCARDED STRATEGIES */}
      {subTab === 'discarded' && (
        <div className="flex flex-col gap-4">
          <div className="bg-[#0d0f12] border border-[#f59e0b]/30 rounded-xl p-4 flex flex-col gap-1.5">
            <div className="flex items-center gap-2">
              <Archive size={16} className="text-[#f59e0b]" />
              <h2 className="text-sm font-bold text-white font-zilla uppercase tracking-wide">
                Profitable Gold Strategies Discarded From AQ-Live 14-Bot ({LIVE_DISCARDED_PROFITABLE.length})
              </h2>
            </div>
            <p className="text-xs text-[#8e95a5]">
              All strategies below were profitable standalone across 2024–2026 XAUUSD H1/M1 backtests, then tested directly inside the live multi-bot engine (GROWTH_MAX5 1.5% / SAFE_MAX3) — only S160 and S076-V01 improved compounded equity while reducing or holding Max DD.
            </p>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
            {LIVE_DISCARDED_PROFITABLE.map((d) => (
              <div key={d.id} className="bg-[#0d0f12] border border-[#1a1d24] rounded-xl p-4 flex flex-col gap-2.5">
                <div className="flex items-center justify-between gap-2 flex-wrap">
                  <span className="text-sm font-bold text-white font-mono">{d.id}</span>
                  <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-[#f59e0b]/15 text-[#f59e0b] border border-[#f59e0b]/30">
                    {d.family} · {d.filterPack}
                  </span>
                </div>
                <div className="text-[11px] font-mono bg-[#0a0c0f] border border-[#1e2330] rounded p-2.5 flex flex-col gap-1">
                  <div>
                    <span className="text-[#38bdf8] font-bold">Standalone: </span>
                    <span className="text-white">{d.standaloneStats}</span>
                  </div>
                  <div>
                    <span className="text-[#D4AF37] font-bold">Portfolio Test: </span>
                    <span className="text-[#c8ccd4]">{d.portfolioImpact}</span>
                  </div>
                </div>
                <div className="text-[11px] text-[#c8ccd4] bg-[#ef4444]/5 border border-[#ef4444]/20 rounded px-3 py-2">
                  <strong className="text-[#ef4444] font-mono uppercase text-[10px]">Why Discarded: </strong>
                  {d.reasonDiscarded}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* TAB 2: DATA & EXECUTION */}
      {subTab === 'architecture' && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          <div className="bg-[#0d0f12] border border-[#1a1d24] rounded-xl p-5 flex flex-col gap-3">
            <div className="flex items-center gap-2 border-b border-[#181b22] pb-2.5">
              <Activity size={16} className="text-[#38bdf8]" />
              <h2 className="text-sm font-bold text-white font-zilla uppercase">Exit Mechanics by Strategy Family</h2>
            </div>
            <div className="flex flex-col gap-2 text-xs font-mono">
              {[
                { k: 'OPT4 SHIELD (4 BOTS)', v: '+1.5R BE (+$0.20) · 1.25x TP', d: 'T2_08, T3_11, T4_01 (2.50R) & M9_B5 (3.125R) move SL to net BE on 50ms tick loop.' },
                { k: 'HYD5_CHAND_D1H4', v: 'H1 Close 2.8x ATR Chandelier', d: 'Tightens SL monotonically on subsequent closed H1 bars from peak high/low toward 6.0x ATR TP.' },
                { k: 'H_C_HGB FROZEN ML', v: 'rscale 1.0 (p>=0.49) / 0.7', d: 'HistGradientBoostingClassifier frozen < 2026-01-01 - 72h; scales lot budget cleanly per setup probability.' },
                { k: 'REMAINING C5 + S160 & S076-V01', v: 'Fixed SL/TP (+1.5R / +1.25R BE)', d: 'C5 core uses Fixed SL/TP; S160 adds +1.5R BE; S076-V01 (Connors RSI2 Pullback) adds +1.25R BE at P=1.' },
              ].map((g) => (
                <div key={g.k} className="bg-[#0a0c0f] border border-[#1e2330] rounded p-3">
                  <div className="flex items-center justify-between gap-2 mb-1">
                    <span className="text-[#38bdf8] font-bold">{g.k}</span>
                    <span className="text-white">{g.v}</span>
                  </div>
                  <p className="text-[11px] text-[#8e95a5] font-exo">{g.d}</p>
                </div>
              ))}
            </div>
          </div>

          <div className="bg-[#0d0f12] border border-[#1a1d24] rounded-xl p-5 flex flex-col gap-3">
            <div className="flex items-center gap-2 border-b border-[#181b22] pb-2.5">
              <Target size={16} className="text-[#22c55e]" />
              <h2 className="text-sm font-bold text-white font-zilla uppercase">Live Concurrency &amp; Sizing Rules</h2>
            </div>
            <div className="flex flex-col gap-2 text-xs font-mono">
              {[
                { k: 'ALLOW_HEDGING = TRUE', v: 'Opposing BUY & SELL Allowed', d: 'Both directions can run concurrently across distinct strategies up to Max Same-Dir limit.' },
                { k: 'SAME_DIR & MAX_OPEN', v: `${riskProfile?.max_open_positions ?? 5} Open · ${riskProfile?.max_same_dir_positions ?? 3} / Dir`, d: 'Enforced cleanly per profile (GROWTH_MAX5 = 5/3, SAFE_MAX3 = 3/2).' },
                { k: 'ALLOW_PYRAMIDING = FALSE', v: 'Strictly 1 Ticket / Strategy', d: 'Blocks duplicate entries while a strategy already holds an open MT5 ticket.' },
                { k: 'PCT SIZING + FLOOR', v: `${safeFixed(riskProfile?.live_risk_pct ?? 1.5, 2)}% * rscale · 0.01 Floor`, d: 'Compounds dynamically with live equity on $1,000+ accounts.' },
              ].map((g) => (
                <div key={g.k} className="bg-[#0a0c0f] border border-[#1e2330] rounded p-3">
                  <div className="flex items-center justify-between gap-2 mb-1">
                    <span className="text-[#22c55e] font-bold">{g.k}</span>
                    <span className="text-white">{g.v}</span>
                  </div>
                  <p className="text-[11px] text-[#8e95a5] font-exo">{g.d}</p>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* TAB 3: PROFILES & .ENV */}
      {subTab === 'profiles' && (
        <div className="flex flex-col gap-4">
          <div className="bg-[#0d0f12] border border-[#1a1d24] rounded-xl p-5 flex flex-col gap-3">
            <div className="flex items-center gap-2 border-b border-[#181b22] pb-2.5">
              <Scale size={16} className="text-[#38bdf8]" />
              <h2 className="text-sm font-bold text-white font-zilla uppercase">
                Locked AQ-Live Profiles (Active: {profile})
              </h2>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs font-mono border-collapse">
                <thead>
                  <tr className="bg-[#0a0c0f] border-b border-[#1a1d24] text-[10px] uppercase text-[#555b6a]">
                    <th className="py-2.5 px-3">Profile</th>
                    <th className="py-2.5 px-3">Spec ID</th>
                    <th className="py-2.5 px-3">Max Open / Dir</th>
                    <th className="py-2.5 px-3">Priority Order</th>
                    <th className="py-2.5 px-3">Verified 2-Yr $1k Audit</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#181b22] text-[#c8ccd4]">
                  {[
                    {
                      p: 'GROWTH_MAX5 (Default)',
                      id: 'C5G_PLUS_OPT4_FUND_M5',
                      caps: '5 Open / 3 Same-Dir',
                      prio: '8-Bot C5 (50..43) > M9_B5 (14) > Opt3 (4) > S160 (2) > S076-V01 (1)',
                      note: '$1k -> $12,766.06 ($4,629 in 2025, $4,541 in 2026, 44.4% DD; $9,924.86 under $0.30/side stress)',
                    },
                    {
                      p: 'SAFE_MAX3',
                      id: 'C5G_OPT4_FUND_FIRST',
                      caps: '3 Open / 2 Same-Dir',
                      prio: 'Opt4 (60) > 8-Bot C5 (50..43) > S160 (2) > S076-V01 (1)',
                      note: '$1k -> $7,672.28 at 34.3% DD (Sharpe 2.42 vs 2.25)',
                    },
                  ].map((r) => (
                    <tr key={r.id} className="hover:bg-white/[0.02]">
                      <td className="py-2.5 px-3 font-bold text-[#38bdf8]">{r.p}</td>
                      <td className="py-2.5 px-3">{r.id}</td>
                      <td className="py-2.5 px-3 text-white">{r.caps}</td>
                      <td className="py-2.5 px-3 text-[#22c55e]">{r.prio}</td>
                      <td className="py-2.5 px-3 font-exo text-[#8e95a5]">{r.note}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          <div className="bg-[#0d0f12] border border-[#38bdf8]/30 rounded-xl p-5 flex flex-col gap-3">
            <div className="flex items-center gap-2">
              <Award size={16} className="text-[#38bdf8]" />
              <h3 className="text-sm font-bold text-white font-mono">AQ-Live .env Active Settings</h3>
            </div>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5 text-xs font-mono">
              {[
                { k: 'LIVE_PROFILE', v: profile, note: 'GROWTH_MAX5 (5/3) | SAFE_MAX3 (3/2)' },
                { k: 'LIVE_ACCOUNT_SIZE / RISK', v: `$${safeFixed(riskProfile?.live_account_size ?? 1000, 0)} / ${safeFixed(riskProfile?.live_risk_pct ?? 1.5, 2)}%`, note: 'Min-lot 0.01 floor, compounded equity' },
                { k: 'ALLOW_HEDGING / PYRAMID', v: `${String(riskProfile?.allow_hedging ?? true)} / ${String(riskProfile?.allow_pyramiding ?? false)}`, note: 'Hedging enabled; 1 open trade per bot' },
                { k: 'CHANDELIER_ATR_MULT', v: `${safeFixed(riskProfile?.chandelier_atr_mult ?? 2.8, 1)}x ATR14`, note: 'H1-close trailing on HYD5_CHAND_D1H4' },
                { k: 'OPT4_WED_NY_BLACKOUT', v: String(riskProfile?.opt4_wed_ny_blackout ?? true), note: 'Opt4 Wed 12:00–19:59 UTC macro shield' },
                { k: 'MT5_MAGIC / PORT', v: '430043 / 8081', note: 'Isolated from AQ-funded (420042 / 8080)' },
              ].map((s) => (
                <div key={s.k} className="bg-[#0a0c0f] border border-[#1e2330] rounded px-3 py-2 flex items-center justify-between gap-3">
                  <div>
                    <p className="text-[#38bdf8] font-bold">{s.k}</p>
                    <p className="text-[10px] text-[#555b6a] font-exo">{s.note}</p>
                  </div>
                  <span className="text-white font-bold">{s.v}</span>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  )
}

export default Strategy
