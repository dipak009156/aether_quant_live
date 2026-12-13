import React, { useState, useEffect, useCallback } from 'react'
import { Sidebar } from './components/layout/Sidebar'
import { TopBar } from './components/layout/TopBar'
import { Dashboard } from './pages/Dashboard/Dashboard'
import { Positions } from './pages/Positions/Positions'
import { Journal } from './pages/Journal/Journal'
import { Windows } from './pages/Windows/Windows'
import { Strategy } from './pages/Strategy/Strategy'
import {
  AccountInfo,
  PreflightHealth,
  EvaluationResult,
  ActivePosition,
  TradeRecord,
  RiskProfile,
} from './types'

export const App: React.FC = () => {
  const [activeTab, setActiveTab] = useState<string>('dashboard')

  const [account, setAccount] = useState<AccountInfo | null>(null)
  const [riskProfile, setRiskProfile] = useState<RiskProfile | null>(null)
  const [preflight, setPreflight] = useState<PreflightHealth | null>(null)
  const [latestEval, setLatestEval] = useState<EvaluationResult | null>(null)
  const [evalHistory, setEvalHistory] = useState<EvaluationResult[]>([])
  const [position, setPosition] = useState<ActivePosition | null>(null)
  const [positions, setPositions] = useState<ActivePosition[]>([])
  const [trades, setTrades] = useState<TradeRecord[]>([])

  const [bid, setBid] = useState<number>(0)
  const [ask, setAsk] = useState<number>(0)
  const [spread, setSpread] = useState<number>(0)
  const [symbol, setSymbol] = useState<string>('XAUUSD')
  const [macroAlignment, setMacroAlignment] = useState<string>('—')

  const [utcTime, setUtcTime] = useState<string>('--:--:--')
  const [candleCountdown, setCandleCountdown] = useState<string>('--m --s')

  useEffect(() => {
    const updateClocks = () => {
      const now = new Date()
      setUtcTime(now.toISOString().slice(11, 19))

      const curM = now.getUTCMinutes()
      const curS = now.getUTCSeconds()
      const totalSec = curM * 60 + curS
      const h1Sec = 60 * 60

      const remain = (h1Sec - (totalSec % h1Sec)) % h1Sec || h1Sec
      const bMin = Math.floor(remain / 60)
      const bSec = remain % 60
      setCandleCountdown(`${String(bMin).padStart(2, '0')}m ${String(bSec).padStart(2, '0')}s`)
    }

    updateClocks()
    const timer = setInterval(updateClocks, 1000)
    return () => clearInterval(timer)
  }, [])

  const deriveMacroLabel = (ev?: EvaluationResult | null): string => {
    const diag = ev?.diagnostics
    if (!diag || !diag.ready) return '—'
    const d1 = diag.d1_bias || '?'
    const h4 = diag.h4_bias || '?'
    if (d1 === 'BULL' && h4 === 'BULL') return 'D1/H4 BULLISH'
    if (d1 === 'BEAR' && h4 === 'BEAR') return 'D1/H4 BEARISH'
    return `D1 ${d1} / H4 ${h4}`
  }

  const fetchStatus = useCallback(async () => {
    try {
      const res = await fetch('/api/status')
      if (!res.ok) return
      const data = await res.json()
      if (data.account) setAccount(data.account)
      if (data.risk_profile) setRiskProfile(data.risk_profile)
      if (data.preflight_health && Object.keys(data.preflight_health).length > 0) {
        setPreflight(data.preflight_health)
      }
      if (data.last_evaluation) {
        setLatestEval(data.last_evaluation)
        setMacroAlignment(deriveMacroLabel(data.last_evaluation))
      }
    } catch (e) {
      console.warn('Status poll error:', e)
    }
  }, [])

  const fetchPreflight = useCallback(async () => {
    try {
      const res = await fetch('/api/health')
      if (!res.ok) return
      const data = await res.json()
      if (data && data.mt5) setPreflight(data)
    } catch (e) {
      console.warn('Preflight error:', e)
    }
  }, [])

  const fetchEvaluations = useCallback(async () => {
    try {
      const [resLatest, resHistory] = await Promise.all([
        fetch('/api/evaluation-latest'),
        fetch('/api/eval-history'),
      ])
      if (resLatest.ok) {
        const latest = await resLatest.json()
        if (latest && latest.decision) {
          setLatestEval(latest)
          setMacroAlignment(deriveMacroLabel(latest))
        }
      }
      if (resHistory.ok) {
        const history = await resHistory.json()
        if (Array.isArray(history)) setEvalHistory(history)
      }
    } catch (e) {
      console.warn('Evaluation poll error:', e)
    }
  }, [])

  const normalizePosition = (p: any): ActivePosition => ({
    ...p,
    entry_price: Number(p?.entry_price) || 0,
    current_price: Number(p?.current_price) || Number(p?.entry_price) || 0,
    initial_sl: Number(p?.initial_sl) || 0,
    current_sl: Number(p?.current_sl) || Number(p?.initial_sl) || 0,
    tp_price: Number(p?.tp_price) || 0,
    break_even_price: Number(p?.break_even_price) || 0,
    be_excursion_r: p?.be_excursion_r === null || p?.be_excursion_r === undefined ? null : Number(p.be_excursion_r),
    stop_distance_usd: Number(p?.stop_distance_usd) || Number(p?.stop_dist_usd) || 0,
    lots: Number(p?.lots) || 0.01,
    initial_lots: Number(p?.initial_lots) || Number(p?.lots) || 0.01,
    total_lots: Number(p?.total_lots) || Number(p?.lots) || 0.01,
    floating_r: Number(p?.floating_r) || 0,
    floating_pnl_usd: Number(p?.floating_pnl_usd ?? p?.realized_pnl_usd ?? 0),
    realized_pnl_usd: Number(p?.floating_pnl_usd ?? p?.realized_pnl_usd ?? 0),
    is_risk_free: Boolean(p?.is_risk_free),
    be_sl_modified: Boolean(p?.be_sl_modified || p?.is_risk_free),
    peak_r: Number(p?.peak_r) || 0,
  })

  const normalizeTrade = (t: any): TradeRecord => ({
    ...t,
    entry_price: Number(t?.entry_price) || 0,
    exit_price: Number(t?.exit_price) || 0,
    realized_r: Number(t?.realized_r) || 0,
    realized_pnl_usd: Number(t?.realized_pnl_usd ?? t?.realized_pnl ?? 0),
    duration_minutes:
      t?.duration_minutes !== undefined && t?.duration_minutes !== null
        ? Number(t.duration_minutes)
        : undefined,
  })

  const fetchPosition = useCallback(async () => {
    try {
      const res = await fetch('/api/position')
      if (!res.ok) return
      const data = await res.json()
      const rawList = Array.isArray(data.active_positions)
        ? data.active_positions
        : data.position
        ? [data.position]
        : []
      const activeList: ActivePosition[] = rawList.map(normalizePosition)
      setPositions(activeList)
      setPosition(activeList[0] || null)
    } catch (e) {
      console.warn('Position poll error:', e)
    }
  }, [])

  const fetchTrades = useCallback(async () => {
    try {
      const res = await fetch('/api/trades')
      if (!res.ok) return
      const data = await res.json()
      if (Array.isArray(data)) setTrades(data.map(normalizeTrade))
    } catch (e) {
      console.warn('Trades poll error:', e)
    }
  }, [])

  const fetchMarket = useCallback(async () => {
    try {
      const res = await fetch('/api/market')
      if (!res.ok) return
      const data = await res.json()
      if (data.bid) setBid(data.bid)
      if (data.ask) setAsk(data.ask)
      if (data.spread_usd !== undefined) setSpread(data.spread_usd)
      if (data.symbol) setSymbol(data.symbol)
    } catch (e) {
      console.warn('Market poll error:', e)
    }
  }, [])

  useEffect(() => {
    fetchStatus()
    fetchPreflight()
    fetchEvaluations()
    fetchPosition()
    fetchTrades()
    fetchMarket()
  }, [fetchStatus, fetchPreflight, fetchEvaluations, fetchPosition, fetchTrades, fetchMarket])

  useEffect(() => {
    const fastInterval = setInterval(() => {
      fetchStatus()
      fetchPosition()
      fetchMarket()
    }, 2500)

    const slowInterval = setInterval(() => {
      fetchEvaluations()
      fetchTrades()
      fetchPreflight()
    }, 10000)

    return () => {
      clearInterval(fastInterval)
      clearInterval(slowInterval)
    }
  }, [fetchStatus, fetchPosition, fetchMarket, fetchEvaluations, fetchTrades, fetchPreflight])

  useEffect(() => {
    let ws: WebSocket | null = null
    let reconnectTimeout: ReturnType<typeof setTimeout> | null = null

    const connectWs = () => {
      const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
      const wsUrl = `${protocol}//${window.location.host}/ws`
      try {
        ws = new WebSocket(wsUrl)
        ws.onmessage = (event) => {
          try {
            const tick = JSON.parse(event.data)
            if (tick.bid) setBid(tick.bid)
            if (tick.ask) setAsk(tick.ask)
            if (tick.spread !== undefined) setSpread(tick.spread)
          } catch {
            // ignore malformed tick
          }
        }
        ws.onerror = () => ws?.close()
        ws.onclose = () => {
          reconnectTimeout = setTimeout(connectWs, 3000)
        }
      } catch {
        reconnectTimeout = setTimeout(connectWs, 3000)
      }
    }

    connectWs()
    return () => {
      if (ws) ws.close()
      if (reconnectTimeout) clearTimeout(reconnectTimeout)
    }
  }, [])

  const handleTriggerScan = async () => {
    try {
      const res = await fetch('/api/scan-now', { method: 'POST' })
      if (!res.ok) throw new Error(`HTTP ${res.status}`)
      await fetchEvaluations()
      await fetchStatus()
      await fetchPosition()
    } catch (e) {
      alert('Error triggering H1 scan: ' + e)
    }
  }

  const handleEmergencyClose = async () => {
    if (!confirm('Are you sure you want to CLOSE all active AQ-Live positions immediately at market?')) return
    try {
      const res = await fetch('/api/close-position', { method: 'POST' })
      if (!res.ok) throw new Error(`HTTP ${res.status}`)
      await fetchPosition()
      await fetchTrades()
      await fetchStatus()
    } catch (e) {
      alert('Error closing position: ' + e)
    }
  }

  const handleRefreshPreflight = async () => {
    await fetchPreflight()
    await fetchStatus()
  }

  const riskBadge = `${riskProfile?.live_profile || 'GROWTH_MAX5'} · ${safeFixedLabel(riskProfile?.live_risk_pct ?? 1.50)}% RISK`

  return (
    <div className="flex h-screen w-screen overflow-hidden bg-background text-text">
      <Sidebar
        activeTab={activeTab}
        setActiveTab={setActiveTab}
        account={account}
        riskProfile={riskProfile}
        tradeCount={trades.length}
      />

      <div className="flex-1 flex flex-col min-w-0 overflow-hidden">
        <TopBar
          macroAlignment={macroAlignment}
          utcTime={utcTime}
          candleCountdown={candleCountdown}
          riskBadge={riskBadge}
        />

        <main className="flex-1 overflow-y-auto p-6 bg-background">
          {activeTab === 'dashboard' && (
            <Dashboard
              account={account}
              riskProfile={riskProfile}
              preflight={preflight}
              latestEval={latestEval}
              evalHistory={evalHistory}
              position={position}
              positions={positions}
              trades={trades}
              bid={bid}
              ask={ask}
              spread={spread}
              symbol={symbol}
              onTriggerScan={handleTriggerScan}
              onEmergencyClose={handleEmergencyClose}
              onRefreshPreflight={handleRefreshPreflight}
              onNavigateToPositions={() => setActiveTab('positions')}
            />
          )}

          {activeTab === 'positions' && (
            <Positions
              position={position}
              positions={positions}
              account={account}
              riskProfile={riskProfile}
              preflight={preflight}
              bid={bid}
              ask={ask}
              spread={spread}
              symbol={symbol}
              onTriggerScan={handleTriggerScan}
              onEmergencyClose={handleEmergencyClose}
            />
          )}

          {activeTab === 'journal' && (
            <Journal
              trades={trades}
              onExportCSV={() => {
                if (trades.length === 0) return
                const headers = 'Trade ID,Strategy,Direction,Entry Time,Exit Time,Entry Price,Exit Price,Lots,Realized R,PnL USD,Exit Reason\n'
                const rows = trades
                  .map(
                    (t) =>
                      `${t.trade_id || ''},${t.strat_id || ''},${t.direction},${t.entry_time},${t.exit_time || ''},${t.entry_price},${t.exit_price || ''},${t.lots || ''},${t.realized_r},${t.realized_pnl_usd},${t.exit_reason || ''}`
                  )
                  .join('\n')
                const blob = new Blob([headers + rows], { type: 'text/csv;charset=utf-8;' })
                const url = URL.createObjectURL(blob)
                const link = document.createElement('a')
                link.setAttribute('href', url)
                link.setAttribute('download', `AQ_Live_Journal_${new Date().toISOString().slice(0, 10)}.csv`)
                document.body.appendChild(link)
                link.click()
                document.body.removeChild(link)
              }}
            />
          )}

          {activeTab === 'windows' && (
            <Windows wedNyBlackout={riskProfile?.opt4_wed_ny_blackout ?? true} />
          )}

          {activeTab === 'strategy' && (
            <Strategy riskProfile={riskProfile} />
          )}
        </main>
      </div>
    </div>
  )
}

function safeFixedLabel(n: number): string {
  return Number.isFinite(n) ? n.toFixed(2) : '1.85'
}

export default App
