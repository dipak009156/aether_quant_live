import React from 'react'
import { Crosshair, Zap, AlertOctagon, Clock } from 'lucide-react'
import { ActivePosition, AccountInfo, PreflightHealth, RiskProfile } from '../../types'
import { safeFixed } from '../../utils/format'

interface PositionsProps {
  position: ActivePosition | null
  positions?: ActivePosition[]
  account: AccountInfo | null
  riskProfile?: RiskProfile | null
  preflight?: PreflightHealth | null
  bid: number
  ask: number
  spread: number
  symbol: string
  onTriggerScan: () => void
  onEmergencyClose: () => void
}

interface SinglePositionCardProps {
  position: ActivePosition
  symbol: string
  bid: number
  ask: number
  onEmergencyClose: () => void
}

const SinglePositionCard: React.FC<SinglePositionCardProps> = ({
  position,
  symbol,
  bid,
  ask,
  onEmergencyClose,
}) => {
  const currentPrice = position.current_price || (position.direction === 'BUY' ? bid : ask)
  const initLots = position.initial_lots ?? position.total_lots ?? position.lots ?? 0.01
  const remLots = position.lots ?? position.total_lots ?? 0.01
  const floatingPnl = position.floating_pnl_usd ?? position.realized_pnl_usd ?? 0
  const isChandelier = position.trail_mode === 'H1_CHANDELIER'
  const isOpt4Be = position.be_excursion_r !== null && position.be_excursion_r !== undefined

  return (
    <div className="bg-[#0d0f12] border border-[#38bdf8]/40 rounded-xl p-5 shadow-[0_0_20px_rgba(56,189,248,0.08)] flex flex-col gap-5 select-none font-exo">
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 border-b border-[#181b22] pb-4">
        <div className="flex items-center gap-3">
          <span className={`px-4 py-1.5 rounded-lg text-base font-bold tracking-wider font-mono border ${
            position.direction === 'BUY'
              ? 'bg-[#22c55e]/15 text-[#22c55e] border-[#22c55e]/40'
              : 'bg-[#ef4444]/15 text-[#ef4444] border-[#ef4444]/40'
          }`}>
            {position.direction} {symbol}
          </span>

          <div className="flex flex-col">
            <div className="flex items-center gap-2 flex-wrap">
              <span className="text-xs text-white font-mono font-bold">
                {position.strat_id || position.strat_name || 'AQ-LIVE'} ({position.tf || 'H1'}) · #{position.ticket_id || position.position_id}
              </span>
              <span className="text-[10px] font-mono font-bold px-2 py-0.5 rounded bg-[#38bdf8]/15 text-[#38bdf8] border border-[#38bdf8]/30 uppercase">
                {isChandelier
                  ? 'H1 2.8x ATR CHANDELIER (3.0R TP)'
                  : isOpt4Be
                  ? 'OPT4 SHIELD (+1.5R BE · 1.25x TP)'
                  : 'C5 NATIVE FIXED SL/TP'}
              </span>
            </div>
            <span className="text-[11px] text-[#555b6a] flex items-center gap-1 font-mono mt-0.5">
              <Clock size={11} className="text-[#38bdf8]" />
              Entry: {position.entry_time.replace('T', ' ').slice(0, 19)} UTC · rscale={safeFixed(position.rscale ?? 1.0, 2)}
            </span>
          </div>
        </div>

        <div className="flex items-center gap-6 font-mono">
          <div className="flex flex-col text-right">
            <span className="text-[10px] text-[#555b6a] uppercase tracking-wider">FLOATING R-MULTIPLE</span>
            <span className={`text-2xl font-bold ${(position.floating_r || 0) >= 0 ? 'text-[#22c55e]' : 'text-[#ef4444]'}`}>
              {(position.floating_r || 0) >= 0 ? '+' : ''}{safeFixed(position.floating_r, 2)} R
            </span>
          </div>

          <div className="h-8 w-px bg-[#1e2330]" />

          <div className="flex flex-col text-right">
            <span className="text-[10px] text-[#555b6a] uppercase tracking-wider">FLOATING P&amp;L</span>
            <span className={`text-2xl font-bold ${floatingPnl >= 0 ? 'text-[#22c55e]' : 'text-[#ef4444]'}`}>
              {floatingPnl >= 0 ? '+' : ''}${safeFixed(floatingPnl, 2)} USD
            </span>
          </div>
        </div>
      </div>

      {/* Metrics Grid */}
      <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-3 font-mono text-xs">
        <div className="bg-[#0a0c0f] border border-[#1e2330] rounded-lg p-3 flex flex-col gap-1">
          <span className="text-[10px] text-[#555b6a] uppercase">ENTRY PRICE</span>
          <span className="text-base font-bold text-white">${safeFixed(position.entry_price, 2)}</span>
          <span className="text-[9px] text-[#555b6a]">Closed {position.tf || 'H1'} Trigger</span>
        </div>

        <div className="bg-[#0a0c0f] border border-[#1e2330] rounded-lg p-3 flex flex-col gap-1">
          <span className="text-[10px] text-[#555b6a] uppercase">CURRENT PRICE</span>
          <span className="text-base font-bold text-[#38bdf8]">${safeFixed(currentPrice, 2)}</span>
          <span className="text-[9px] text-[#555b6a]">{position.direction === 'BUY' ? 'Bid' : 'Ask'} (Peak +{safeFixed(position.peak_r || 0, 2)}R)</span>
        </div>

        <div className="bg-[#0a0c0f] border border-[#1e2330] rounded-lg p-3 flex flex-col gap-1">
          <span className="text-[10px] text-[#555b6a] uppercase">CURRENT STOP LOSS</span>
          <span className={`text-base font-bold ${position.is_risk_free || isChandelier ? 'text-[#22c55e]' : 'text-[#ef4444]'}`}>
            ${safeFixed(position.current_sl || position.initial_sl, 2)}
          </span>
          <span className="text-[9px] text-[#555b6a]">Initial: ${safeFixed(position.initial_sl, 2)}</span>
        </div>

        <div className="bg-[#0a0c0f] border border-[#1e2330] rounded-lg p-3 flex flex-col gap-1">
          <span className="text-[10px] text-[#555b6a] uppercase">RISK UNIT ($R)</span>
          <span className="text-base font-bold text-white">${safeFixed(position.stop_distance_usd, 2)}</span>
          <span className="text-[9px] text-[#555b6a]">ATR-Calibrated Stop</span>
        </div>

        <div className="bg-[#0a0c0f] border border-[#1e2330] rounded-lg p-3 flex flex-col gap-1">
          <span className="text-[10px] text-[#555b6a] uppercase">POSITION VOLUME</span>
          <span className="text-base font-bold text-[#38bdf8]">{safeFixed(remLots, 2)} Lots</span>
          <span className="text-[9px] text-[#555b6a]">Size w/ 0.01 Floor (Init {safeFixed(initLots, 2)}L)</span>
        </div>

        <div className="bg-[#0a0c0f] border border-[#1e2330] rounded-lg p-3 flex flex-col gap-1">
          <span className="text-[10px] text-[#555b6a] uppercase">PROTECTION STATE</span>
          <span className={`text-base font-bold ${
            position.is_risk_free || position.be_sl_modified ? 'text-[#22c55e]' : isChandelier ? 'text-[#38bdf8]' : 'text-[#8e95a5]'
          }`}>
            {isChandelier ? 'CHANDELIER' : !isOpt4Be ? 'FIXED TP' : position.is_risk_free || position.be_sl_modified ? 'BE ARMED ✓' : 'OPEN RUNNER'}
          </span>
          <span className="text-[9px] text-[#D4AF37]">
            {isChandelier
              ? `Best $${safeFixed(position.chand_best ?? position.entry_price, 2)}`
              : !isOpt4Be
              ? 'No BE Move'
              : `BE: $${safeFixed(position.break_even_price, 2)}`}
          </span>
        </div>
      </div>

      {/* Stage Strip */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-3 font-mono">
        <div className="bg-[#0a0c0f] border border-[#1e2330] rounded-lg p-4 flex flex-col justify-between gap-2">
          <div className="flex items-center justify-between">
            <span className="text-xs font-bold text-white font-exo">
              {isChandelier
                ? 'STAGE 1 — H1-CLOSE 2.8x ATR CHANDELIER TRAILING'
                : !isOpt4Be
                ? 'STAGE 1 — NATIVE FIXED STOP LOSS (NO BE MOVE)'
                : `STAGE 1 — OPT4 NET BREAK-EVEN (+${safeFixed(position.be_excursion_r, 1)}R)`}
            </span>
            <span className={`text-[10px] px-2 py-0.5 rounded font-bold ${
              isChandelier
                ? 'bg-[#38bdf8]/15 text-[#38bdf8] border border-[#38bdf8]/30'
                : !isOpt4Be
                ? 'bg-white/5 text-[#8e95a5] border border-[#1e2330]'
                : position.is_risk_free || position.be_sl_modified
                ? 'bg-[#22c55e]/15 text-[#22c55e] border border-[#22c55e]/30'
                : 'bg-[#38bdf8]/10 text-[#38bdf8] border border-[#38bdf8]/20'
            }`}>
              {isChandelier
                ? 'TRAILING ON H1'
                : !isOpt4Be
                ? 'FIXED SL'
                : position.is_risk_free || position.be_sl_modified
                ? 'BE PROTECTED'
                : `ARMED @ +${safeFixed(position.be_excursion_r, 1)}R`}
            </span>
          </div>
          <p className="text-[11px] text-[#8e95a5] font-exo">
            {isChandelier
              ? `Tightens SL monotonically on each subsequent closed H1 candle using peak extreme -/+ 2.8x H1 Wilder ATR (current best $${safeFixed(position.chand_best ?? position.entry_price, 2)}).`
              : !isOpt4Be
              ? `${position.strat_id} executes untouched between native broker SL and native TP.`
              : `Shifts 100% SL to Net BE ($${safeFixed(position.break_even_price, 2)}) once peak excursion reaches +${safeFixed(position.be_excursion_r, 1)}R.`}
          </p>
        </div>

        <div className="bg-[#0a0c0f] border border-[#1e2330] rounded-lg p-4 flex flex-col justify-between gap-2">
          <div className="flex items-center justify-between">
            <span className="text-xs font-bold text-white font-exo">STAGE 2 — NATIVE BROKER TAKE PROFIT</span>
            <span className="text-[10px] px-2 py-0.5 rounded font-bold bg-[#38bdf8]/15 text-[#38bdf8] border border-[#38bdf8]/30">
              ${safeFixed(position.tp_price, 2)}
            </span>
          </div>
          <p className="text-[11px] text-[#8e95a5] font-exo">
            Server-side Take Profit attached on MT5 ({isChandelier ? '6.0x ATR / 3.0R cap' : isOpt4Be ? '1.25x Opt4 scaled TP' : 'Native Hydrogen C5 TP'}).
          </p>
        </div>
      </div>

      {/* Emergency Close Control */}
      <div className="pt-1">
        <button
          onClick={() => {
            if (confirm(`Close ticket #${position.ticket_id} immediately at market?`)) {
              onEmergencyClose()
            }
          }}
          className="w-full py-3 bg-[#ef4444]/15 hover:bg-[#ef4444] text-[#ef4444] hover:text-white border border-[#ef4444]/40 hover:border-[#ef4444] rounded-lg text-xs font-bold tracking-wider font-mono flex items-center justify-center gap-2 transition-all shadow-[0_0_15px_rgba(239,68,68,0.15)] cursor-pointer"
        >
          <AlertOctagon size={16} />
          EMERGENCY: CLOSE POSITION #{position.ticket_id || position.position_id} AT MARKET
        </button>
      </div>
    </div>
  )
}

export const Positions: React.FC<PositionsProps> = ({
  position,
  positions,
  riskProfile,
  bid,
  ask,
  symbol,
  onTriggerScan,
  onEmergencyClose,
}) => {
  const allPositions = positions && positions.length > 0 ? positions : (position ? [position] : [])
  const isPosActive = allPositions.length > 0

  return (
    <div className="flex flex-col gap-6 max-w-[1500px] mx-auto select-none pb-12 font-exo">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-[#181b22] pb-4">
        <div>
          <div className="flex items-center gap-2.5">
            <Crosshair size={22} className="text-[#38bdf8]" />
            <h1 className="text-2xl font-bold text-white tracking-wide font-zilla">
              LIVE PORTFOLIO POSITIONS // {riskProfile?.portfolio_model || 'AQ_LIVE_GROWTH_MAX5'}
            </h1>
          </div>
          <p className="text-xs text-[#8e95a5] mt-1 font-exo">
            AQ-Live Personal Execution: Max {riskProfile?.max_open_positions ?? 5} Open / {riskProfile?.max_same_dir_positions ?? 3} Same-Dir · Hedging ON · {safeFixed(riskProfile?.live_risk_pct ?? 1.5, 2)}% Compounding Risk.
          </p>
        </div>

        <div className="flex items-center gap-3">
          <button
            onClick={onTriggerScan}
            className="flex items-center gap-1.5 px-3 py-1.5 bg-[#101318] hover:bg-[#181b22] border border-[#1e2330] rounded-lg text-xs font-mono text-[#c8ccd4] transition-colors cursor-pointer"
          >
            <Zap size={13} className="text-[#22c55e]" />
            Check H1/H4 Sync
          </button>
        </div>
      </div>

      {isPosActive ? (
        <div className="flex flex-col gap-6">
          {allPositions.map((pos) => (
            <SinglePositionCard
              key={pos.position_id || pos.ticket_id}
              position={pos}
              symbol={symbol}
              bid={bid}
              ask={ask}
              onEmergencyClose={onEmergencyClose}
            />
          ))}
        </div>
      ) : (
        <div className="bg-[#0d0f12] border border-[#1a1d24] rounded-xl p-12 flex flex-col items-center justify-center text-center gap-4">
          <div className="w-14 h-14 rounded-full bg-[#101318] border border-[#1e2330] flex items-center justify-center text-[#555b6a]">
            <Crosshair size={26} />
          </div>
          <div className="flex flex-col gap-1">
            <h3 className="text-base font-bold text-white font-zilla">ZERO OPEN PORTFOLIO EXPOSURE</h3>
            <p className="text-xs text-[#8e95a5] max-w-md font-exo">
              No active trades on MetaTrader 5. Engine evaluates closed H1 &amp; H4 candles across all {riskProfile?.active_strategies_count || 12} locked AQ-Live strategies.
            </p>
          </div>
          <button
            onClick={onTriggerScan}
            className="px-4 py-2 bg-[#38bdf8] hover:brightness-110 text-black font-bold text-xs tracking-wider rounded-lg transition-all font-mono uppercase cursor-pointer"
          >
            TRIGGER H1/H4 EVALUATION
          </button>
        </div>
      )}
    </div>
  )
}

export default Positions
