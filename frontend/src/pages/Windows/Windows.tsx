import React, { useState, useEffect } from 'react'
import { ShieldAlert, ShieldCheck, Compass, Info } from 'lucide-react'

interface WindowsProps {
  wedNyBlackout?: boolean
}

interface WindowItem {
  id: string
  name: string
  utcStartH: number
  utcStartM: number
  utcEndH: number
  utcEndM: number
  utcLabel: string
  istLabel: string
  duration: string
  type: 'OPEN' | 'OPT4_BLOCKED' | 'CONDITIONAL'
  opt4Rule: string
  c5Rule: string
  description: string
}

const OPT4_BLOCKED_HOURS = new Set([8, 9, 10, 22])

function getEasternClock(d: Date): { hour: number; minute: number; label: string } {
  try {
    const parts = new Intl.DateTimeFormat('en-US', {
      timeZone: 'America/New_York',
      hour: '2-digit',
      minute: '2-digit',
      hour12: false,
    }).formatToParts(d)
    const hour = Number(parts.find((p) => p.type === 'hour')?.value ?? d.getUTCHours())
    const minute = Number(parts.find((p) => p.type === 'minute')?.value ?? d.getUTCMinutes())
    return { hour: hour % 24, minute, label: `${String(hour % 24).padStart(2, '0')}:${String(minute).padStart(2, '0')} ET` }
  } catch {
    const offset = d.getUTCMonth() + 1 >= 3 && d.getUTCMonth() + 1 <= 11 ? -4 : -5
    const et = new Date(d.getTime() + offset * 3600_000)
    return {
      hour: et.getUTCHours(),
      minute: et.getUTCMinutes(),
      label: `${String(et.getUTCHours()).padStart(2, '0')}:${String(et.getUTCMinutes()).padStart(2, '0')} ET`,
    }
  }
}

function getOpt4StatusNow(d: Date, wedNyBlackout: boolean): string | null {
  const hr = d.getUTCHours()
  const wd = d.getUTCDay()
  if (wd === 6 || (wd === 0 && hr < 22)) return 'WEEKEND MARKET CLOSED'
  if (OPT4_BLOCKED_HOURS.has(hr)) return `OPT4_HOUR_BLOCK (${String(hr).padStart(2, '0')}:00 UTC)`
  if (wd === 5 && hr >= 16) return 'OPT4_FRI_WEEKEND_SHIELD (>=16:00 UTC)'
  if (wedNyBlackout && wd === 3 && hr >= 12 && hr <= 19) return 'OPT4_WED_NY_BLACKOUT (12:00-19:59 UTC)'

  const et = getEasternClock(d)
  const curM = et.hour * 60 + et.minute
  const events = [8 * 60 + 30, 10 * 60, 14 * 60]
  if (wd >= 1 && wd <= 5 && events.some((ev) => Math.abs(curM - ev) <= 5)) {
    return 'OPT4_US_MACRO_NEWS_5M (±5m ET)'
  }
  return null
}

const AQ_LIVE_WINDOWS: WindowItem[] = [
  {
    id: 'asian_tokyo',
    name: 'Asian / Tokyo Session',
    utcStartH: 23, utcStartM: 0,
    utcEndH: 7, utcEndM: 0,
    utcLabel: '23:00 – 06:59 UTC',
    istLabel: '04:30 – 12:29 IST',
    duration: '8.0h',
    type: 'OPEN',
    opt4Rule: 'OPEN (All 4 Opt4 Shield)',
    c5Rule: '7 C5 Open (BRT Waits 07:00)',
    description: 'Smooth overnight liquidity. Opt4 Funded-Shield bots and 7 Hydrogen C5 models scan hourly; HYD5_BRT_LONG_LDN arms at 07:00 UTC.',
  },
  {
    id: 'london_pre_open',
    name: 'Frankfurt Pre-London Window',
    utcStartH: 7, utcStartM: 0,
    utcEndH: 8, utcEndM: 0,
    utcLabel: '07:00 – 07:59 UTC',
    istLabel: '12:30 – 13:29 IST',
    duration: '1.0h',
    type: 'OPEN',
    opt4Rule: 'OPEN (All 4 Opt4 Shield)',
    c5Rule: '9 C5 OPEN (BRT & S076-V01 Active)',
    description: 'All session-unlocked AQ-Live bots active prior to London stop-hunt transition hours.',
  },
  {
    id: 'london_open_chop',
    name: 'London Open / Morning Transition',
    utcStartH: 8, utcStartM: 0,
    utcEndH: 11, utcEndM: 0,
    utcLabel: '08:00 – 10:59 UTC',
    istLabel: '13:30 – 16:29 IST',
    duration: '3.0h',
    type: 'OPT4_BLOCKED',
    opt4Rule: 'BLOCKED (hr in 8, 9, 10)',
    c5Rule: 'ALL 8 INTRA-DAY C5 EXEMPT (Active)',
    description: 'Opt4 Funded-Shield pauses during London open transition whipsaw hours while Hydrogen C5 bots execute under Micro Guard.',
  },
  {
    id: 'london_mid_ny_open',
    name: 'Pre-NY & NY Expansion Window',
    utcStartH: 11, utcStartM: 0,
    utcEndH: 21, utcEndM: 0,
    utcLabel: '11:00 – 20:59 UTC',
    istLabel: '16:30 – 02:29 IST',
    duration: '10.0h',
    type: 'CONDITIONAL',
    opt4Rule: 'OPEN except Wed 12–19 / Fri≥16 / News±5m',
    c5Rule: '10 C5 ACTIVE (BRT ≤20:59 · S076-V01 ≤20:59 · S160 @ 19 UTC)',
    description: 'Primary Gold volume expansion window. Opt4 observes Wed NY, Fri ≥16 UTC & ±5m ET news blocks; Hydrogen C5 runs freely (incl. S076-V01 & S160) with Spread/ATR ≤ 6%.',
  },
  {
    id: 'ny_late_session',
    name: 'NY Late Wind-Down',
    utcStartH: 21, utcStartM: 0,
    utcEndH: 22, utcEndM: 0,
    utcLabel: '21:00 – 21:59 UTC',
    istLabel: '02:30 – 03:29 IST',
    duration: '1.0h',
    type: 'OPEN',
    opt4Rule: 'OPEN Mon–Thu (Blocked Fri)',
    c5Rule: '7 C5 Active (BRT & S160 Offline)',
    description: 'Late NY Mon–Thu flow prior to daily broker rollover.',
  },
  {
    id: 'rollover_h22',
    name: 'Daily Broker Rollover Hour',
    utcStartH: 22, utcStartM: 0,
    utcEndH: 23, utcEndM: 0,
    utcLabel: '22:00 – 22:59 UTC',
    istLabel: '03:30 – 04:29 IST',
    duration: '1.0h',
    type: 'OPT4_BLOCKED',
    opt4Rule: 'BLOCKED (hr == 22 UTC)',
    c5Rule: 'Micro Guard Spread ≤ $0.35',
    description: 'Daily XAUUSD rollover hour. Opt4 is hard-blocked; Hydrogen C5 only passes if spread ≤ $0.35 and Spread/ATR ≤ 6%.',
  },
]

export const Windows: React.FC<WindowsProps> = ({ wedNyBlackout = true }) => {
  const [now, setNow] = useState<Date>(new Date())

  useEffect(() => {
    const timer = setInterval(() => setNow(new Date()), 1000)
    return () => clearInterval(timer)
  }, [])

  const curH = now.getUTCHours()
  const curM = now.getUTCMinutes()
  const curDay = now.getUTCDay()
  const curTotalM = curH * 60 + curM
  const isWeekend = curDay === 6 || (curDay === 0 && curH < 22)
  const isBrtWindow = !isWeekend && curH >= 7 && curH <= 20

  const opt4BlockReason = getOpt4StatusNow(now, wedNyBlackout)
  const etClock = getEasternClock(now)

  const isWindowActiveNow = (w: WindowItem): boolean => {
    if (isWeekend) return false
    const startM = w.utcStartH * 60 + w.utcStartM
    const endM = w.utcEndH * 60 + w.utcEndM
    if (startM < endM) return curTotalM >= startM && curTotalM < endM
    return curTotalM >= startM || curTotalM < endM
  }

  const getBadge = (t: WindowItem['type']) => {
    if (t === 'OPEN') return { label: 'OPEN', cls: 'bg-[#22c55e]/15 text-[#22c55e] border-[#22c55e]/30' }
    if (t === 'OPT4_BLOCKED') return { label: 'OPT4 BLOCKED', cls: 'bg-[#ef4444]/15 text-[#ef4444] border-[#ef4444]/30' }
    return { label: 'CONDITIONAL', cls: 'bg-[#f59e0b]/15 text-[#f59e0b] border-[#f59e0b]/30' }
  }

  const curUtcTimeStr = now.toISOString().slice(11, 19) + ' UTC'
  const curIstTimeStr = new Date(now.getTime() + 5.5 * 3600_000).toISOString().slice(11, 19) + ' IST'

  return (
    <div style={{ fontFamily: 'Inter, sans-serif' }} className="flex flex-col gap-6 max-w-[1500px] mx-auto select-none pb-12 font-exo">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-[#1a1d24] pb-4">
        <div>
          <div className="flex items-center gap-2.5">
            <Compass size={22} className="text-[#38bdf8]" />
            <h1 className="text-xl font-bold text-white tracking-wide font-zilla">
              TRADING WINDOWS // OPT4 FUNDED-SHIELD vs 8-BOT HYDROGEN C5
            </h1>
          </div>
          <p className="text-xs text-[#8e95a5] mt-1">
            Opt4 Funded-Shield (`T2_08`, `T3_11`, `T4_01`, `M9_B5`) applies proven UTC/ET blackouts, while 7 Hydrogen C5 models scan 24/5 and `HYD5_BRT_LONG_LDN` trades 07–20 UTC.
          </p>
        </div>

        <div className="flex items-center gap-4 bg-[#0a0c0f] border border-[#1a1d24] rounded-lg px-4 py-2 font-mono text-xs shrink-0">
          <div className="flex flex-col">
            <span className="text-[10px] text-[#555b6a] uppercase">UTC</span>
            <span className="font-bold text-white">{curUtcTimeStr}</span>
          </div>
          <div className="h-6 w-px bg-[#1a1d24]" />
          <div className="flex flex-col">
            <span className="text-[10px] text-[#555b6a] uppercase">IST</span>
            <span className="font-bold text-[#38bdf8]">{curIstTimeStr}</span>
          </div>
          <div className="h-6 w-px bg-[#1a1d24]" />
          <div className="flex flex-col">
            <span className="text-[10px] text-[#555b6a] uppercase">NEW YORK</span>
            <span className="font-bold text-[#D4AF37]">{etClock.label}</span>
          </div>
        </div>
      </div>

      {/* Live Status Summary Cards */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
        <div className={`flex items-start gap-3 bg-[#0a0c0f] border rounded-xl p-4 ${
          opt4BlockReason ? 'border-[#f59e0b]/30' : 'border-[#22c55e]/30'
        }`}>
          {opt4BlockReason ? (
            <ShieldAlert size={18} className="text-[#f59e0b] mt-0.5 shrink-0" />
          ) : (
            <ShieldCheck size={18} className="text-[#22c55e] mt-0.5 shrink-0" />
          )}
          <div>
            <div className={`text-[11px] font-bold font-mono uppercase tracking-wide mb-1 ${
              opt4BlockReason ? 'text-[#f59e0b]' : 'text-[#22c55e]'
            }`}>
              OPT4 SHIELD (4 BOTS): {opt4BlockReason ? 'BLOCKED' : 'OPEN FOR SIGNALS'}
            </div>
            <div className="text-[11px] text-[#8e95a5] leading-relaxed">
              {opt4BlockReason
                ? `Active guard: ${opt4BlockReason}. Blocks T2_08, T3_11, T4_01 & M9_B5.`
                : 'Opt4 blackout hours {8,9,10,22} UTC, Fri ≥ 16:00 UTC, Wed NY & ±5m ET macro windows are clear.'}
            </div>
          </div>
        </div>

        <div className="flex items-start gap-3 bg-[#0a0c0f] border border-[#22c55e]/25 rounded-xl p-4">
          <ShieldCheck size={18} className="text-[#22c55e] mt-0.5 shrink-0" />
          <div>
            <div className="text-[11px] font-bold text-[#22c55e] font-mono uppercase tracking-wide mb-1">
              HYDROGEN C5 (8 BOTS): {isWeekend ? 'WEEKEND CLOSED' : isBrtWindow ? '8/8 ACTIVE' : '7/8 ACTIVE (BRT 07–20)'}
            </div>
            <div className="text-[11px] text-[#8e95a5] leading-relaxed">
              Exempt from Opt4 blackouts. Gated by <span className="text-white font-mono">Spread ≤ $0.35 · Spread/ATR ≤ 6% · CHOP14 &lt; 58</span> (plus H4 sync on `HYD3_H4_OTF`).
            </div>
          </div>
        </div>

        <div className="flex items-start gap-3 bg-[#0a0c0f] border border-[#38bdf8]/25 rounded-xl p-4">
          <Info size={18} className="text-[#38bdf8] mt-0.5 shrink-0" />
          <div>
            <div className="text-[11px] font-bold text-[#38bdf8] font-mono uppercase tracking-wide mb-1">
              HYD5_BRT SESSION WINDOW (07:00–20:59 UTC)
            </div>
            <div className="text-[11px] text-[#8e95a5] leading-relaxed">
              London–NY long breakout engine fires strictly on closed H1 candles opened between <strong className="text-white">07:00–20:59 UTC</strong> with ADX14 ≥ 18.0.
            </div>
          </div>
        </div>
      </div>

      {/* Exact Schedule Rules Table */}
      <div className="bg-[#0d0f12] border border-[#1a1d24] rounded-xl p-5 flex flex-col gap-3">
        <h2 className="text-xs font-bold uppercase tracking-widest text-[#8e95a5] font-mono">
          Active AQ-Live Window &amp; Filter Rules
        </h2>
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3 font-mono text-xs">
          {[
            { title: 'Blocked UTC Hours (Opt4)', val: '08:00, 09:00, 10:00, 22:00 UTC', note: '13:30–16:29 IST & 03:30–04:29 IST' },
            { title: 'Friday Weekend Shield (Opt4)', val: 'Friday >= 16:00 UTC', note: 'Closes Opt4 entry tap before weekend gap' },
            {
              title: 'Wednesday NY Blackout (Opt4)',
              val: wedNyBlackout ? 'ACTIVE (Wed 12:00–19:59 UTC)' : 'DISABLED (.env)',
              note: 'Configurable via OPT4_WED_NY_BLACKOUT',
            },
            { title: 'US Macro News Shield (Opt4)', val: '±5m around 08:30 / 10:00 / 14:00 ET', note: 'DST-aware America/New_York weekday clock' },
            { title: 'HYD5_BRT_LONG_LDN Hours', val: '07:00 – 20:59 UTC (Long-Only)', note: '12:30–02:29 IST active London/NY liquidity' },
            { title: 'Remaining 7 C5 Bots', val: 'All Mon–Fri Closed Bars (Exempt)', note: 'Micro Guard: CHOP < 58, Spread ≤ $0.35, Sp/ATR ≤ 6%' },
          ].map((item) => (
            <div key={item.title} className="bg-[#0a0c0f] border border-[#1e2330] rounded-lg p-3 flex flex-col gap-1">
              <span className="text-[10px] text-[#555b6a] uppercase">{item.title}</span>
              <span className="text-xs font-bold text-white">{item.val}</span>
              <span className="text-[10px] text-[#8e95a5] font-exo">{item.note}</span>
            </div>
          ))}
        </div>
      </div>

      {/* 24-Hour Session Map */}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
        {AQ_LIVE_WINDOWS.map((win, idx) => {
          const isCurrent = isWindowActiveNow(win)
          const badge = getBadge(win.type)
          return (
            <div
              key={win.id}
              className={`bg-[#0a0c0f] rounded-xl p-4 border transition-all flex flex-col justify-between gap-3 ${
                isCurrent
                  ? 'border-[#38bdf8] shadow-[0_0_20px_rgba(56,189,248,0.2)]'
                  : 'border-[#1e2330]'
              }`}
            >
              <div className="flex items-start justify-between gap-2">
                <div className="flex items-center gap-2">
                  <span className="w-6 h-6 rounded-md bg-[#181b22] border border-[#2a2f3a] flex items-center justify-center font-mono text-[10px] text-[#8e95a5] font-bold">
                    {idx + 1}
                  </span>
                  <h3 className="text-sm font-bold text-white">{win.name}</h3>
                </div>
                <span className={`text-[9px] font-mono font-bold px-2 py-0.5 rounded border uppercase shrink-0 ${badge.cls}`}>
                  {badge.label}
                </span>
              </div>

              <div className="flex flex-col gap-1 font-mono text-xs">
                <div className="flex justify-between">
                  <span className="text-[10px] text-[#555b6a]">UTC WINDOW:</span>
                  <span className="text-white">{win.utcLabel} ({win.duration})</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-[10px] text-[#555b6a]">IST WINDOW:</span>
                  <span className="text-[#38bdf8]">{win.istLabel}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-[10px] text-[#555b6a]">OPT4 SHIELD:</span>
                  <span className="text-[#c8ccd4]">{win.opt4Rule}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-[10px] text-[#555b6a]">HYDROGEN C5:</span>
                  <span className="text-[#22c55e]">{win.c5Rule}</span>
                </div>
              </div>

              <p className="text-[11px] text-[#8e95a5] leading-relaxed pt-2 border-t border-[#181b22]">
                {win.description}
              </p>

              {isCurrent && (
                <div className="flex items-center justify-center gap-1.5 pt-2 text-[10px] font-mono font-bold text-[#38bdf8] border-t border-[#38bdf8]/20 uppercase">
                  <span className="w-2 h-2 rounded-full bg-[#38bdf8] animate-ping" />
                  CURRENT ACTIVE WINDOW
                </div>
              )}
            </div>
          )
        })}
      </div>
    </div>
  )
}

export default Windows
