# agent-sync cockpit deploy template.
# ASCII only in this file - do not add non-ASCII comments (PowerShell 5.1 reads
# no-BOM UTF-8 as GBK and Chinese text can break the script).
# EDIT the three settings below for your machine, then leave the rest alone.
$ErrorActionPreference = "Stop"

$APP_DIR   = "D:\path\to\agent-cockpit"                # <-- EDIT: cockpit install dir
$APP_EXE   = "agent-cockpit.exe"                       # <-- EDIT: running exe name
$BUILD_EXE = Join-Path $APP_DIR "target\release\agent-cockpit.exe"  # new exe from build

$procName = $APP_EXE -replace '\.exe$',''

# 1. multi-instance check: replace only when exactly one instance runs.
$procs = @(Get-Process -Name $procName -ErrorAction SilentlyContinue)
if ($procs.Count -gt 1) {
    Write-Output "ABORT: $($procs.Count) cockpit instances running (multi-instance race). Close the extras first."
    exit 1
}
if ($procs.Count -eq 0) {
    Write-Output "WARN: no running instance found; copying new exe without rename."
}

# 2. the new exe must exist before we touch anything.
if (-not (Test-Path $BUILD_EXE)) {
    Write-Output "ABORT: build output missing: $BUILD_EXE"
    exit 1
}

# 3. zero-downtime swap: rename the running exe, then copy the new one in.
if ($procs.Count -eq 1) {
    $stamp  = Get-Date -Format "yyyyMMdd-HHmmss"
    $backup = Join-Path $APP_DIR "$procName-$stamp.exe.bak"
    Rename-Item (Join-Path $APP_DIR $APP_EXE) $backup -Force
    Copy-Item $BUILD_EXE (Join-Path $APP_DIR $APP_EXE)
    Write-Output "swapped: old exe kept at $backup"
} else {
    Copy-Item $BUILD_EXE (Join-Path $APP_DIR $APP_EXE)
}

# 4. restart with the new exe.
Start-Process (Join-Path $APP_DIR $APP_EXE)
Write-Output "restarted: $APP_EXE"
exit 0
