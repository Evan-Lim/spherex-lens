# Registers a Windows scheduled task that restarts the v19 data queue if it stopped
# (every 15 minutes, and when you log on). It only runs "queue22.py ensure", which does nothing if the queue is alive.
# Run once in PowerShell:   powershell -ExecutionPolicy Bypass -File C:\Users\User\spherex-ml\v19\train21\register_queue_task.ps1
# Remove later with:        Unregister-ScheduledTask -TaskName "SPHEREx-Lens v19 data queue" -Confirm:$false
$py = "C:\Users\User\spherex-ml\.venv\Scripts\pythonw.exe"
$q  = "C:\Users\User\spherex-ml\v19\train21\queue22.py"
$a  = New-ScheduledTaskAction -Execute $py -Argument "`"$q`" ensure" -WorkingDirectory "C:\Users\User\spherex-ml\v19\train21"
$t  = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 15)
$l  = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$s  = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 5) -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName "SPHEREx-Lens v19 data queue" -Action $a -Trigger @($t, $l) -Settings $s `
  -Description "Restarts the v19 data queue (queue22.py ensure) if it stopped." | Out-Null
Get-ScheduledTask -TaskName "SPHEREx-Lens v19 data queue" | Select-Object TaskName, State
