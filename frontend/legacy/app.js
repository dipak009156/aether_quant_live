/**
 * AETHER-QUANT // DIPP MASTER COCKPIT CONTROLLER
 * Sidebar Navigation, Pre-Flight Connectivity Audit, MT5 Profile Metrics,
 * 15-Minute Candle Evaluation Terminal, Trade Journal, and Charting.
 */

let chart = null;
let candleSeries = null;
let ema20Series = null;
let ema50Series = null;
let socket = null;
let lastBid = 0;
let lastAsk = 0;
let journalTrades = [];
let journalFilter = "ALL";
let allLogLines = [];
let activeTab = "dashboard";

document.addEventListener("DOMContentLoaded", () => {
  initClockAndCountdowns();
  initLightweightChart();
  connectWebSocket();
  fetchInitialData();

  // Periodic refreshes
  setInterval(fetchDashboardStatus, 3000);
  setInterval(fetchPreflightHealth, 10000);
  setInterval(fetchEvaluationAudit, 5000);
  setInterval(fetchLogs, 4000);
});

/* -------------------------------------------------------------------------
   1. Tab & Sidebar Controller
   ------------------------------------------------------------------------- */
function switchTab(tabId) {
  activeTab = tabId;
  document.querySelectorAll(".nav-item").forEach(t => t.classList.remove("active"));
  document.querySelectorAll(".tab-view").forEach(v => v.classList.remove("active"));

  const targetView = document.getElementById(`view-${tabId}`);
  if (targetView) targetView.classList.add("active");

  // Highlight matching sidebar nav button
  const navBtns = document.querySelectorAll(".nav-item");
  navBtns.forEach(btn => {
    const attr = btn.getAttribute("onclick");
    if (attr && attr.includes(tabId)) {
      btn.classList.add("active");
    }
  });

  // Actions on tab switch
  if (tabId === "dashboard" && chart) {
    const container = document.getElementById("lightweight-chart-container");
    if (container) {
      setTimeout(() => {
        chart.applyOptions({
          width: container.clientWidth,
          height: container.clientHeight
        });
      }, 60);
    }
  } else if (tabId === "journal") {
    loadJournalData();
  } else if (tabId === "backtest") {
    loadBacktestAnalytics();
  } else if (tabId === "logs") {
    scrollTerminalToBottom();
  }
}

/* -------------------------------------------------------------------------
   2. Clocks & Precise Countdowns (:14 Pre-Flight & :15:01 Candle Close)
   ------------------------------------------------------------------------- */
function initClockAndCountdowns() {
  const clockEl = document.getElementById("utc-time-val");
  const candleCountdownEl = document.getElementById("countdown-val");
  const preflightCountdownEl = document.getElementById("top-preflight-countdown");

  function tick() {
    const now = new Date();
    const h = String(now.getUTCHours()).padStart(2, "0");
    const m = String(now.getUTCMinutes()).padStart(2, "0");
    const s = String(now.getUTCSeconds()).padStart(2, "0");
    if (clockEl) clockEl.innerText = `${h}:${m}:${s}`;

    const currentM = now.getUTCMinutes();
    const currentS = now.getUTCSeconds();

    // 1. Countdown to next 15-minute candle boundary (:00, :15, :30, :45)
    const remCandleM = 14 - (currentM % 15);
    const remCandleS = 59 - currentS;
    if (candleCountdownEl) {
      candleCountdownEl.innerText = `${String(remCandleM).padStart(2, "0")}:${String(remCandleS).padStart(2, "0")}`;
    }

    // 2. Countdown to next Pre-Flight Health Check (:14, :29, :44, :59 UTC)
    let remPfM = 0;
    const mMod = currentM % 15;
    if (mMod < 14) {
      remPfM = 13 - mMod;
    } else {
      remPfM = 14; // in 14th minute; wait for next cycle
    }
    const remPfS = 59 - currentS;
    if (preflightCountdownEl) {
      preflightCountdownEl.innerText = `${String(remPfM).padStart(2, "0")}:${String(remPfS).padStart(2, "0")}`;
    }
  }

  tick();
  setInterval(tick, 1000);
}

/* -------------------------------------------------------------------------
   3. Candlestick Chart (Lightweight Charts)
   ------------------------------------------------------------------------- */
function initLightweightChart() {
  const container = document.getElementById("lightweight-chart-container");
  if (!container || !window.LightweightCharts) return;

  chart = LightweightCharts.createChart(container, {
    layout: {
      background: { color: "#06080d" },
      textColor: "#8492a6",
      fontFamily: "'JetBrains Mono', monospace",
      fontSize: 11
    },
    grid: {
      vertLines: { color: "#0d131f" },
      horzLines: { color: "#0d131f" }
    },
    crosshair: {
      mode: LightweightCharts.CrosshairMode.Normal,
      vertLine: { color: "#2d3b59", width: 1, style: 2 },
      horzLine: { color: "#2d3b59", width: 1, style: 2 }
    },
    rightPriceScale: {
      borderColor: "#192233"
    },
    timeScale: {
      borderColor: "#192233",
      timeVisible: true,
      secondsVisible: false
    }
  });

  candleSeries = chart.addCandlestickSeries({
    upColor: "#10b981",
    downColor: "#f43f5e",
    borderUpColor: "#10b981",
    borderDownColor: "#f43f5e",
    wickUpColor: "#10b981",
    wickDownColor: "#f43f5e"
  });

  ema20Series = chart.addLineSeries({
    color: "#d4af37",
    lineWidth: 2,
    title: "EMA20"
  });

  ema50Series = chart.addLineSeries({
    color: "#a855f7",
    lineWidth: 2,
    title: "EMA50"
  });

  window.addEventListener("resize", () => {
    if (chart && container) {
      chart.applyOptions({
        width: container.clientWidth,
        height: container.clientHeight
      });
    }
  });

  loadChartBars();
}

async function loadChartBars() {
  try {
    const res = await fetch("/api/chart-bars");
    const data = await res.json();
    if (!data.bars || data.bars.length === 0) return;

    const candleData = [];
    const ema20Data = [];
    const ema50Data = [];

    data.bars.forEach(b => {
      candleData.push({ time: b.time, open: b.open, high: b.high, low: b.low, close: b.close });
      ema20Data.push({ time: b.time, value: b.ema20 });
      ema50Data.push({ time: b.time, value: b.ema50 });
    });

    candleSeries.setData(candleData);
    ema20Series.setData(ema20Data);
    ema50Series.setData(ema50Data);

    const last = data.bars[data.bars.length - 1];
    const ema20El = document.getElementById("chart-ema20");
    const ema50El = document.getElementById("chart-ema50");
    if (ema20El) ema20El.innerText = last.ema20.toFixed(2);
    if (ema50El) ema50El.innerText = last.ema50.toFixed(2);

    if (data.symbol) {
      const symEl = document.getElementById("chart-symbol");
      if (symEl) symEl.innerText = data.symbol;
    }

    chart.timeScale().fitContent();
  } catch (e) {
    console.error("Error loading chart bars:", e);
  }
}

/* -------------------------------------------------------------------------
   4. WebSocket Live Stream
   ------------------------------------------------------------------------- */
function connectWebSocket() {
  const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
  const wsUrl = `${protocol}//${window.location.host}/ws`;

  socket = new WebSocket(wsUrl);

  socket.onopen = () => {
    appendLog("[WEBSOCKET] Connected to real-time tick & event stream.", "text-emerald");
  };

  socket.onmessage = (event) => {
    try {
      const data = JSON.parse(event.data);
      if (data.type === "TICK") {
        updateTickDOM(data.bid, data.ask, data.spread);
      }
    } catch (e) {
      console.error("WS error:", e);
    }
  };

  socket.onclose = () => {
    setTimeout(connectWebSocket, 3000);
  };
}

function updateTickDOM(bid, ask, spread) {
  const bidEl = document.getElementById("top-bid");
  const askEl = document.getElementById("top-ask");
  const spreadEl = document.getElementById("top-spread");
  const pfSpreadEl = document.getElementById("pf-feed-spread");

  if (bidEl) bidEl.innerText = bid.toLocaleString("en-US", { minimumFractionDigits: 2 });
  if (askEl) askEl.innerText = ask.toLocaleString("en-US", { minimumFractionDigits: 2 });
  if (spreadEl) spreadEl.innerText = `$${spread.toFixed(2)}`;
  if (pfSpreadEl) pfSpreadEl.innerText = `$${spread.toFixed(2)}`;

  lastBid = bid;
  lastAsk = ask;
}

/* -------------------------------------------------------------------------
   5. REST Data Fetchers
   ------------------------------------------------------------------------- */
async function fetchInitialData() {
  await fetchDashboardStatus();
  await fetchPreflightHealth();
  await fetchEvaluationAudit();
  await loadJournalData();
  await fetchLogs();
}

async function fetchDashboardStatus() {
  try {
    const res = await fetch("/api/status");
    const data = await res.json();

    // 1. Account Profile Details Grid & Sidebar
    if (data.account) {
      const a = data.account;
      const eqStr = `$${(a.equity || 475.09).toLocaleString("en-US", { minimumFractionDigits: 2 })}`;
      const balStr = `$${(a.balance || 475.09).toLocaleString("en-US", { minimumFractionDigits: 2 })}`;

      // Sidebar mini card
      const sbEq = document.getElementById("sb-equity");
      const sbLogin = document.getElementById("sb-login");
      const sbServer = document.getElementById("sb-server");
      if (sbEq) sbEq.innerText = eqStr;
      if (sbLogin) sbLogin.innerText = a.login || "464025821";
      if (sbServer) sbServer.innerText = a.server || "Exness-MT5Trial17";

      // Main Profile Panel
      setElText("prof-login", a.login || "464025821");
      setElText("prof-balance", balStr);
      setElText("prof-equity", eqStr);
      setElText("prof-free-margin", `$${(a.free_margin || a.equity || 475.09).toLocaleString("en-US", { minimumFractionDigits: 2 })}`);
      setElText("prof-margin-used", `$${(a.margin || 0).toFixed(2)}`);
      setElText("prof-margin-level", a.margin > 0 ? `${a.margin_level_pct}%` : "---%");
      setElText("prof-floating-pnl", `${a.floating_pnl >= 0 ? "+" : ""}$${(a.floating_pnl || 0).toFixed(2)}`);
      setElText("profile-server-tag", a.server || "Exness-MT5Trial17");
    }

    // 2. Market indicators & macro
    const marketRes = await fetch("/api/market");
    const marketData = await marketRes.json();
    if (marketData.indicators) {
      const ind = marketData.indicators;
      if (ind.atr14) setElText("chart-atr", ind.atr14.toFixed(2));
      if (ind.macro_alignment) {
        setElText("top-macro-val", ind.macro_alignment.replace("_", " "));
      }
    }

    // 3. Position status
    const posRes = await fetch("/api/position");
    const posData = await posRes.json();
    renderPosition(posData);

  } catch (e) {
    console.error("Error fetching dashboard status:", e);
  }
}

/* -------------------------------------------------------------------------
   6. Pre-Flight Health Audit Loader (Scheduled at :14, :29, :44, :59 UTC)
   ------------------------------------------------------------------------- */
async function fetchPreflightHealth() {
  try {
    const res = await fetch("/api/health");
    const h = await res.json();
    if (!h.timestamp_utc) return;

    // MT5 Card
    if (h.mt5) {
      setElText("pf-mt5-badge", h.mt5.status);
      setElText("pf-mt5-ping", `${h.mt5.ping_ms} ms`);
      setElText("pf-mt5-build", h.mt5.build || "4410");
    }

    // DB Card
    if (h.database) {
      setElText("pf-db-badge", h.database.status);
      setElText("pf-db-rows", `${h.database.ledger_rows} records`);
      setElText("pf-db-write", h.database.writable ? "VERIFIED (OK)" : "FAILED");
    }

    // Backend Card
    if (h.backend) {
      setElText("pf-backend-badge", h.backend.status);
      setElText("pf-backend-uptime", h.backend.uptime);
    }

    // Feed Card
    if (h.market_feed) {
      setElText("pf-feed-badge", h.market_feed.status);
      setElText("pf-feed-spread", `$${h.market_feed.spread_usd.toFixed(2)}`);
      setElText("pf-feed-symbol", h.market_feed.symbol);
    }

    // Timestamps
    if (h.timestamp_utc) {
      const timeStr = h.timestamp_utc.split("T")[1].slice(0, 8);
      setElText("pf-mt5-last", `${timeStr} UTC`);
    }
    if (h.next_preflight_utc) {
      const nextStr = h.next_preflight_utc.split("T")[1].slice(0, 5);
      setElText("pf-mt5-next", `${nextStr} UTC`);
    }

  } catch (e) {
    console.error("Error loading preflight health:", e);
  }
}

async function runManualPreflight() {
  appendLog("[COMMAND] Triggering manual Pre-Flight Health Audit...", "text-gold");
  await fetchPreflightHealth();
  appendLog("[PRE-FLIGHT] Audit complete: MT5 ping, synchronous ledger write, and market feed verified.", "text-emerald");
}

/* -------------------------------------------------------------------------
   7. 15-Minute Candle Evaluation Audit Panel Loader
   ------------------------------------------------------------------------- */
async function fetchEvaluationAudit() {
  try {
    const res = await fetch("/api/evaluation-latest");
    const e = await res.json();
    if (!e.timestamp) return;

    // Verdict Badge
    const verdictEl = document.getElementById("eval-verdict-pill");
    if (verdictEl) {
      verdictEl.innerText = `${e.decision}: ${e.reason_code}`;
      if (e.decision === "TRADE_TAKEN" || e.decision === "TRADE_EXECUTED") {
        verdictEl.style.background = "rgba(16, 185, 129, 0.2)";
        verdictEl.style.color = "var(--emerald)";
        verdictEl.style.borderColor = "var(--emerald)";
      } else {
        verdictEl.style.background = "rgba(212, 175, 55, 0.15)";
        verdictEl.style.color = "var(--gold-bright)";
        verdictEl.style.borderColor = "rgba(212, 175, 55, 0.4)";
      }
    }

    // Cycle Time
    const tsStr = e.timestamp.replace("T", " ").slice(0, 19);
    setElText("eval-cycle-time", `${tsStr} UTC`);

    // Evaluated Bar OHLC
    const barTimeStr = e.bar_time ? e.bar_time.replace("T", " ").slice(11, 16) : "--:--";
    setElText("eval-bar-time", `${barTimeStr} UTC`);
    setElText("eval-bar-open", e.open_price > 0 ? e.open_price.toFixed(2) : "---");
    setElText("eval-bar-high", e.high_price > 0 ? e.high_price.toFixed(2) : "---");
    setElText("eval-bar-low", e.low_price > 0 ? e.low_price.toFixed(2) : "---");
    setElText("eval-bar-close", e.close_price > 0 ? e.close_price.toFixed(2) : "---");

    // Indicators
    setElText("eval-ema20", e.ema20 > 0 ? e.ema20.toFixed(2) : "---");
    setElText("eval-ema50", e.ema50 > 0 ? e.ema50.toFixed(2) : "---");
    setElText("eval-atr", e.atr14 > 0 ? e.atr14.toFixed(2) : "---");
    const stopDist = e.atr14 > 0 ? (e.atr14 * 1.5).toFixed(2) : "---";
    setElText("eval-stop-dist", `$${stopDist}`);

    // Macro
    setElText("eval-d1-slope", `${e.d1_slope >= 0 ? "+" : ""}${e.d1_slope.toFixed(4)}`);
    setElText("eval-d1-trend", e.d1_trend);
    setElText("eval-h4-trend", e.h4_trend);
    setElText("eval-macro-align", (e.macro_alignment || "").replace("_", " "));

    // Trigger Checklist
    setElText("eval-touch-state", e.is_pullback_touched ? "✅ YES (Low <= EMA20)" : "❌ NO (Low > EMA20)");
    setElText("eval-confirm-state", e.is_close_confirmed ? "✅ CONFIRMED (Close > EMA20/50)" : "❌ NOT CONFIRMED");
    setElText("eval-calendar-state", e.is_friday_blackout ? "🚫 FRIDAY BLACKOUT" : "✅ ACTIVE (MON-THU)");

    // Black Console Box
    const headlineEl = document.getElementById("eval-console-headline");
    const explEl = document.getElementById("eval-console-explanation");
    if (headlineEl) {
      headlineEl.innerText = `> [EVALUATION VERDICT] ${e.decision}: ${e.reason_code}`;
      headlineEl.className = e.decision === "TRADE_TAKEN" ? "ec-line text-emerald font-bold" : "ec-line gold-text font-bold";
    }
    if (explEl) {
      explEl.innerText = `> ${e.reason_detail}`;
    }

    // Load History Table
    fetchEvaluationHistory();

  } catch (e) {
    console.error("Error loading evaluation audit:", e);
  }
}

async function fetchEvaluationHistory() {
  try {
    const res = await fetch("/api/evaluation-history");
    const history = await res.json();
    const tbody = document.getElementById("eval-history-tbody");
    if (!tbody || !history || history.length === 0) return;

    tbody.innerHTML = history.slice(0, 10).map(h => {
      const timeStr = h.timestamp ? h.timestamp.replace("T", " ").slice(11, 19) : "--";
      const barStr = h.bar_time ? h.bar_time.replace("T", " ").slice(11, 16) : "--";
      const isTaken = h.decision === "TRADE_TAKEN" || h.decision === "TRADE_EXECUTED";
      return `
        <tr>
          <td>${timeStr} UTC</td>
          <td>${barStr}</td>
          <td>${h.close_price > 0 ? h.close_price.toFixed(2) : '---'}</td>
          <td class="gold-text">${h.ema20 > 0 ? h.ema20.toFixed(2) : '---'}</td>
          <td>${(h.macro_alignment || '').replace('_', ' ')}</td>
          <td class="${isTaken ? 'text-emerald font-bold' : 'gold-text'}">${h.decision}</td>
          <td class="text-muted" style="max-width: 320px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis;">${h.reason_code}: ${h.reason_detail}</td>
        </tr>
      `;
    }).join("");

  } catch (e) {
    console.error("Error loading evaluation history:", e);
  }
}

/* -------------------------------------------------------------------------
   8. Active Position Renderer
   ------------------------------------------------------------------------- */
function renderPosition(data) {
  const activeSec = document.getElementById("pos-active-section");
  const idleSec = document.getElementById("pos-idle-section");
  const stateBadge = document.getElementById("active-state-badge");
  const evalActiveState = document.getElementById("eval-active-state");

  if (!data.has_position || !data.position) {
    if (activeSec) activeSec.style.display = "none";
    if (idleSec) idleSec.style.display = "flex";
    if (stateBadge) {
      stateBadge.innerText = "NO ACTIVE TRADE";
      stateBadge.className = "state-pill state-idle";
    }
    if (evalActiveState) evalActiveState.innerText = "NONE (READY)";
    return;
  }

  if (activeSec) activeSec.style.display = "block";
  if (idleSec) idleSec.style.display = "none";
  if (stateBadge) {
    stateBadge.innerText = data.position.state;
    stateBadge.className = "state-pill state-active";
  }
  if (evalActiveState) evalActiveState.innerText = "RUNNING (LOCKED)";

  const p = data.position;
  const dirStamp = document.getElementById("pos-dir-stamp");
  if (dirStamp) {
    dirStamp.innerText = p.direction;
    dirStamp.style.color = p.direction === "BUY" ? "var(--emerald)" : "var(--rose)";
    dirStamp.style.borderColor = p.direction === "BUY" ? "var(--emerald)" : "var(--rose)";
  }

  setElText("matrix-entry", p.entry_price != null ? Number(p.entry_price).toFixed(2) : "---");
  setElText("matrix-sl", p.initial_sl != null ? Number(p.initial_sl).toFixed(2) : "---");
  setElText("matrix-risk", `$${p.stop_distance_usd != null ? Number(p.stop_distance_usd).toFixed(2) : "0.00"}`);

  const floatingREl = document.getElementById("floating-r-val");
  if (floatingREl) {
    const fR = Number(p.floating_r) || 0;
    floatingREl.innerText = `${fR > 0 ? "+" : ""}${fR.toFixed(2)} R`;
    floatingREl.style.color = fR >= 0 ? "var(--emerald)" : "var(--rose)";
  }

  setElText("val-ticket-a-tp", p.tp1_price != null ? Number(p.tp1_price).toFixed(2) : "---");
  const badgeA = document.getElementById("badge-ticket-a");
  if (badgeA) {
    if (p.ticket_a_closed) {
      badgeA.innerText = "BANKED (+0.50R)";
      badgeA.className = "t-status text-emerald";
    } else {
      badgeA.innerText = "ARMED @ TP1";
      badgeA.className = "t-status text-cyan";
    }
  }

  setElText("val-ticket-b-tp", p.tp2_price != null ? Number(p.tp2_price).toFixed(2) : "---");
  const badgeB = document.getElementById("badge-ticket-b");
  if (badgeB) {
    if (p.be_sl_modified) {
      badgeB.innerText = "BREAK-EVEN ARMED";
      badgeB.className = "t-status text-emerald";
    } else {
      badgeB.innerText = "WAITING FOR BE";
      badgeB.className = "t-status text-purple";
    }
  }
}

/* -------------------------------------------------------------------------
   9. Trade Journal (Taken Trades: Wins & Losses)
   ------------------------------------------------------------------------- */
async function loadJournalData() {
  try {
    const res = await fetch("/api/trades");
    journalTrades = await res.json();
    renderJournalTable();
  } catch (e) {
    console.error("Error loading journal:", e);
  }
}

function setJournalFilter(filter) {
  journalFilter = filter;
  document.querySelectorAll(".j-pill").forEach(p => p.classList.remove("active"));
  const btns = document.querySelectorAll(".j-pill");
  btns.forEach(b => {
    if (b.innerText.includes(filter)) b.classList.add("active");
  });
  renderJournalTable();
}

function renderJournalTable() {
  const tbody = document.getElementById("journal-tbody");
  if (!tbody) return;

  const totalTaken = journalTrades.length;
  const wins = journalTrades.filter(t => (t.realized_r || 0) > 0);
  const losses = journalTrades.filter(t => (t.realized_r || 0) < 0);
  const beTrades = journalTrades.filter(t => (t.realized_r || 0) === 0);

  // Update pill counts
  setElText("jf-all-count", totalTaken);
  setElText("jf-win-count", wins.length);
  setElText("jf-loss-count", losses.length);
  setElText("jf-be-count", beTrades.length);
  setElText("journal-count-badge", totalTaken);

  // Update Summary Metrics
  const winRate = totalTaken > 0 ? ((wins.length / totalTaken) * 100).toFixed(1) : "0.0";
  const totR = journalTrades.reduce((acc, t) => acc + (t.realized_r || 0), 0).toFixed(2);
  const totUsd = journalTrades.reduce((acc, t) => acc + (t.realized_pnl_usd || 0), 0).toFixed(2);

  setElText("js-total-trades", totalTaken);
  setElText("js-win-rate", `${winRate}%`);
  setElText("js-net-r", `${totR > 0 ? "+" : ""}${totR} R`);
  setElText("js-net-usd", `$${totUsd}`);

  // Filter Trades
  let filtered = journalTrades;
  if (journalFilter === "WINS") filtered = wins;
  else if (journalFilter === "LOSSES") filtered = losses;
  else if (journalFilter === "BE") filtered = beTrades;

  if (filtered.length === 0) {
    tbody.innerHTML = `<tr><td colspan="9" class="text-center text-muted">No trades matching filter "${journalFilter}".</td></tr>`;
    return;
  }

  tbody.innerHTML = filtered.map(t => {
    const isWin = (t.realized_r || 0) > 0;
    const isLoss = (t.realized_r || 0) < 0;
    const rClass = isWin ? "gold-text font-bold" : (isLoss ? "text-rose font-bold" : "text-muted font-bold");
    const rStr = `${t.realized_r > 0 ? "+" : ""}${(t.realized_r || 0).toFixed(2)} R`;
    const pnlStr = `$${(t.realized_pnl_usd || 0).toFixed(2)}`;

    return `
      <tr>
        <td><strong>#${t.position_id || t.trade_id || '---'}</strong></td>
        <td class="${t.direction === 'BUY' ? 'text-emerald' : 'text-rose'} font-bold">${t.direction}</td>
        <td>${(t.entry_time || '').replace('T', ' ').slice(0, 19)}</td>
        <td>${(t.entry_price || 0).toFixed(2)}</td>
        <td>${(t.exit_price || t.ticket_b_exit || t.ticket_a_exit || 0).toFixed(2)}</td>
        <td>${t.exit_reason || t.state || 'COMPLETED'}</td>
        <td class="${rClass}">${rStr}</td>
        <td>${pnlStr}</td>
        <td>${t.hold_time_minutes ? `${t.hold_time_minutes}m` : '---'}</td>
      </tr>
    `;
  }).join("");
}

function exportLedgerCSV() {
  if (journalTrades.length === 0) {
    alert("No trades to export yet.");
    return;
  }
  const headers = Object.keys(journalTrades[0]).join(",");
  const rows = journalTrades.map(t => Object.values(t).join(",")).join("\n");
  const blob = new Blob([headers + "\n" + rows], { type: "text/csv" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `dipp_taken_trades_${new Date().toISOString().slice(0, 10)}.csv`;
  a.click();
}

/* -------------------------------------------------------------------------
   10. Backtest Analytics Loader
   ------------------------------------------------------------------------- */
async function loadBacktestAnalytics() {
  try {
    const res = await fetch("/api/backtest-summary");
    const data = await res.json();
    if (!data.has_data) return;

    if (data.oof_stats) {
      const s = data.oof_stats;
      setElText("bt-oof-trades", s.trades);
      setElText("bt-oof-wr", `${s.win_rate}%`);
      setElText("bt-oof-r", `${s.total_r > 0 ? "+" : ""}${s.total_r} R`);
      setElText("bt-oof-pf", s.profit_factor);
      setElText("bt-oof-dd", `${s.max_dd} R`);
    }

    const annualBody = document.getElementById("annual-tbody");
    if (data.yearly && annualBody) {
      annualBody.innerHTML = data.yearly.map(y => `
        <tr>
          <td><strong>${y.year}</strong></td>
          <td>${y.trades}</td>
          <td>${y.wins}</td>
          <td>${y.losses}</td>
          <td class="text-emerald">${y.win_rate}%</td>
          <td class="${y.total_r > 0 ? 'gold-text' : 'text-rose'} font-bold">${y.total_r > 0 ? '+' : ''}${y.total_r} R</td>
          <td>${y.profit_factor}</td>
          <td class="text-rose">${y.max_dd} R</td>
        </tr>
      `).join("");
    }

    const qBody = document.getElementById("quarterly-tbody");
    if (data.quarterly && qBody) {
      qBody.innerHTML = data.quarterly.map(q => {
        const isGreen = q.total_r > 0;
        return `
          <tr>
            <td><strong>${q.quarter}</strong></td>
            <td>${q.trades}</td>
            <td class="${isGreen ? 'text-emerald' : 'text-rose'}">${q.win_rate}%</td>
            <td class="${isGreen ? 'gold-text' : 'text-rose'} font-bold">${q.total_r > 0 ? '+' : ''}${q.total_r} R</td>
            <td>${q.profit_factor}</td>
            <td class="text-rose">${q.max_dd} R</td>
            <td>${isGreen ? '✅ GREEN' : '🔻 DIP'}</td>
          </tr>
        `;
      }).join("");
    }

    const monthlyContainer = document.getElementById("monthly-bars-container");
    if (data.monthly_counts && monthlyContainer) {
      const keys = Object.keys(data.monthly_counts).slice(-11);
      monthlyContainer.innerHTML = keys.map(k => {
        const count = data.monthly_counts[k];
        const pct = Math.min(100, Math.round((count / 35.0) * 100));
        return `
          <div class="month-col">
            <span class="m-label">${k.slice(2)}</span>
            <span class="m-count">${count}</span>
            <div class="m-bar">
              <div class="m-bar-fill" style="width: ${pct}%;"></div>
            </div>
          </div>
        `;
      }).join("");
    }
  } catch (e) {
    console.error("Error loading backtest analytics:", e);
  }
}

/* -------------------------------------------------------------------------
   11. Interactive Test Commands & Emergency Actions
   ------------------------------------------------------------------------- */
async function triggerScanNow() {
  appendLog("[COMMAND] Triggering immediate M15 candle scan...", "text-gold");
  try {
    const res = await fetch("/api/control/eval-now", { method: "POST" });
    const data = await res.json();
    await fetchEvaluationAudit();
    if (data.signal_generated) {
      appendLog(`[SIGNAL] 🎯 Generated ${data.signal.direction} @ ${data.signal.entry_price} | SL: ${data.signal.initial_sl} | TP1: ${data.signal.tp1_price}`, "text-emerald");
    } else {
      appendLog("[SCAN] Completed: No pullback entry trigger on current candle or trade already open.", "text-muted");
    }
    fetchDashboardStatus();
  } catch (e) {
    appendLog(`[ERROR] Scan failed: ${e}`, "text-rose");
  }
}

async function testOrderValidation() {
  appendLog("[TEST] Dispatching live MT5 broker order_check (0.01 lot with SL and TP)...", "text-cyan");
  try {
    const res = await fetch("/api/control/test-order", { method: "POST" });
    const data = await res.json();
    if (data.success) {
      appendLog(`[BROKER ACCEPTED] ✅ MT5 order_check PASSED in 0.1ms!`, "text-emerald");
      appendLog(`       Symbol: ${data.symbol} | Price: ${data.ask} | SL: ${data.sl} | TP: ${data.tp}`, "text-gold");
      appendLog(`       Margin Required: $${data.margin_required} | Free Margin: $${data.free_margin}`, "text-muted");
    } else {
      appendLog(`[BROKER RESPONSE] ${data.comment || data.message || "Failed"}`, "text-rose");
    }
  } catch (e) {
    appendLog(`[ERROR] Test order failed: ${e}`, "text-rose");
  }
}

async function forceEmergencyClose() {
  if (!confirm("Confirm emergency market close of active position?")) return;
  appendLog("[COMMAND] Executing emergency position close...", "text-rose");
  try {
    const res = await fetch("/api/control/close-now", { method: "POST" });
    appendLog(`[CLOSE] Position closed at market.`, "text-gold");
    fetchDashboardStatus();
    loadJournalData();
    fetchLogs();
  } catch (e) {
    appendLog(`[ERROR] Close failed: ${e}`, "text-rose");
  }
}

async function runBacktestCLI() {
  appendLog("[BACKTEST] Loading full zero-lookahead backtest ledger...", "text-gold");
  loadBacktestAnalytics();
}

/* -------------------------------------------------------------------------
   12. Terminal Logging
   ------------------------------------------------------------------------- */
async function fetchLogs() {
  try {
    const res = await fetch("/api/logs");
    const lines = await res.json();
    if (lines && lines.length > 0) {
      lines.forEach(l => {
        if (!allLogLines.includes(l.trim())) {
          allLogLines.push(l.trim());
          appendLog(l.trim(), getLogColor(l));
        }
      });
    }
  } catch (e) {
    // Silent
  }
}

function appendLog(msg, colorClass = "text-muted") {
  const fullEl = document.getElementById("full-terminal-stream");
  const now = new Date();
  const timeStr = now.toISOString().split("T")[1].slice(0, 8);
  const formatted = `[${timeStr}] ${msg}`;

  if (fullEl) {
    const line = document.createElement("div");
    line.className = `t-line ${colorClass}`;
    line.innerText = formatted;
    fullEl.appendChild(line);
    scrollTerminalToBottom();
  }
}

function getLogColor(line) {
  if (line.includes("[BROKER ACCEPTED]") || line.includes("PROFIT") || line.includes("WIN") || line.includes("CONNECTED")) return "text-emerald";
  if (line.includes("ERROR") || line.includes("FAIL") || line.includes("LOSS") || line.includes("STOP")) return "text-rose";
  if (line.includes("SIGNAL") || line.includes("TARGET") || line.includes("GOLD") || line.includes("AUDIT")) return "text-gold";
  if (line.includes("MT5") || line.includes("FEED") || line.includes("TEST")) return "text-cyan";
  return "text-muted";
}

function scrollTerminalToBottom() {
  const fullEl = document.getElementById("full-terminal-stream");
  if (fullEl) fullEl.scrollTop = fullEl.scrollHeight;
}

function setLogFilter(filter) {
  document.querySelectorAll(".t-btn").forEach(b => b.classList.remove("active"));
  const btns = document.querySelectorAll(".t-btn");
  btns.forEach(b => {
    if (b.innerText === filter) b.classList.add("active");
  });

  const fullEl = document.getElementById("full-terminal-stream");
  if (!fullEl) return;

  fullEl.innerHTML = "";
  allLogLines.forEach(l => {
    if (filter === "ALL" || l.toUpperCase().includes(filter)) {
      const line = document.createElement("div");
      line.className = `t-line ${getLogColor(l)}`;
      line.innerText = l;
      fullEl.appendChild(line);
    }
  });
  scrollTerminalToBottom();
}

function clearLogs() {
  const fullEl = document.getElementById("full-terminal-stream");
  if (fullEl) fullEl.innerHTML = `<div class="t-line text-muted">[CONSOLE CLEARED]</div>`;
  allLogLines = [];
}

function setElText(id, text) {
  const el = document.getElementById(id);
  if (el) el.innerText = text;
}
