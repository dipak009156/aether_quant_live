import React, { useState } from 'react'
import { Download, Search, BookOpen, RotateCcw, CheckCircle2 } from 'lucide-react'
import { TradeRecord } from '../../types'
import { safeFixed } from '../../utils/format'

interface JournalProps {
  trades: TradeRecord[]
  onExportCSV?: () => void
}

const RESET_KEY = 'aq_live_journal_reset_at'

export const Journal: React.FC<JournalProps> = ({ trades, onExportCSV }) => {
  const [filter, setFilter] = useState<'ALL' | 'WINS' | 'BE' | 'LOSSES'>('ALL')
  const [search, setSearch] = useState('')
  const [confirmReset, setConfirmReset] = useState(false)
  const [, setResetTick] = useState(0)

  const storedReset = localStorage.getItem(RESET_KEY)
  const resetAt: Date | null = storedReset ? new Date(storedReset) : null

  const isBeTrade = (t: TradeRecord) => {
    const reason = (t.exit_reason || '').trim().toUpperCase()
    return reason === 'BE' || reason.startsWith('BE_') || (Number(t.realized_r) || 0) === 0
  }

  const sortedTrades = trades
    .slice()
    .sort((a, b) => new Date(b.entry_time || 0).getTime() - new Date(a.entry_time || 0).getTime())

  const activeTrades = resetAt
    ? sortedTrades.filter((t) => new Date(t.entry_time || 0) >= resetAt)
    : sortedTrades
  const activeBes = activeTrades.filter((t) => isBeTrade(t))
  const activeWins = activeTrades.filter((t) => !isBeTrade(t) && (t.realized_r || 0) > 0)
  const activeLosses = activeTrades.filter((t) => !isBeTrade(t) && (t.realized_r || 0) < 0)

  const totalTaken = activeTrades.length
  const winRate = totalTaken > 0 ? safeFixed((activeWins.length / totalTaken) * 100, 1, '0.0') : '0.0'
  const netRNum = activeTrades.reduce((s, t) => s + (Number(t.realized_r) || 0), 0)
  const netUsdNum = activeTrades.reduce((s, t) => s + (Number(t.realized_pnl_usd) || 0), 0)
  const netR = safeFixed(netRNum, 2, '0.00')
  const netUsd = safeFixed(netUsdNum, 2, '0.00')

  let displayed = sortedTrades
  if (filter === 'WINS') displayed = sortedTrades.filter((t) => !isBeTrade(t) && (t.realized_r || 0) > 0)
  if (filter === 'BE') displayed = sortedTrades.filter((t) => isBeTrade(t))
  if (filter === 'LOSSES') displayed = sortedTrades.filter((t) => !isBeTrade(t) && (t.realized_r || 0) < 0)
  if (search.trim()) {
    const q = search.toLowerCase()
    displayed = displayed.filter(
      (t) =>
        (t.trade_id && t.trade_id.toLowerCase().includes(q)) ||
        (t.strat_id && t.strat_id.toLowerCase().includes(q)) ||
        (t.exit_reason && t.exit_reason.toLowerCase().includes(q)) ||
        (t.direction && t.direction.toLowerCase().includes(q))
    )
  }

  const handleReset = () => {
    if (!confirmReset) {
      setConfirmReset(true)
      return
    }
    localStorage.setItem(RESET_KEY, new Date().toISOString())
    setConfirmReset(false)
    setResetTick((t) => t + 1)
  }

  const exportCSV = () => {
    if (onExportCSV) {
      onExportCSV()
      return
    }
    if (activeTrades.length === 0) {
      alert('No trades after reset to export yet.')
      return
    }
    const headers = Object.keys(activeTrades[0]).join(',')
    const rows = activeTrades.map((t) => Object.values(t).join(',')).join('\n')
    const blob = new Blob([headers + '\n' + rows], { type: 'text/csv' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `aq_live_trades_${new Date().toISOString().slice(0, 10)}.csv`
    a.click()
  }

  const renderOutcomeBadge = (reasonRaw?: string, rVal: number = 0) => {
    const r = (reasonRaw || (rVal > 0 ? 'TP' : rVal < 0 ? 'SL' : 'BE')).toUpperCase()
    if (r === 'TRAIL' || r.includes('TRAIL') || r.includes('CHAND')) {
      return <span className="text-[10px] px-2 py-0.5 rounded font-bold font-mono bg-[#38bdf8]/15 text-[#38bdf8] border border-[#38bdf8]/30">CHANDELIER</span>
    }
    if (r.includes('SHIELD')) {
      return <span className="text-[10px] px-2 py-0.5 rounded font-bold font-mono bg-[#f59e0b]/15 text-[#f59e0b] border border-[#f59e0b]/30">{r}</span>
    }
    if (r === 'TP' || r.includes('TP')) {
      return <span className="text-[10px] px-2 py-0.5 rounded font-bold font-mono bg-[#22c55e]/15 text-[#22c55e] border border-[#22c55e]/30">TP TARGET</span>
    }
    if (r === 'BE' || r.includes('BE')) {
      return <span className="text-[10px] px-2 py-0.5 rounded font-bold font-mono bg-[#D4AF37]/15 text-[#D4AF37] border border-[#D4AF37]/30">NET BE</span>
    }
    if (r === 'SL' || r.includes('SL') || r.includes('LOSS')) {
      return <span className="text-[10px] px-2 py-0.5 rounded font-bold font-mono bg-[#ef4444]/15 text-[#ef4444] border border-[#ef4444]/30">STOP LOSS</span>
    }
    return <span className="text-[10px] px-2 py-0.5 rounded font-bold font-mono text-text-muted">{r}</span>
  }

  return (
    <div className="flex flex-col gap-6 max-w-[1600px] mx-auto select-none pb-12 font-exo">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-border pb-4">
        <div>
          <div className="flex items-center gap-2.5">
            <BookOpen size={22} className="text-primary" />
            <h1 className="text-2xl font-bold text-text tracking-wide font-zilla">
              AQ-LIVE TRADES JOURNAL // MT5 AUDIT LEDGER
            </h1>
          </div>
          <p className="text-xs text-text-muted mt-1 font-exo">
            Synchronous MetaTrader 5 trade ledger recording Opt4 Funded-Shield &amp; Hydrogen C5 executions, realized R-multiples, Net BE moves, and H1 Chandelier exits.
          </p>
        </div>

        <div className="flex items-center gap-3 flex-wrap">
          <div className="flex items-center gap-1 bg-surface border border-border rounded-lg p-1">
            <button
              onClick={() => setFilter('ALL')}
              className={`px-3 py-1 rounded text-xs font-mono font-semibold transition-all cursor-pointer ${
                filter === 'ALL' ? 'bg-primary/10 text-primary border border-primary/20' : 'text-text-muted hover:text-text'
              }`}
            >
              ALL ({totalTaken})
            </button>
            <button
              onClick={() => setFilter('WINS')}
              className={`px-3 py-1 rounded text-xs font-mono font-semibold transition-all cursor-pointer ${
                filter === 'WINS' ? 'bg-success/10 text-success border border-success/20' : 'text-text-muted hover:text-text'
              }`}
            >
              WINS ({activeWins.length})
            </button>
            <button
              onClick={() => setFilter('BE')}
              className={`px-3 py-1 rounded text-xs font-mono font-semibold transition-all cursor-pointer ${
                filter === 'BE' ? 'bg-[#D4AF37]/10 text-[#D4AF37] border border-[#D4AF37]/20' : 'text-text-muted hover:text-text'
              }`}
            >
              BE ({activeBes.length})
            </button>
            <button
              onClick={() => setFilter('LOSSES')}
              className={`px-3 py-1 rounded text-xs font-mono font-semibold transition-all cursor-pointer ${
                filter === 'LOSSES' ? 'bg-danger/10 text-danger border border-danger/20' : 'text-text-muted hover:text-text'
              }`}
            >
              LOSSES ({activeLosses.length})
            </button>
          </div>

          <button
            onClick={handleReset}
            onBlur={() => setConfirmReset(false)}
            className={`flex items-center gap-1.5 px-3 py-1.5 border rounded-lg text-xs font-semibold font-mono transition-all cursor-pointer ${
              confirmReset
                ? 'bg-danger/10 border-danger text-danger'
                : 'bg-surface hover:bg-surface-hover border-border hover:border-danger/50 text-text-muted hover:text-danger'
            }`}
          >
            <RotateCcw size={12} />
            {confirmReset ? 'CONFIRM RESET?' : 'RESET VIEW'}
          </button>

          <button
            onClick={exportCSV}
            className="flex items-center gap-1.5 px-3 py-1.5 bg-surface hover:bg-surface-hover border border-border hover:border-primary/50 text-text rounded-lg text-xs font-semibold font-mono transition-all cursor-pointer"
          >
            <Download size={13} className="text-primary" />
            CSV
          </button>
        </div>
      </div>

      {/* KPI Cards */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4 font-mono">
        <div className="bg-surface border border-border rounded-xl p-4 flex flex-col gap-1 shadow-sm">
          <span className="text-[10px] text-text-muted uppercase font-exo font-semibold">TOTAL CLOSED TRADES</span>
          <span className="text-2xl font-bold text-text">{totalTaken}</span>
        </div>
        <div className="bg-surface border border-border rounded-xl p-4 flex flex-col gap-1 shadow-sm">
          <span className="text-[10px] text-text-muted uppercase font-exo font-semibold">WIN RATE</span>
          <span className="text-2xl font-bold text-success">{winRate}%</span>
        </div>
        <div className="bg-surface border border-border rounded-xl p-4 flex flex-col gap-1 shadow-sm">
          <span className="text-[10px] text-text-muted uppercase font-exo font-semibold">NET R-MULTIPLE</span>
          <span className="text-2xl font-bold text-primary">{netRNum >= 0 ? '+' : ''}{netR} R</span>
        </div>
        <div className="bg-surface border border-border rounded-xl p-4 flex flex-col gap-1 shadow-sm">
          <span className="text-[10px] text-text-muted uppercase font-exo font-semibold">REALIZED P&amp;L (USD)</span>
          <span className={`text-2xl font-bold ${netUsdNum >= 0 ? 'text-success' : 'text-danger'}`}>
            {netUsdNum >= 0 ? '+' : ''}${netUsd}
          </span>
        </div>
      </div>

      {/* Search */}
      {sortedTrades.length > 0 && (
        <div className="flex items-center gap-2 bg-surface border border-border rounded-lg px-3 py-2 max-w-sm">
          <Search size={14} className="text-text-muted" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search ID, strategy, outcome, direction..."
            className="bg-transparent border-none outline-none text-xs text-text placeholder-text-muted w-full font-mono"
          />
        </div>
      )}

      {/* Ledger Table */}
      {sortedTrades.length === 0 ? (
        <div className="bg-surface border border-border rounded-xl p-10 flex flex-col items-center justify-center text-center gap-4 shadow-sm">
          <div className="w-16 h-16 rounded-full border border-primary/30 bg-primary/5 flex items-center justify-center">
            <BookOpen size={26} className="text-primary" />
          </div>
          <div className="flex flex-col gap-1.5 max-w-md">
            <h3 className="text-lg font-bold text-text font-zilla">NO CLOSED TRADES RECORDED YET</h3>
            <p className="text-xs text-text-muted leading-relaxed font-exo">
              Every closed AQ-Live Opt4 Funded-Shield and Hydrogen C5 order is reconciled directly from MT5 deal history into <span className="font-mono text-text">trade_ledger.csv</span>.
            </p>
          </div>
          <div className="flex items-center gap-3 text-xs font-mono text-text-muted border-t border-border/60 pt-4 mt-2">
            <span className="flex items-center gap-1.5 text-success"><CheckCircle2 size={13} /> MT5 Deal Reconciliation</span>
            <span>•</span>
            <span>Ledger: <strong className="text-text">data/trade_ledger.csv</strong></span>
            <span>•</span>
            <span>Broker: <strong className="text-primary">MetaTrader 5</strong></span>
          </div>
        </div>
      ) : (
        <div className="bg-surface border border-border rounded-xl overflow-hidden shadow-sm">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs font-mono border-collapse">
              <thead>
                <tr className="bg-background border-b border-border text-[10px] uppercase text-text-muted">
                  {['ID', 'STRATEGY', 'DIR', 'ENTRY TIME', 'LOTS', 'ENTRY', 'EXIT', 'OUTCOME', 'NET R', 'P&L'].map((h) => (
                    <th key={h} className="py-3 px-4 font-exo font-semibold">{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-border/30 text-text">
                {displayed.length === 0 ? (
                  <tr>
                    <td colSpan={10} className="py-8 px-4 text-center text-text-muted font-exo">
                      No trades matching current filter.
                    </td>
                  </tr>
                ) : (
                  displayed.map((t, idx) => {
                    const entryDate = t.entry_time ? new Date(t.entry_time) : null
                    const isPreReset = resetAt !== null && entryDate !== null && entryDate < resetAt
                    const rVal = Number(t.realized_r) || 0
                    const pnlVal = Number(t.realized_pnl_usd) || 0
                    const isBe = isBeTrade(t)
                    const isWin = !isBe && rVal > 0
                    const isLoss = !isBe && rVal < 0
                    const rColor = isWin ? 'text-primary font-bold' : isBe ? 'text-[#D4AF37] font-bold' : isLoss ? 'text-danger font-bold' : 'text-text-muted font-bold'
                    const exitPx = Number(t.exit_price || 0)

                    return (
                      <tr key={t.trade_id || `${idx}`} className={`hover:bg-surface-hover/50 transition-colors ${isPreReset ? 'opacity-35' : ''}`}>
                        <td className="py-3 px-4 font-bold text-text">#{t.trade_id || t.ticket_id || '---'}</td>
                        <td className="py-3 px-4 text-text-muted">{t.strat_id || t.strat_name || 'AQ-LIVE'}</td>
                        <td className={`py-3 px-4 font-bold ${t.direction === 'BUY' ? 'text-success' : 'text-danger'}`}>{t.direction}</td>
                        <td className="py-3 px-4 text-text-muted">{(t.entry_time || '').replace('T', ' ').slice(0, 19)}</td>
                        <td className="py-3 px-4">{safeFixed(t.lots ?? 0.01, 2)}</td>
                        <td className="py-3 px-4">{safeFixed(t.entry_price, 2)}</td>
                        <td className="py-3 px-4">{exitPx > 0 ? safeFixed(exitPx, 2) : '---'}</td>
                        <td className="py-3 px-4">{renderOutcomeBadge(t.exit_reason, rVal)}</td>
                        <td className={`py-3 px-4 ${rColor}`}>{rVal >= 0 ? '+' : ''}{safeFixed(rVal, 2)} R</td>
                        <td className={`py-3 px-4 font-bold ${isWin ? 'text-success' : isLoss ? 'text-danger' : 'text-text'}`}>
                          {pnlVal >= 0 ? '+' : ''}${safeFixed(pnlVal, 2)}
                        </td>
                      </tr>
                    )
                  })
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  )
}

export default Journal
