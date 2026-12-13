import React from 'react'

interface TopBarProps {
  macroAlignment: string
  utcTime: string
  candleCountdown: string
  riskBadge?: string
}

export const TopBar: React.FC<TopBarProps> = ({
  macroAlignment,
  utcTime,
  candleCountdown,
  riskBadge = 'GROWTH_MAX5 · 1.50%',
}) => {
  const upMacro = macroAlignment?.toUpperCase() || ''
  const isBull = upMacro.includes('BULL') && !upMacro.includes('BEAR')
  const isBear = upMacro.includes('BEAR') && !upMacro.includes('BULL')

  return (
    <header
      style={{ fontFamily: 'Inter, sans-serif' }}
      className="h-12 bg-surface border-b border-border flex items-center justify-between px-5 shrink-0 select-none"
    >
      <div className="flex items-center gap-4">
        <div className="flex items-center gap-2">
          <span className="w-1.5 h-1.5 rounded-full bg-[#22c55e] animate-pulse" />
          <span className="text-xs font-medium text-white">AQ-LIVE 14-BOT ONLINE</span>
        </div>
        <div className="h-3.5 w-px bg-border" />
        <div className="flex items-center gap-2 text-xs">
          <span className="text-[#6b7280]">D1/H4 MACRO</span>
          <span className={`font-medium font-mono ${isBull ? 'text-[#22c55e]' : isBear ? 'text-[#ef4444]' : 'text-[#f59e0b]'}`}>
            {macroAlignment || '—'}
          </span>
        </div>
        <div className="h-3.5 w-px bg-border hidden md:block" />
        <div className="hidden md:flex items-center gap-1.5 text-xs">
          <span className="text-[#6b7280]">LIVE PROFILE</span>
          <span className="font-mono font-medium text-[#38bdf8]">
            {riskBadge}
          </span>
        </div>
      </div>

      <div className="flex items-center gap-5 text-xs font-mono text-[#6b7280]">
        <span>
          Next H1/H4 Bar <span className="text-[#e8e8ea] font-medium">{candleCountdown}</span>
        </span>
        <div className="h-3.5 w-px bg-border" />
        <span className="text-[#e8e8ea] font-medium">{utcTime} UTC</span>
      </div>
    </header>
  )
}

export default TopBar
