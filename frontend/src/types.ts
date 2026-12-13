export interface AccountInfo {
  login: number | string
  server: string
  balance: number
  equity: number
  margin: number
  free_margin: number
  margin_level_pct: number
  currency: string
  leverage: number
  floating_pnl: number
}

export interface StrategyEvalState {
  id: string
  source: string
  raw_signal: 'BUY' | 'SELL' | 'NONE'
  status: string
  priority_rank: number
}

export interface MarketDiagnostics {
  ready?: boolean
  status?: string
  eval_dt_utc?: string
  live_profile?: string
  active_strategies?: number
  h1_close?: number
  h1_ema200?: number
  h1_trend?: string
  h1_atr14?: number
  h1_wilder_atr14?: number
  h1_atr_expansion?: number
  h1_chop14?: number
  h1_micro_guard_passed?: boolean
  h4_chop14?: number | null
  h4_trend?: string
  h4_bias?: 'BULL' | 'BEAR' | 'UNKNOWN'
  d1_trend?: string
  d1_bias?: 'BULL' | 'BEAR' | 'UNKNOWN'
  spread_usd?: number
  spread_atr_ratio?: number
  opt4_blackout?: string
  opt4_blackout_active?: boolean
  opt4_blackout_reason?: string
  c5_exempt_from_opt4_blackouts?: boolean
  hc_hgb?: {
    setup_side?: number
    prob?: number | null
    rscale?: number | null
  }
  c5_blocked_reasons?: Record<string, string>
  strategies?: StrategyEvalState[]
}

export interface RiskProfile {
  model_name: string
  account_type: string
  live_profile: 'GROWTH_MAX5' | 'SAFE_MAX3' | string
  live_profile_label?: string
  backtest_id?: string
  live_account_size: number
  live_risk_pct: number
  portfolio_model: string
  total_strategies: number
  active_strategies_count: number
  opt4_count: number
  hydrogen_count: number
  exit_mode: string
  be_excursion_r: number
  be_buffer_usd: number
  tp_r_multiplier: number
  chandelier_atr_mult: number
  allow_pyramiding: boolean
  allow_hedging: boolean
  min_lot_floor: boolean
  opt4_priority_first: boolean
  opt4_wed_ny_blackout: boolean
  max_open_positions: number
  max_same_dir_positions: number
  total_concurrency_slots: number
  max_spread_usd: number
  min_stop_dist_usd: number
  max_stop_dist_usd: number
  consecutive_losses: number
  mode: string
  cash_at_risk_next_trade: number
  day_start_equity: number
  peak_equity: number
  daily_loss_usd: number
  daily_loss_pct: number
  peak_dd_usd: number
  peak_dd_pct: number
}

export interface PreflightHealth {
  timestamp_utc: string
  overall_status: string
  mt5: {
    status: string
    login: number | string
    server: string
    symbol?: string
    ping_ms?: number
  }
  market_feed?: {
    bid: number
    ask: number
    spread_usd: number
  }
  database?: {
    status: string
    ledger_rows: number
  }
  backend?: {
    status: string
    is_running: boolean
  }
}

export interface SystemHealthResponse {
  overall_status: string
  model: string
  live_profile: string
  active_strategies: number
  mt5_connected: boolean
  mt5_mode: string
  cron_running: boolean
  timestamp_utc: string
  checks: {
    mt5_bridge: string
    h1_h4_scheduler: string
    compounding_risk: string
    concurrency: string
    hedging_mode: string
  }
}

export interface StrategyCandidate {
  strat_id: string
  strat_name: string
  tf: string
  direction: 'BUY' | 'SELL'
  entry_price: number
  initial_sl: number
  tp_price: number
  stop_dist_usd: number
  be_excursion_r?: number | null
  trail_mode?: string | null
  rscale?: number
  ml_prob?: number | null
  priority_rank?: number
  is_priority_9?: boolean
}

export interface ExecutedSignalSummary {
  ticket_id: number
  strat_id: string
  strat_name: string
  tf: string
  direction: 'BUY' | 'SELL'
  lots: number
  fill_price: number
  initial_sl: number
  tp_price: number
  rscale?: number
}

export interface EvaluationResult {
  timestamp?: string
  model?: string
  live_profile?: string
  allow_hedging?: boolean
  bid?: number
  ask?: number
  spread?: number
  equity?: number
  max_open_positions?: number
  max_same_dir_positions?: number
  total_strategies?: number
  strategies_evaluated?: number
  timeframes?: string[]
  exit_mode?: string
  chandelier_updates?: Array<{
    ticket_id: number
    strat_id: string
    old_sl: number
    new_sl: number
    chand_best: number
    atr14: number
  }>
  diagnostics?: MarketDiagnostics
  candidate_count?: number
  candidates?: StrategyCandidate[]
  executed_signal?: ExecutedSignalSummary | null
  executed_signals?: ExecutedSignalSummary[]
  rejected_reasons?: Record<string, string>
  decision?: string
  reason_code?: string
  reason_detail?: string
}

export interface ActivePosition {
  position_id: string
  ticket_id: number
  strat_id: string
  strat_name: string
  tf: string
  symbol: string
  direction: 'BUY' | 'SELL'
  entry_time: string
  entry_price: number
  current_price?: number
  initial_sl: number
  current_sl: number
  tp_price: number
  break_even_price: number
  be_excursion_r?: number | null
  trail_mode?: string | null
  trail_atr_mult?: number | null
  chand_best?: number | null
  rscale?: number
  stop_distance_usd: number
  lots: number
  initial_lots?: number
  total_lots?: number
  is_risk_free: boolean
  be_sl_modified?: boolean
  peak_r: number
  floating_r: number
  floating_pnl_usd: number
  realized_pnl_usd?: number
  status: string
}

export interface TradeRecord {
  trade_id?: string
  position_id?: string
  ticket_id?: number | string
  strat_id?: string
  strat_name?: string
  tf?: string
  symbol?: string
  direction: 'BUY' | 'SELL'
  entry_time: string
  exit_time?: string
  entry_price: number
  exit_price?: number
  initial_sl?: number
  tp_price?: number
  lots?: number
  stop_dist?: number
  realized_r: number
  realized_pnl_usd: number
  realized_pnl?: number
  exit_reason?: string
  duration_minutes?: number
}

export interface StrategyCatalogItem {
  id: string
  name: string
  source: string
  tier: string
  tf: string
  mtf: string | null
  sl_atr: number
  tp_r: number
  tp_scale?: number
  effective_tp_r: number
  be_r: number | null
  trail_mode?: string | null
  trail_atr_mult?: number | null
  ml_rscale?: boolean
  time_blackout?: boolean
  priority_rank: number
  is_priority_9: boolean
  desc: string
}
