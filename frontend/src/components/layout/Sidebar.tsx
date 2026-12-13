import React, { useState, useRef, useEffect } from 'react'
import { LayoutDashboard, Crosshair, BookOpen, Sliders, Clock } from 'lucide-react'
import { AccountInfo, RiskProfile, SystemHealthResponse } from '../../types'
import { safeFixed } from '../../utils/format'

interface SidebarProps {
  activeTab: string
  setActiveTab: (tab: string) => void
  account: AccountInfo | null
  riskProfile?: RiskProfile | null
  tradeCount: number
}

const navItems = [
  { id: 'dashboard', label: 'Dashboard', icon: LayoutDashboard },
  { id: 'positions', label: 'Positions', icon: Crosshair },
  { id: 'journal', label: 'Journal', icon: BookOpen },
  { id: 'windows', label: 'Windows', icon: Clock },
  { id: 'strategy', label: 'Strategy', icon: Sliders },
]

export const Sidebar: React.FC<SidebarProps> = ({
  activeTab,
  setActiveTab,
  account,
  riskProfile,
  tradeCount,
}) => {
  const [healthStatus, setHealthStatus] = useState<SystemHealthResponse | null>(null)
  const [isChecking, setIsChecking] = useState(false)
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null)

  const handleCheckHealth = async () => {
    setIsChecking(true)
    if (timerRef.current) clearTimeout(timerRef.current)
    try {
      const res = await fetch('/api/system-health')
      if (res.ok) {
        const data: SystemHealthResponse = await res.json()
        setHealthStatus(data)
        timerRef.current = setTimeout(() => setHealthStatus(null), 6000)
      }
    } catch (err) {
      console.warn('System health check error:', err)
    } finally {
      setIsChecking(false)
    }
  }

  useEffect(() => {
    return () => {
      if (timerRef.current) clearTimeout(timerRef.current)
    }
  }, [])

  return (
    <aside
      style={{ fontFamily: 'Inter, sans-serif' }}
      className="w-56 bg-[#0d0f12] border-r border-[#1a1d24] flex flex-col shrink-0 select-none overflow-y-auto"
    >
      {/* Brand */}
      <div className="h-14 flex items-center px-4 border-b border-[#1a1d24] gap-2.5 shrink-0">
        <div
          className="w-7 h-7 rounded flex items-center justify-center font-bold text-xs shrink-0 font-mono"
          style={{ background: '#38bdf8', color: '#000' }}
        >
          AQL
        </div>
        <div className="flex flex-col leading-tight">
          <span className="text-sm font-semibold text-white tracking-tight">Aether-Quant</span>
          <span className="text-[10px] text-[#38bdf8] tracking-wide font-mono uppercase">
            AQ-LIVE · {riskProfile?.live_profile || 'GROWTH_MAX5'}
          </span>
        </div>
      </div>

      {/* Navigation */}
      <nav className="flex flex-col gap-0.5 p-2 flex-1">
        {navItems.map(({ id, label, icon: Icon }) => {
          const active = activeTab === id
          return (
            <button
              key={id}
              onClick={() => setActiveTab(id)}
              className={`w-full flex items-center gap-2.5 px-3 py-2 rounded text-sm transition-colors cursor-pointer ${
                active
                  ? 'bg-white/[0.08] text-white font-medium'
                  : 'text-[#555b6a] hover:text-[#c8ccd4] hover:bg-white/[0.04]'
              }`}
            >
              <Icon size={14} className={active ? 'text-white' : 'text-[#555b6a]'} />
              <span>{label}</span>
              {id === 'journal' && tradeCount > 0 && (
                <span className="ml-auto text-[10px] font-mono px-1.5 py-0.5 rounded bg-white/10 text-[#c8ccd4]">
                  {tradeCount}
                </span>
              )}
            </button>
          )
        })}
      </nav>

      {/* System Health Check */}
      <div className="px-4 py-3 border-t border-[#1a1d24] flex flex-col gap-2 shrink-0">
        {healthStatus && (
          <div className="flex flex-col gap-1 text-[11px] font-mono leading-tight">
            <span className={healthStatus.mt5_connected ? 'text-[#22c55e]' : 'text-[#ef4444]'}>
              {healthStatus.mt5_connected ? `✓ MT5 ${healthStatus.mt5_mode}` : '✗ MT5 Offline'}
            </span>
            <span className={healthStatus.cron_running ? 'text-[#22c55e]' : 'text-[#ef4444]'}>
              {healthStatus.cron_running ? '✓ H1/H4 Scheduler Ready' : '✗ Scheduler Paused'}
            </span>
            <span className="text-[#38bdf8]">
              ✓ {healthStatus.checks?.concurrency || '5 Open / 3 Dir'}
            </span>
            <span className="text-[#22c55e]">
              ✓ {healthStatus.active_strategies || 14} AQ-Live Bots Active
            </span>
          </div>
        )}

        <button
          onClick={handleCheckHealth}
          disabled={isChecking}
          className="w-full py-1.5 text-xs text-[#c8ccd4] hover:text-white bg-white/[0.06] hover:bg-white/[0.12] rounded transition-colors text-center font-medium disabled:opacity-50 cursor-pointer"
        >
          {isChecking ? 'CHECKING...' : 'SYSTEM CHECK'}
        </button>
      </div>

      {/* Account footer */}
      <div className="p-3 border-t border-[#1a1d24] shrink-0">
        <div className="flex items-center justify-between text-xs">
          <div className="flex items-center gap-1.5">
            <span className="w-1.5 h-1.5 rounded-full bg-[#22c55e]" />
            <span className="font-mono text-[#e8e8ea] font-semibold">
              {typeof account?.equity === 'number'
                ? `$${safeFixed(account.equity, 2)}`
                : riskProfile?.live_account_size
                ? `$${safeFixed(riskProfile.live_account_size, 0)}`
                : '—'}
            </span>
          </div>
          <span className="text-[11px] text-[#555b6a] font-mono truncate max-w-[92px]">
            {account?.server || 'MT5'}
          </span>
        </div>
      </div>
    </aside>
  )
}

export default Sidebar
