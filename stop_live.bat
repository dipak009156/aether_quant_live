@echo off
title Stop Aether-Quant AQ-Live Engine
color 0C

echo Stopping Aether Quant AQ-Live Trading Engine on port 8081...

for /f "tokens=5" %%a in ('netstat -aon ^| findstr :8081') do (
    echo Terminating PID %%a...
    taskkill /F /PID %%a 2>nul
)

echo Done. Port 8081 is freed.
pause
