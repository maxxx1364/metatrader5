<#
  Arena of Systems - run the MT5 Strategy Tester from the command line.

  Runs two tests for one Expert Advisor and saves the HTML reports:
    1. backtest       (main period)
    2. out_of_sample  (later period the EA was NOT tuned on)

  Usage (PowerShell, MetaTrader 5 must be CLOSED first):
    .\run_arena_tests.ps1 -Expert "Solin_Pilot_Lean" -Symbol XAUUSD -Period H1

  The EA file must already be in <MT5 data folder>\MQL5\Experts\.
  Reports are copied to .\arena-reports\ next to this script.
#>
param(
    [Parameter(Mandatory = $true)] [string] $Expert,   # name inside MQL5\Experts, no extension
    [Parameter(Mandatory = $true)] [string] $Symbol,
    [string] $Period = "H1",
    [string] $BacktestFrom = "2022.01.01",
    [string] $BacktestTo = "2024.12.31",
    [string] $OosFrom = "2025.01.01",
    [string] $OosTo = "2025.11.30",
    [int]    $Deposit = 10000,
    [string] $Currency = "USD",
    [string] $Leverage = "1:100",
    # 4 = every tick based on real ticks (most realistic), 1 = 1-minute OHLC (faster)
    [int]    $Model = 4,
    [string] $TerminalPath = ""
)

$ErrorActionPreference = "Stop"

function Find-Terminal {
    $candidates = @(
        "$env:ProgramFiles\MetaTrader 5\terminal64.exe",
        "${env:ProgramFiles(x86)}\MetaTrader 5\terminal64.exe"
    )
    $candidates += Get-ChildItem "$env:ProgramFiles" -Directory -ErrorAction SilentlyContinue |
        ForEach-Object { Join-Path $_.FullName "terminal64.exe" }
    foreach ($c in $candidates) { if ($c -and (Test-Path $c)) { return $c } }
    throw "terminal64.exe not found. Pass it with -TerminalPath 'C:\...\terminal64.exe'"
}

if (-not $TerminalPath) { $TerminalPath = Find-Terminal }
if (Get-Process terminal64 -ErrorAction SilentlyContinue) {
    throw "MetaTrader 5 is running. Close it first, then run this script again."
}

$outDir = Join-Path $PSScriptRoot "arena-reports"
New-Item -ItemType Directory -Force -Path $outDir | Out-Null

# MT5 writes the report relative to its data folder; find the newest one afterwards.
$dataRoot = Join-Path $env:APPDATA "MetaQuotes\Terminal"
$safeName = ($Expert -replace '[\\/:*?"<>| ]', '_')

$runs = @(
    @{ Name = "backtest";      From = $BacktestFrom; To = $BacktestTo },
    @{ Name = "out_of_sample"; From = $OosFrom;      To = $OosTo }
)

foreach ($run in $runs) {
    $reportName = "arena_${safeName}_$($run.Name)"
    $ini = Join-Path $outDir "$reportName.ini"
    @"
[Tester]
Expert=$Expert
Symbol=$Symbol
Period=$Period
Model=$Model
FromDate=$($run.From)
ToDate=$($run.To)
ForwardMode=0
Deposit=$Deposit
Currency=$Currency
Leverage=$Leverage
ExecutionMode=0
Optimization=0
Visual=0
Report=$reportName
ReplaceReport=1
ShutdownTerminal=1
"@ | Out-File -FilePath $ini -Encoding Unicode

    Write-Host "Running $($run.Name): $Expert $Symbol $Period $($run.From) - $($run.To) ..."
    $started = Get-Date
    Start-Process -FilePath $TerminalPath -ArgumentList "/config:`"$ini`"" -Wait

    $report = Get-ChildItem $dataRoot, (Split-Path $TerminalPath) -Recurse -File `
                -Include "$reportName.htm", "$reportName.html" -ErrorAction SilentlyContinue |
              Where-Object { $_.LastWriteTime -ge $started } |
              Sort-Object LastWriteTime -Descending | Select-Object -First 1
    if (-not $report) {
        Write-Warning "No report found for $($run.Name). Check the Journal tab in MT5 (symbol name, dates, EA name)."
        continue
    }
    $dest = Join-Path $outDir "$reportName$($report.Extension)"
    Copy-Item $report.FullName $dest -Force
    Write-Host "  saved: $dest"
}

Write-Host ""
Write-Host "Done. Send the .htm files in $outDir to the Arena."
