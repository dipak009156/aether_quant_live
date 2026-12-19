import React from 'react'
import { AlertOctagon, Cpu, ShieldCheck, Zap } from 'lucide-react'
import { AccountInfo, PreflightHealth, EvaluationResult, ActivePosition, TradeRecord, RiskProfile } from '../../types'
import { EvalStepCard } from '../../components/cards/EvalStepCard'
import { safeFixed } from '../../utils/format'

interface DashboardProps {
  account: AccountInfo | null
  riskProfile?: RiskProfile | null
  preflight: PreflightHealth | null
  latestEval: EvaluationResult | null
  evalHistory: EvaluationResult[]
  position: ActivePosition | null
  positions?: ActivePosition[]
  trades?: TradeRecord[]
  bid: number
  ask: number
  spread: number
  symbol: string
  onTriggerScan: () => void
  onEmergencyClose: () => void
  onRefreshPreflight?: () => void
  onNavigateToPositions?: () => void
}

const S = { fontFamily: 'Inter, sans-serif' }

function SectionLabel({ children }: { children: React.ReactNode }) {
  return (
    <p className="text-[10px] font-semibold tracking-widest uppercase text-[#555b6a] mb-3 select-none font-mono">
      {children}
    </p>
  )
}

function Stat({
  label, value, sub, valueColor = 'text-[#e8e8ea]', dot,
}: {
  label: string; value: React.ReactNode; sub?: string; valueColor?: string; dot?: 'green' | 'red' | 'amber' | 'blue'
}) {
  const dotColor = dot === 'green' ? '#22c55e' : dot === 'red' ? '#ef4444' : dot === 'blue' ? '#38bdf8' : '#f59e0b'
  return (
    <div className="flex flex-col gap-0.5">
      <span className="text-[10px] text-[#555b6a] uppercase tracking-wider font-medium select-none font-mono">{label}</span>
      <div className="flex items-center gap-1.5">
        {dot && <span className="w-1.5 h-1.5 rounded-full shrink-0" style={{ background: dotColor }} />}
        {typeof value === 'string' || typeof value === 'number'
          ? <span className={`text-sm font-semibold font-mono ${valueColor}`}>{value}</span>
          : value}
      </div>
      {sub && <span className="text-[10px] text-[#555b6a] font-mono">{sub}</span>}
    </div>
  )
}

function Divider() {
  return <div className="w-px bg-[#1e2330] self-stretch mx-1" />
}

export const Dashboard: React.FC<DashboardProps> = ({
  account,
  riskProfile,
  preflight,
  latestEval,
  evalHistory = [],
  position,
  positions = [],
  trades = [],
  ask,
  spread,
  symbol,
  onTriggerScan,
  onEmergencyClose,
  onNavigateToPositions,
}) => {
  const diag = latestEval?.diagnostics
  const currentPrice = ask > 0 ? ask : (diag?.h1_close || 0)
  const h1Atr = diag?.h1_wilder_atr14 || diag?.h1_atr14 || 0
  const h1Chop = diag?.h1_chop14
  const h4Chop = diag?.h4_chop14
  const d1Bias = diag?.d1_bias || 'UNKNOWN'
  const h4Bias = diag?.h4_bias || 'UNKNOWN'
  const opt4Blackout = diag?.opt4_blackout || 'OPEN'
  const isOpt4Open = opt4Blackout === 'OPEN'
  const microPassed = diag?.h1_micro_guard_passed ?? true

  const allOpen = positions.length > 0 ? positions : (position ? [position] : [])
  const maxSpread = riskProfile?.max_spread_usd ?? 0.35

  const formatIst = (iso?: string) => {
    if (!iso) return '—'
    try { return new Date(iso).toLocaleTimeString('en-IN', { timeZone: 'Asia/Kolkata', hour12: false }) }
    catch { return '—' }
  }

  const narrative = (() => {
    if (!latestEval || !diag?.ready) {
      return 'Waiting for closed H1 / H4 / D1 bar sync from MT5 feed (or trigger a manual H1/H4 scan)...'
    }
    const macroSummary =
      d1Bias === h4Bias && d1Bias !== 'UNKNOWN'
        ? `D1 EMA8/21 & H4 EMA50 aligned ${d1Bias}.`
        : `D1 EMA8/21=${d1Bias} vs H4 EMA50=${h4Bias}.`
    const windowSummary = isOpt4Open
      ? 'Opt4 time window OPEN (all 4 Opt4 Shield + 10 Hydrogen C5 bots ready).'
      : `Opt4 Shield paused (${opt4Blackout}); 10 Hydrogen C5 bots remain active under Micro Guard.`
    return `${macroSummary} ${windowSummary} ${latestEval.reason_detail || ''}`.trim()
  })()

  const isBeTrade = (t: TradeRecord) => {
    const reason = (t.exit_reason || '').trim().toUpperCase()
    return reason === 'BE' || reason.startsWith('BE_') || (Number(t.realized_r) || 0) === 0
  }
  const wins = trades.filter(t => !isBeTrade(t) && (t.realized_r || 0) > 0)
  const netR = trades.reduce((a, t) => a + (t.realized_r || 0), 0)
  const netUsd = trades.reduce((a, t) => a + (t.realized_pnl_usd || 0), 0)
  const winRate = trades.length > 0 ? safeFixed((wins.length / trades.length) * 100, 1) : '—'

  return (
    <div style={S} className="flex flex-col gap-4 pb-12 max-w-[1500px] mx-auto select-none font-exo">

      {/* ── ROW 1: AQ-Live Engine Status & Concurrency Caps ── */}
      <div className="bg-[#0d0f12] border border-[#1a1d24] rounded-lg px-5 py-4 flex flex-col gap-3">
        <div className="flex items-center justify-between border-b border-[#181b22] pb-2 flex-wrap gap-2">
          <div className="flex items-center gap-2">
            <Cpu size={14} className="text-[#38bdf8]" />
            <span className="text-[10px] font-bold tracking-widest uppercase text-white font-mono">
              SYSTEM STATUS // {riskProfile?.portfolio_model || 'AQ_LIVE_GROWTH_MAX5_C5G_PLUS_OPT4_FUND_M5'}
            </span>
          </div>
          <div className="flex items-center gap-2 flex-wrap">
            <span className="text-[9px] font-mono font-bold px-2 py-0.5 rounded bg-[#22c55e]/15 text-[#22c55e] border border-[#22c55e]/30 uppercase">
              {riskProfile?.total_strategies ?? 14} LOCKED ({riskProfile?.hydrogen_count ?? 10} C5 + {riskProfile?.opt4_count ?? 4} OPT4)
            </span>
            <span className="text-[9px] font-mono font-bold px-2 py-0.5 rounded bg-[#38bdf8]/15 text-[#38bdf8] border border-[#38bdf8]/30 uppercase">
              CAPS: {riskProfile?.max_open_positions ?? 5} OPEN · {riskProfile?.max_same_dir_positions ?? 3}/DIR · HEDGING ON
            </span>
            <span className="text-[9px] font-mono font-bold px-2 py-0.5 rounded bg-[#D4AF37]/15 text-[#D4AF37] border border-[#D4AF37]/30 uppercase">
              RISK {safeFixed(riskProfile?.live_risk_pct ?? 1.5, 2)}% (${safeFixed(riskProfile?.cash_at_risk_next_trade ?? 15, 2)} NEXT · 0.01 FLOOR)
            </span>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-6">
          <Stat
            label="MT5 Bridge"
            value={preflight?.mt5?.status || (account ? 'CONNECTED' : 'STANDBY')}
            dot={(preflight?.mt5?.status === 'CONNECTED' || account) ? 'green' : 'amber'}
            valueColor={(preflight?.mt5?.status === 'CONNECTED' || account) ? 'text-[#22c55e]' : 'text-[#f59e0b]'}
            sub={account?.server || 'Simulation / Demo'}
          />
          <Divider />
          <Stat
            label="Live Profile"
            value={riskProfile?.live_profile || 'GROWTH_MAX5'}
            dot="blue"
            valueColor="text-[#38bdf8]"
            sub={riskProfile?.opt4_priority_first ? 'Opt4 Priority 60 > C5' : '10-Bot C5 Priority 50..43 > Opt4'}
          />
          <Divider />
          <Stat
            label="Open Slots"
            value={`${allOpen.length} / ${riskProfile?.max_open_positions ?? 5} OPEN`}
            dot={allOpen.length >= (riskProfile?.max_open_positions ?? 5) ? 'amber' : 'green'}
            valueColor="text-[#e8e8ea]"
            sub={`Max ${riskProfile?.max_same_dir_positions ?? 3}/dir · No Pyramiding`}
          />
          <Divider />
          <Stat
            label={`Spread (${symbol})`}
            value={spread > 0 ? `$${safeFixed(spread, 2)}` : '—'}
            valueColor={spread <= maxSpread ? 'text-[#22c55e]' : 'text-[#f59e0b]'}
            sub={`cap ≤ $${safeFixed(maxSpread, 2)} · Ask $${ask > 0 ? safeFixed(ask, 2) : '—'}`}
          />
          <Divider />
          <Stat
            label="Account Equity"
            value={typeof account?.equity === 'number' ? `$${safeFixed(account.equity, 2)}` : '—'}
            sub={`Peak $${safeFixed(riskProfile?.peak_equity ?? 1000, 2)} · Peak DD ${safeFixed(riskProfile?.peak_dd_pct ?? 0, 2)}%`}
          />
          <Stat
            label="Floating P&L"
            value={account ? `${(account.floating_pnl || 0) >= 0 ? '+' : ''}$${safeFixed(account.floating_pnl || 0, 2)}` : '—'}
            valueColor={(account?.floating_pnl || 0) >= 0 ? 'text-[#22c55e]' : 'text-[#ef4444]'}
            sub={trades.length > 0 ? `Ledger: ${winRate}% WR (${netR >= 0 ? '+' : ''}${safeFixed(netR, 2)}R / $${safeFixed(netUsd, 2)})` : 'Ledger: 0 closed'}
          />
        </div>
      </div>

      {/* ── ROW 2: AQ-Live Closed-Bar Macro & Micro Guard Briefing ── */}
      <div className="bg-[#0d0f12] border border-[#1a1d24] rounded-lg p-5 flex flex-col gap-4">
        <div className="flex items-start justify-between gap-4">
          <div>
            <SectionLabel>AQ-Live Closed-Bar Macro &amp; Micro Briefing</SectionLabel>
            <p className="text-sm text-[#c8ccd4] leading-relaxed">{narrative}</p>
          </div>
          <div className="text-right shrink-0">
            <p className="text-[10px] text-[#8e95a5] font-mono font-bold">
              {diag?.eval_dt_utc ? diag.eval_dt_utc.slice(11, 16) + ' UTC' : latestEval?.timestamp ? latestEval.timestamp.slice(11, 16) + ' UTC' : '— UTC'}
            </p>
            <p className="text-[10px] text-[#555b6a] font-mono">
              {formatIst(diag?.eval_dt_utc || latestEval?.timestamp)} IST
            </p>
          </div>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-5 gap-3">
          {[
            {
              label: 'D1 EMA 8 / 21 Bias',
              value: d1Bias,
              color: d1Bias === 'BULL' ? '#22c55e' : d1Bias === 'BEAR' ? '#ef4444' : '#f59e0b',
              sub: 'Required by Opt4 & 9 C5 Bots',
            },
            {
              label: 'H4 EMA50 / CHOP14',
              value: h4Bias,
              color: h4Bias === 'BULL' ? '#22c55e' : h4Bias === 'BEAR' ? '#ef4444' : '#f59e0b',
              sub: `H4 CHOP: ${h4Chop !== null && h4Chop !== undefined ? safeFixed(h4Chop, 1) : '—'} (Opt4 ≤ 55)`,
            },
            {
              label: 'H1 Close & Wilder ATR14',
              value: currentPrice > 0 ? `$${safeFixed(currentPrice, 2)}` : '—',
              color: '#38bdf8',
              sub: h1Atr > 0 ? `ATR14 $${safeFixed(h1Atr, 2)} (${safeFixed(diag?.h1_atr_expansion ?? 0, 2)}x med)` : 'Awaiting H1 Feed',
            },
            {
              label: 'H1 Micro Guard (CHOP < 58)',
              value: h1Chop !== undefined ? `${safeFixed(h1Chop, 1)} (${microPassed ? 'PASS' : 'BLOCKED'})` : '—',
              color: microPassed ? '#22c55e' : '#ef4444',
              sub: `Sp/ATR ${safeFixed((diag?.spread_atr_ratio ?? 0) * 100, 2)}% (≤ 6.0%)`,
            },
            {
              label: 'Opt4 Blackout Schedule',
              value: isOpt4Open ? 'OPEN' : 'PAUSED',
              color: isOpt4Open ? '#22c55e' : '#f59e0b',
              sub: isOpt4Open ? 'All 14 AQ-Live Bots Eligible' : `${opt4Blackout} (C5 Exempt)`,
            },
          ].map(({ label, value, color, sub }) => (
            <div key={label} className="bg-[#0a0c0f] border border-[#1e2330] rounded-md px-3 py-3 flex flex-col justify-between">
              <div>
                <p className="text-[10px] text-[#555b6a] uppercase tracking-wider font-medium mb-1 font-mono">{label}</p>
                <p className="text-sm font-semibold font-mono" style={{ color }}>{value}</p>
              </div>
              <p className="text-[9px] text-[#555b6a] font-mono mt-1 border-t border-[#181b22] pt-1">{sub}</p>
            </div>
          ))}
        </div>
      </div>

      {/* ── ROW 3: AQ-Live Evaluation Audit Card ── */}
      <EvalStepCard
        latestEval={latestEval}
        evalHistory={evalHistory}
        riskProfile={riskProfile}
        onTriggerScan={onTriggerScan}
      />

      {/* ── ROW 4: Active Open Position(s) ── */}
      {allOpen.length > 0 ? (
        <div className="bg-[#0d0f12] border border-[#1a1d24] rounded-lg p-5 flex flex-col gap-4">
          <div className="flex items-center justify-between flex-wrap gap-2">
            <SectionLabel>
              Active Exposure ({allOpen.length}/{riskProfile?.max_open_positions ?? 5})
            </SectionLabel>
            <div className="flex items-center gap-2">
              {allOpen.length > 1 && onNavigateToPositions && (
                <button
                  onClick={onNavigateToPositions}
                  className="text-[11px] font-mono text-[#38bdf8] hover:underline cursor-pointer"
                >
                  View all {allOpen.length} positions →
                </button>
              )}
              <button
                onClick={() => { if (confirm('Close all active AQ-Live tickets on MT5 immediately at market?')) onEmergencyClose() }}
                className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium text-[#ef4444] hover:text-white hover:bg-[#ef4444] border border-[#ef4444]/30 hover:border-[#ef4444] rounded transition-all cursor-pointer font-mono"
              >
                <AlertOctagon size={12} />
                Emergency Close All
              </button>
            </div>
          </div>

          {allOpen.map((pos) => {
            const isChandelier = pos.trail_mode === 'H1_CHANDELIER'
            const isOpt4Be = pos.be_excursion_r !== null && pos.be_excursion_r !== undefined
            return (
              <div key={pos.position_id || pos.ticket_id} className="bg-[#0a0c0f] border border-[#1e2330] rounded-lg p-4 flex flex-col gap-3">
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-[#181b22] pb-2.5">
                  <div className="flex items-center gap-2.5 flex-wrap">
                    <span className={`text-xs font-mono font-bold px-2.5 py-0.5 rounded border ${
                      pos.direction === 'BUY'
                        ? 'bg-[#22c55e]/10 text-[#22c55e] border-[#22c55e]/30'
                        : 'bg-[#ef4444]/10 text-[#ef4444] border-[#ef4444]/30'
                    }`}>
                      {pos.direction} {symbol}
                    </span>
                    <span className="text-xs font-mono font-bold text-white">{pos.strat_id} ({pos.tf})</span>
                    <span className="text-xs text-[#8e95a5] font-mono">#{pos.ticket_id || pos.position_id}</span>
                    <span className="text-[10px] font-mono font-bold px-2 py-0.5 rounded bg-[#38bdf8]/10 text-[#38bdf8] border border-[#38bdf8]/20 uppercase">
                      {isChandelier
                        ? `H1 2.8x Chandelier (Best $${safeFixed(pos.chand_best ?? pos.entry_price, 2)})`
                        : isOpt4Be
                        ? pos.is_risk_free || pos.be_sl_modified
                          ? 'Opt4 Net BE Armed ✓'
                          : `Opt4 BE @ +${safeFixed(pos.be_excursion_r, 1)}R`
                        : 'C5 Fixed SL/TP · No BE'}
                    </span>
                  </div>
                  <div className="flex items-center gap-4 font-mono">
                    <span className={`text-sm font-bold ${(pos.floating_r || 0) >= 0 ? 'text-[#22c55e]' : 'text-[#ef4444]'}`}>
                      {(pos.floating_r || 0) >= 0 ? '+' : ''}{safeFixed(pos.floating_r, 2)}R
                    </span>
                    <span className={`text-sm font-bold ${(pos.floating_pnl_usd ?? 0) >= 0 ? 'text-[#22c55e]' : 'text-[#ef4444]'}`}>
                      {(pos.floating_pnl_usd ?? 0) >= 0 ? '+' : ''}${safeFixed(pos.floating_pnl_usd, 2)}
                    </span>
                  </div>
                </div>

                <div className="grid grid-cols-2 sm:grid-cols-6 gap-2 text-xs font-mono">
                  <div>
                    <p className="text-[10px] text-[#555b6a]">ENTRY</p>
                    <p className="text-white font-bold">${safeFixed(pos.entry_price, 2)}</p>
                  </div>
                  <div>
                    <p className="text-[10px] text-[#555b6a]">LIVE</p>
                    <p className="text-[#38bdf8] font-bold">${safeFixed(pos.current_price || currentPrice, 2)}</p>
                  </div>
                  <div>
                    <p className="text-[10px] text-[#555b6a]">CURRENT SL</p>
                    <p className={pos.is_risk_free || isChandelier ? 'text-[#22c55e] font-bold' : 'text-[#ef4444] font-bold'}>
                      ${safeFixed(pos.current_sl || pos.initial_sl, 2)}
                    </p>
                  </div>
                  <div>
                    <p className="text-[10px] text-[#555b6a]">EXIT MODE</p>
                    <p className="text-[#c8ccd4] font-bold">
                      {isChandelier ? '2.8x Trail' : isOpt4Be ? `BE $${safeFixed(pos.break_even_price, 2)}` : 'Fixed SL/TP'}
                    </p>
                  </div>
                  <div>
                    <p className="text-[10px] text-[#555b6a]">VOLUME</p>
                    <p className="text-[#38bdf8] font-bold">{safeFixed(pos.lots, 2)} Lots</p>
                  </div>
                  <div>
                    <p className="text-[10px] text-[#555b6a]">TAKE PROFIT</p>
                    <p className="text-[#22c55e] font-bold">${safeFixed(pos.tp_price, 2)}</p>
                  </div>
                </div>
              </div>
            )
          })}
        </div>
      ) : (
        <div className="bg-[#0d0f12] border border-[#1a1d24] rounded-lg px-5 py-3.5 flex items-center justify-between gap-3 flex-wrap">
          <div className="flex items-center gap-3">
            <ShieldCheck size={16} className="text-[#22c55e]" />
            <span className="text-sm text-[#8e95a5]">
              No open exposure — AQ-Live engine scanning closed H1 &amp; H4 bars across all 12 bots ({riskProfile?.live_profile || 'GROWTH_MAX5'}).
            </span>
          </div>
          <button
            onClick={onTriggerScan}
            className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium text-[#c8ccd4] bg-[#181b22] hover:bg-[#1e2330] rounded transition-colors border border-[#1e2330] cursor-pointer font-mono"
          >
            <Zap size={12} className="text-[#38bdf8]" />
            Run H1/H4 Scan
          </button>
        </div>
      )}

    </div>
  )
}

export default Dashboard
