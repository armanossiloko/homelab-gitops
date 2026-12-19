# Runs on the watched Windows PC, started by pc_watch.py over SSH; nothing is
# installed there. Prints one line at a time:
#   cut <record id> <crash code> <1 if the power button was held>
#                  the last time Windows started without having shut down
#   beat <0|1|->   every 15 s; whether T3 Code answers (-: not checked)
#   leaving        Windows is shutting down, restarting, signing out or
#                  going to sleep
$ProgressPreference = 'SilentlyContinue'
$ErrorActionPreference = 'Stop'
$port = __T3_PORT__
function Send([string]$line) { [Console]::Out.WriteLine($line); [Console]::Out.Flush() }

# 1074 shutdown requested, 187 sleep/power-off requested, 42 entering sleep or
# fast-startup shutdown, 7002 signing out (the only early sign of some restarts)
$query = New-Object System.Diagnostics.Eventing.Reader.EventLogQuery 'System', ([System.Diagnostics.Eventing.Reader.PathType]::LogName),
  ("*[System[(Provider[@Name='User32'] and EventID=1074) or (Provider[@Name='Microsoft-Windows-Kernel-Power'] and (EventID=42 or EventID=187))" +
   " or (Provider[@Name='Microsoft-Windows-Winlogon'] and EventID=7002)]]")
$watcher = New-Object System.Diagnostics.Eventing.Reader.EventLogWatcher $query
Register-ObjectEvent $watcher EventRecordWritten -SourceIdentifier power | Out-Null
$watcher.Enabled = $true

$cut = Get-WinEvent -FilterHashtable @{ LogName = 'System'; ProviderName = 'Microsoft-Windows-Kernel-Power'; Id = 41 } -MaxEvents 1 -ErrorAction SilentlyContinue
if ($cut) {
  $data = @{}
  ([xml]$cut.ToXml()).Event.EventData.Data | ForEach-Object { $data[$_.Name] = $_.'#text' }
  $held = [int](($data['PowerButtonTimestamp'] -as [uint64]) -gt 0 -or $data['LongPowerButtonPressDetected'] -eq 'true')
  Send "cut $($cut.RecordId) $($data['BugcheckCode']) $held"
}

while ($true) {
  $t3 = '-'
  if ($port) {
    $t3 = 0
    try {
      $request = [Net.WebRequest]::Create("http://127.0.0.1:$port/")
      $request.Timeout = 5000
      $request.Proxy = $null
      $response = $request.GetResponse()
      if ([int]$response.StatusCode -eq 200) { $t3 = 1 }
      $response.Close()
    } catch {}
  }
  Send "beat $t3"
  if (Wait-Event -SourceIdentifier power -Timeout 15) {
    Send 'leaving'
    Get-Event -SourceIdentifier power | Remove-Event
  }
}
