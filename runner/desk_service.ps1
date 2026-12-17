[CmdletBinding()]
param([ValidateSet('Install','Status','Remove')] [string]$Action='Status')
$ErrorActionPreference='Stop'
$name = 'Runner Desk Notes'
$repo = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$python = (Get-Command pythonw.exe -CommandType Application | Select-Object -First 1).Source
$arguments = '-B runner/runner_desk.py --notes-worker --port 8797'
$task = Get-ScheduledTask -TaskName $name -TaskPath '\' -ErrorAction SilentlyContinue
if ($task -and ($task.Actions.Count -ne 1 -or $task.Actions[0].WorkingDirectory -ne $repo -or
    $task.Actions[0].Execute -ne $python -or $task.Actions[0].Arguments -ne $arguments)) {
    throw 'A different application owns this task name.'
}
if ($Action -eq 'Install') {
    if (!$task) {
        $account = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
        $run = New-ScheduledTaskAction -Execute $python -Argument $arguments -WorkingDirectory $repo
        $login = New-ScheduledTaskTrigger -AtLogOn -User $account
        $principal = New-ScheduledTaskPrincipal -UserId $account -LogonType Interactive -RunLevel Limited
        $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 12 -RestartInterval (New-TimeSpan -Minutes 1) -MultipleInstances IgnoreNew
        Register-ScheduledTask -TaskName $name -Action $run -Trigger $login -Settings $settings -Principal $principal -Description 'Local Runner Desk for Notes. Starts the dashboard only. Does not approve, start or resume AI builds.' | Out-Null
    }
    if (!(Get-NetTCPConnection -State Listen -LocalPort 8797 -ErrorAction SilentlyContinue)) {
        Start-ScheduledTask -TaskName $name
    }
}
if ($Action -eq 'Remove' -and $task) {
    Unregister-ScheduledTask -TaskName $name -Confirm:$false
    return
}
Get-ScheduledTask -TaskName $name -TaskPath '\' | Select-Object TaskName,State
