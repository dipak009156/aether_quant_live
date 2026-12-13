# Windows Task Scheduler registration script for Aether Quant AQ-Live
# Runs every 60 minutes aligned with H1 candle closes

$TaskName = "Aether_AQ_Live_H1_Candle_Sync"
$RootDir = Split-Path -Parent $PSScriptRoot
$VenvPython = Join-Path $RootDir "venv\Scripts\python.exe"
$PythonPath = if (Test-Path $VenvPython) { $VenvPython } else { (Get-Command python).Source }
$ScriptPath = Join-Path $PSScriptRoot "run_candle_eval.py"

Write-Host "Registering Windows Task Scheduler Job: $TaskName"
Write-Host "Python: $PythonPath"
Write-Host "Script: $ScriptPath"

# Align start to the next top-of-hour + 2 seconds, repeating every 60 minutes
$Now = Get-Date
$NextHour = $Now.Date.AddHours($Now.Hour + 1).AddSeconds(2)

$Action = New-ScheduledTaskAction -Execute $PythonPath -Argument "`"$ScriptPath`"" -WorkingDirectory $RootDir
$Trigger = New-ScheduledTaskTrigger -Once -At $NextHour -RepetitionInterval (New-TimeSpan -Hours 1) -RepetitionDuration ([TimeSpan]::MaxValue)
$Settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 5)

Register-ScheduledTask -TaskName $TaskName -Action $Action -Trigger $Trigger -Settings $Settings -Force

Write-Host "Task '$TaskName' registered successfully (starts $NextHour, repeats hourly)!"
Write-Host "To remove: Unregister-ScheduledTask -TaskName '$TaskName' -Confirm:`$false"
