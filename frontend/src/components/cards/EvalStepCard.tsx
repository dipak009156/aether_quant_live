import React, { useState } from 'react'
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Clock,
  ShieldCheck,
  XCircle,
  Zap,
} from 'lucide-react'
import { EvaluationResult, RiskProfile } from '../../types'
import { safeFixed } from '../../utils/format'

interface EvalStepCardProps {
  latestEval: EvaluationResult | null
  evalHistory: EvaluationResult[]
  riskProfile?: RiskProfile | null
  onTriggerScan: () => void
}

type GateStatus = 'pass' | 'fail' | 'warn'

interface GateCheck {
  id: string
  label: string
  status: GateStatus
  detail: string
}

function formatUtcShort(iso?: string): string {
  if (!iso) return '—'
  try {
    return iso.replace('T', ' ').slice(0, 19) + ' UTC'
  } catch {
    return '—'
  }
}

function StatusIcon({ status }: { status: GateStatus }) {
  if (status === 'pass') return <CheckCircle2 size={14} className="text-[#22c55e] shrink-0" />
  if (status === 'fail') return <XCircle size={14} className="text-[#ef4444] shrink-0" />
  return <AlertTriangle size={14} className="text-[#f59e0b] shrink-0" />
}

function explainLiveRule(code: string): string {
  const c = String(code || '').toUpperCase()
  if (!c || c === 'NO_PATTERN') return 'No entry pattern formed on this closed candle'
  if (c === 'READY') return 'Passed all strategy & market filters'
  if (c.includes('STALE_BAR') || c.includes('ALREADY_EVALUATED')) return `Diagnostic scan on prior closed candle (${code})`
  if (c.includes('D1_H4_TREND_MISALIGNED')) return 'Blocked: D1 EMA8/21 or H4 EMA50 trend does not align with setup direction'
  if (c.includes('H1_MICRO_GUARD') || c.includes('H4_MICRO_GUARD') || c.includes('MICRO_SPREAD'))
    return `Blocked by Micro Guard: spread, spread/ATR (>6%), or CHOP (>=58) out of bounds (${code})`
  if (c.includes('ML_PROB_BELOW')) return `Blocked by Frozen H_C_HGB ML filter: win probability < 0.43 (${code})`
  if (c.includes('OUTSIDE_LIQUID_HOURS')) return `Blocked: outside 07–20 UTC liquid session (${code})`
  if (c.includes('ATR_EXP')) return `Blocked by volatility knife cap: ATR expanded past limit (${code})`
  if (c.includes('CANDLE_SPIKE')) return `Blocked: candle range spike too large vs ATR (${code})`
  if (c.includes('WEAK_CLOSE_POS')) return `Blocked: candle close position too weak (${code})`
  if (c.includes('H1_CHOP') || c.includes('H4_CHOP')) return `Blocked: market too choppy (${code})`
  if (c.includes('D1_')) return `Blocked by D1 EMA8/21 trend filter (${code})`
  if (c.includes('H4_')) return `Blocked by H4 EMA50 / trend filter (${code})`
  if (c.includes('OPT4') || c.includes('FRI') || c.includes('WED') || c.includes('BLACKOUT') || c.includes('NEWS'))
    return `Blocked by Opt4 time / USD news blackout (${code})`
  if (c.includes('MACD_STREAK')) return `Blocked: MACD acceleration streak outside 2–3 bars (${code})`
  if (c.includes('MAX_OPEN')) return `Blocked by Risk Gate: max ${code} open positions reached`
  if (c.includes('MAX_SAME_DIR')) return `Blocked by Risk Gate: max same-direction limit reached`
  if (c.includes('PYRAMID')) return `Blocked by Risk Gate: strategy already holds an open position`
  return `Blocked here: ${code}`
}

export const EvalStepCard: React.FC<EvalStepCardProps> = ({
  latestEval,
  evalHistory = [],
  riskProfile,
  onTriggerScan,
}) => {
  const [expanded, setExpanded] = useState(true)
  const [showWaiting, setShowWaiting] = useState(true)
  const [showHistory, setShowHistory] = useState(false)

  const diag = latestEval?.diagnostics
  const maxSpread = riskProfile?.max_spread_usd ?? 0.35
  const spreadVal = latestEval?.spread ?? diag?.spread_usd ?? 0
  const spreadAtrPct = (diag?.spread_atr_ratio ?? 0) * 100
  const h1MicroPass = diag?.h1_micro_guard_passed ?? true
  const opt4Blackout = diag?.opt4_blackout || 'OPEN'
  const isOpt4Blocked = opt4Blackout !== 'OPEN'
  const candCount = latestEval?.candidate_count ?? latestEval?.candidates?.length ?? 0
  const execList = latestEval?.executed_signals ?? (latestEval?.executed_signal ? [latestEval.executed_signal] : [])
  const execCount = execList.length
  const execByStrat = new Map(execList.map((e) => [e.strat_id, e]))
  const rejectedMap = latestEval?.rejected_reasons || {}
  const trailCount = latestEval?.chandelier_updates?.length ?? 0

  const stratList = diag?.strategies || []
  const executedRows = stratList.filter((s) => execByStrat.has(s.id))
  const riskBlockedRows = stratList.filter((s) => !execByStrat.has(s.id) && Boolean(rejectedMap[s.id]))
  const filterBlockedRows = stratList.filter((s) => !execByStrat.has(s.id) && s.status !== 'READY' && s.status !== 'NO_PATTERN' && !rejectedMap[s.id])
  const waitingRows = stratList.filter((s) => !execByStrat.has(s.id) && s.status === 'NO_PATTERN' && !rejectedMap[s.id])
  const readyIdleRows = stratList.filter((s) => !execByStrat.has(s.id) && s.status === 'READY' && !rejectedMap[s.id])
  const orderedRows = [...executedRows, ...riskBlockedRows, ...readyIdleRows, ...filterBlockedRows, ...(showWaiting ? waitingRows : [])]

  const gates: GateCheck[] = [
    {
      id: 'micro_guard',
      label: '1. C5 Micro Guard & Spread Check',
      status: spreadVal > maxSpread ? 'fail' : !h1MicroPass ? 'warn' : 'pass',
      detail:
        spreadVal > 0
          ? `Spread $${safeFixed(spreadVal, 2)} (≤ $${safeFixed(maxSpread, 2)}) · Spread/ATR ${safeFixed(spreadAtrPct, 2)}% (≤ 6.0%) · H1 CHOP ${safeFixed(diag?.h1_chop14 ?? 0, 1)} (<58).`
          : 'Awaiting live quote from MT5 feed.',
    },
    {
      id: 'macro',
      label: '2. D1 EMA8/21 & H4 EMA50 Context',
      status: !diag?.ready ? 'warn' : diag.d1_bias === 'UNKNOWN' ? 'fail' : 'pass',
      detail: diag?.ready
        ? `D1 EMA8/21 is ${diag.d1_bias} · H4 EMA50 is ${diag.h4_bias} (H4 CHOP ${diag.h4_chop14 != null ? safeFixed(diag.h4_chop14, 1) : '—'}) · ATR ${safeFixed(diag.h1_atr_expansion ?? 0, 2)}x.`
        : 'Waiting for D1/H4/H1 bar evaluation.',
    },
    {
      id: 'opt4_windows',
      label: '3. Opt4 Blackouts vs C5 24/5 Scope',
      status: isOpt4Blocked ? 'warn' : 'pass',
      detail: isOpt4Blocked
        ? `Opt4 Shield paused (${opt4Blackout}). 10 Hydrogen C5 bots remain eligible (S076-V01 07–20 UTC, S160 19 UTC).`
        : 'All 4 Opt4 Shield bots + 10 Hydrogen C5 bots active.',
    },
    {
      id: 'ml_and_trail',
      label: `4. ML, Chandelier & Concurrency (${safeFixed(riskProfile?.live_risk_pct ?? 1.5, 2)}%)`,
      status: 'pass',
      detail:
        diag?.hc_hgb?.prob != null
          ? `H_C_HGB setup p=${safeFixed(diag.hc_hgb.prob, 3)} (rscale=${safeFixed(diag.hc_hgb.rscale ?? 1.0, 1)}) · Chandelier updates: ${trailCount} · Max ${riskProfile?.max_open_positions ?? 5} Open / ${riskProfile?.max_same_dir_positions ?? 3} Same-Dir.`
          : `Chandelier trail updates: ${trailCount} · Max ${riskProfile?.max_open_positions ?? 5} Open / ${riskProfile?.max_same_dir_positions ?? 3} Same-Dir · Hedging ON.`,
    },
  ]

  const dec = latestEval?.decision || 'NO_EVALUATION_YET'
  const decBadgeStyle =
    dec === 'TRADE_EXECUTED'
      ? 'bg-[#22c55e]/15 text-[#22c55e] border-[#22c55e]/30'
      : dec === 'REJECTED' || dec === 'EXECUTION_FAILED'
      ? 'bg-[#ef4444]/15 text-[#ef4444] border-[#ef4444]/30'
      : 'bg-[#181b22] text-[#8e95a5] border-[#262b36]'

  return (
    <div className="bg-[#0d0f12] border border-[#1a1d24] rounded-lg p-5 flex flex-col gap-4 font-exo">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-[#181b22] pb-3">
        <div className="flex items-center gap-2.5 flex-wrap">
          <Activity size={16} className="text-[#38bdf8]" />
          <span className="text-xs font-bold tracking-wider uppercase text-white font-mono">
            AQ-LIVE EVALUATION TRACE — HOW THIS CANDLE WAS JUDGED (14 BOTS)
          </span>
          <span className={`text-[10px] font-mono font-bold px-2 py-0.5 rounded border uppercase ${decBadgeStyle}`}>
            {dec}
          </span>
        </div>

        <div className="flex items-center gap-2">
          <span className="text-[11px] font-mono text-[#6b7280] flex items-center gap-1">
            <Clock size={12} />
            {formatUtcShort(latestEval?.timestamp)}
          </span>
          <button
            onClick={onTriggerScan}
            className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-mono font-semibold text-black bg-[#38bdf8] hover:bg-[#60cdfa] rounded transition-colors cursor-pointer"
          >
            <Zap size={12} />
            Scan H1/H4 Now
          </button>
          <button
            onClick={() => setExpanded((v) => !v)}
            className="p-1.5 rounded border border-[#1e2330] text-[#8e95a5] hover:text-white cursor-pointer"
            title={expanded ? 'Collapse details' : 'Expand details'}
          >
            {expanded ? <ChevronUp size={14} /> : <ChevronDown size={14} />}
          </button>
        </div>
      </div>

      {/* Plain-English Outcome Strip */}
      <div className="bg-[#0a0c0f] border border-[#1e2330] rounded-lg px-4 py-3 flex flex-col sm:flex-row sm:items-center justify-between gap-2 text-xs">
        <div className="flex items-center gap-2 text-[#e8e8ea]">
          <ShieldCheck size={15} className={execCount > 0 ? 'text-[#22c55e] shrink-0' : 'text-[#38bdf8] shrink-0'} />
          <span>
            {latestEval
              ? latestEval.reason_detail ||
                (candCount === 0
                  ? 'No qualifying entry setups fired across the 14 locked bots on this bar.'
                  : `${candCount} setup(s) passed filters; ${execCount} opened on MT5.`)
              : 'No closed-candle evaluation recorded yet. Click Scan H1/H4 Now or wait for the next UTC bar close.'}
          </span>
        </div>
        {stratList.length > 0 && (
          <div className="flex items-center gap-2 font-mono text-[10px] shrink-0 flex-wrap">
            <span className="px-2 py-0.5 rounded bg-[#22c55e]/15 text-[#22c55e]">{executedRows.length} Opened</span>
            <span className="px-2 py-0.5 rounded bg-[#ef4444]/15 text-[#ef4444]">{riskBlockedRows.length} Risk-Blocked</span>
            <span className="px-2 py-0.5 rounded bg-[#f59e0b]/15 text-[#f59e0b]">{filterBlockedRows.length} Filter-Blocked</span>
            <span className="px-2 py-0.5 rounded bg-white/5 text-[#8e95a5]">{waitingRows.length} No Setup</span>
          </div>
        )}
      </div>

      {expanded && (
        <>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
            {gates.map((g) => (
              <div
                key={g.id}
                className="bg-[#0a0c0f] border border-[#1e2330] rounded-md px-3.5 py-2.5 flex items-start gap-2.5"
              >
                <div className="mt-0.5">
                  <StatusIcon status={g.status} />
                </div>
                <div className="min-w-0">
                  <p className="text-xs font-semibold text-[#e8e8ea] font-mono">{g.label}</p>
                  <p className="text-[11px] text-[#8e95a5] mt-0.5 leading-snug">{g.detail}</p>
                </div>
              </div>
            ))}
          </div>

          {latestEval && latestEval.chandelier_updates && latestEval.chandelier_updates.length > 0 && (
            <div className="bg-[#0a0c0f] border border-[#38bdf8]/30 rounded-md p-3 flex flex-col gap-1 font-mono text-[11px]">
              <span className="text-[#38bdf8] font-bold">
                H1 CHANDELIER TRAILING UPDATES ({latestEval.chandelier_updates.length})
              </span>
              {latestEval.chandelier_updates.map((u) => (
                <div key={u.ticket_id} className="text-[#c8ccd4]">
                  • #{u.ticket_id} ({u.strat_id}): SL ${safeFixed(u.old_sl, 2)} → ${safeFixed(u.new_sl, 2)} (Best ${safeFixed(u.chand_best, 2)}, ATR ${safeFixed(u.atr14, 2)})
                </div>
              ))}
            </div>
          )}

          {/* Step 2: Simple Strategy-by-Strategy Verdict List */}
          {stratList.length > 0 && (
            <div className="flex flex-col gap-2">
              <div className="flex items-center justify-between flex-wrap gap-2">
                <span className="text-[10px] font-mono uppercase tracking-widest text-[#8e95a5]">
                  Step-by-Step Verdict for All {stratList.length} Locked AQ-Live Bots
                </span>
                <button
                  onClick={() => setShowWaiting((v) => !v)}
                  className="text-[10px] font-mono text-[#38bdf8] hover:underline cursor-pointer"
                >
                  {showWaiting ? `Hide idle (${waitingRows.length} No Setup)` : `Show idle (${waitingRows.length} No Setup)`}
                </button>
              </div>

              <div className="bg-[#0a0c0f] border border-[#1e2330] rounded-lg divide-y divide-[#181b22] overflow-hidden">
                {orderedRows.map((st) => {
                  const exec = execByStrat.get(st.id)
                  const riskReason = rejectedMap[st.id]
                  const hasPattern = st.raw_signal !== 'NONE'
                  const isFilterBlocked = !exec && !riskReason && st.status !== 'READY' && st.status !== 'NO_PATTERN'

                  let badgeCls = 'bg-white/5 text-[#6b7280] border-[#1e2330]'
                  let badgeTxt = 'WAITING'
                  let verdictText = explainLiveRule(st.status)

                  if (exec) {
                    badgeCls = 'bg-[#22c55e]/15 text-[#22c55e] border-[#22c55e]/30'
                    badgeTxt = `OPENED #${exec.ticket_id}`
                    verdictText = `Passed all rules → ${exec.direction} ${safeFixed(exec.lots, 2)}L @ $${safeFixed(exec.fill_price, 2)} (SL $${safeFixed(exec.initial_sl, 2)} · TP $${safeFixed(exec.tp_price, 2)} · rscale=${safeFixed(exec.rscale ?? 1.0, 2)})`
                  } else if (riskReason) {
                    badgeCls = 'bg-[#ef4444]/15 text-[#ef4444] border-[#ef4444]/30'
                    badgeTxt = 'BLOCKED (RISK)'
                    verdictText = explainLiveRule(riskReason)
                  } else if (st.status === 'READY') {
                    badgeCls = 'bg-[#38bdf8]/15 text-[#38bdf8] border-[#38bdf8]/30'
                    badgeTxt = 'PASSED FILTER'
                    verdictText = 'Strategy filters passed; awaiting risk / fresh-bar slot check'
                  } else if (isFilterBlocked) {
                    badgeCls = 'bg-[#f59e0b]/15 text-[#f59e0b] border-[#f59e0b]/30'
                    badgeTxt = st.status.startsWith('STALE_BAR') || st.status.startsWith('ALREADY_EVALUATED') ? 'DIAGNOSTIC' : 'BLOCKED (FILTER)'
                    verdictText = explainLiveRule(st.status)
                  }

                  return (
                    <div
                      key={st.id}
                      className="px-3.5 py-2.5 flex flex-col md:flex-row md:items-center justify-between gap-2 text-xs"
                    >
                      <div className="flex items-center gap-2 min-w-0">
                        <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-white/5 text-[#8e95a5] shrink-0">
                          P{st.priority_rank}
                        </span>
                        <span className="font-mono font-bold text-white truncate">{st.id}</span>
                        <span
                          className={`text-[10px] font-mono px-1.5 py-0.5 rounded shrink-0 ${
                            st.raw_signal === 'BUY'
                              ? 'bg-[#22c55e]/15 text-[#22c55e]'
                              : st.raw_signal === 'SELL'
                              ? 'bg-[#ef4444]/15 text-[#ef4444]'
                              : 'bg-white/5 text-[#6b7280]'
                          }`}
                        >
                          {hasPattern ? `${st.raw_signal} Setup` : 'No Setup'}
                        </span>
                      </div>

                      <div className="flex items-center gap-2.5 md:justify-end min-w-0">
                        <span className="text-[11px] text-[#c8ccd4] truncate">{verdictText}</span>
                        <span className={`text-[10px] font-mono font-bold px-2 py-0.5 rounded border shrink-0 ${badgeCls}`}>
                          {badgeTxt}
                        </span>
                      </div>
                    </div>
                  )
                })}
              </div>
            </div>
          )}

          {evalHistory.length > 0 && (
            <div className="pt-1 border-t border-[#181b22]">
              <button
                onClick={() => setShowHistory((v) => !v)}
                className="text-[11px] font-mono text-[#8e95a5] hover:text-white flex items-center gap-1.5 cursor-pointer"
              >
                {showHistory ? <ChevronUp size={12} /> : <ChevronDown size={12} />}
                {showHistory ? 'Hide Recent Scans' : `Show Recent Scans (${evalHistory.length})`}
              </button>

              {showHistory && (
                <div className="mt-2 max-h-52 overflow-y-auto flex flex-col gap-1.5 font-mono text-[11px]">
                  {evalHistory.slice(0, 15).map((ev, i) => (
                    <div
                      key={`${ev.timestamp || i}-${i}`}
                      className="bg-[#0a0c0f] border border-[#1e2330] rounded px-3 py-2 flex items-center justify-between gap-3"
                    >
                      <span className="text-[#8e95a5] shrink-0">{formatUtcShort(ev.timestamp)}</span>
                      <span className="text-[#c8ccd4] truncate">{ev.reason_detail || ev.reason_code || 'No Trigger'}</span>
                      <span
                        className={`px-1.5 py-0.5 rounded text-[10px] font-bold shrink-0 ${
                          ev.decision === 'TRADE_EXECUTED'
                            ? 'bg-[#22c55e]/15 text-[#22c55e]'
                            : ev.decision === 'REJECTED'
                            ? 'bg-[#ef4444]/15 text-[#ef4444]'
                            : 'bg-white/5 text-[#6b7280]'
                        }`}
                      >
                        {ev.decision || 'NO_SIGNAL'}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </>
      )}
    </div>
  )
}

export default EvalStepCard
