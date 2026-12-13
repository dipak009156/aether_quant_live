@echo off
title Aether-Quant AQ-Live // 12-Bot Personal Engine (Port 8081)
color 0B

echo ===============================================================================
echo                 AETHER-QUANT AQ-LIVE // 12-BOT LIVE RUNNER
echo ===============================================================================
echo  Instrument: XAUUSD (Gold)
echo  Portfolio:  4 Opt4 Funded-Shield + 8 Hydrogen C5 Growth (12 Bots)
echo  Risk:       1.50%% Compounding * rscale (0.01 floor, Hedging ON)
echo  Broker:     MetaTrader 5 Live (Magic 430043)
echo  Cockpit:    http://localhost:8081/
echo ===============================================================================
echo.

cd /d "%~dp0"

:loop
echo [%date% %time%] Launching Aether Quant AQ-Live Engine...
if exist "venv\Scripts\python.exe" (
    venv\Scripts\python.exe run_live.py --port 8081
) else (
    python run_live.py --port 8081
)

echo.
echo [%date% %time%] Process stopped or crashed. Restarting in 5 seconds...
timeout /t 5 /nobreak >nul
goto loop
