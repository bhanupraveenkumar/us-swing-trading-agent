# Windows starter for the US swing-trading agent (Alpaca PAPER only).
# Prompts for your paper keys, keeps them only in this session's
# environment variables, and clears them when finished.
# Default: connection check + dry run (no orders).
# Paper orders:  .\START_HERE_WINDOWS.ps1 -ExecutePaper

param([switch]$ExecutePaper)

$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot

$py = Get-Command py -ErrorAction SilentlyContinue
if (-not $py) {
    Write-Host "Python launcher (py) not found."
    Write-Host "Install Python 3.10+ from https://www.python.org/downloads/"
    Write-Host "During install, tick 'Add python.exe to PATH', then run this again."
    exit 1
}
& py --version

Write-Host ""
Write-Host "Starter version 5."
Write-Host "Paste tip: in this window, RIGHT-CLICK to paste."
Write-Host "Ctrl+V does not paste in older Windows consoles."
Write-Host ""

$keyId = ""
while ([string]::IsNullOrWhiteSpace($keyId)) {
    $keyId = Read-Host "Paste your Alpaca PAPER Key ID, then press Enter"
    if ([string]::IsNullOrWhiteSpace($keyId)) {
        Write-Host "That came through empty - the paste did not register. Try right-click to paste."
    }
}
$keyId = ($keyId -replace "\s", "").Trim('"').Trim("'")
Write-Host "Key ID received ($($keyId.Length) characters, starts with '$($keyId.Substring(0, [Math]::Min(2, $keyId.Length)))')."
if ($keyId.StartsWith("PA")) {
    Write-Host "STOP: that is your paper ACCOUNT NUMBER (PA...), not an API Key ID."
    Write-Host "In Alpaca Paper Trading, open the API Keys panel, click Generate New Key,"
    Write-Host "and use the Key ID shown there - it starts with PK and is about 20 characters."
    exit 1
}
if ($keyId.StartsWith("AK")) {
    Write-Host "STOP: that looks like a LIVE key (AK...). This agent only accepts PAPER keys (PK...)."
    Write-Host "In Alpaca, switch the dashboard to Paper Trading, then generate keys there."
    exit 1
}
if (-not $keyId.StartsWith("PK")) {
    Write-Host "WARNING: paper Key IDs usually start with PK. If the check fails with 401,"
    Write-Host "you may have pasted an OAuth Client ID or swapped the key and secret."
}

$secret = ""
while ([string]::IsNullOrWhiteSpace($secret)) {
    $secureSecret = Read-Host "Paste your Alpaca PAPER Secret Key (shows as *), then press Enter" -AsSecureString
    $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secureSecret)
    try {
        $secret = [Runtime.InteropServices.Marshal]::PtrToStringAuto($bstr)
    } finally {
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)
        $bstr = [IntPtr]::Zero
    }
    if ([string]::IsNullOrWhiteSpace($secret)) {
        Write-Host "That came through empty - no asterisks means the paste did not register. Try right-click to paste."
    }
}
$secret = ($secret -replace "\s", "").Trim('"').Trim("'")
while ($secret.Length -lt 40) {
    Write-Host "Secret Key received ($($secret.Length) characters) - that is too short."
    Write-Host "Alpaca secrets are 40+ characters, so the copy was truncated."
    Write-Host "Use the copy button next to the Secret Key in Alpaca, not manual selection."
    $again = Read-Host "Press Enter to paste it again, or type CONTINUE to try anyway"
    if ($again -eq "CONTINUE") { break }
    $secureSecret = Read-Host "Paste your Alpaca PAPER Secret Key (shows as *), then press Enter" -AsSecureString
    $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secureSecret)
    try {
        $secret = [Runtime.InteropServices.Marshal]::PtrToStringAuto($bstr)
    } finally {
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)
        $bstr = [IntPtr]::Zero
    }
    $secret = ($secret -replace "\s", "").Trim('"').Trim("'")
}
Write-Host "Secret Key received ($($secret.Length) characters)."

try {
    $env:ALPACA_API_KEY = $keyId
    $env:ALPACA_SECRET_KEY = $secret

    Write-Host ""
    Write-Host "Diagnostics: Key ID $($keyId.Substring(0,2))... ($($keyId.Length) chars), Secret ($($secret.Length) chars)"
    Write-Host "=== Connection check (no orders) ==="
    & py runner.py --check
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

    if ($ExecutePaper) {
        Write-Host ""
        $confirm = Read-Host "Type PAPER to place paper orders with the agent's rules"
        if ($confirm -ne "PAPER") {
            Write-Host "Cancelled. No orders placed."
            exit 0
        }
        $env:ALLOW_PAPER_ORDERS = "true"
        Write-Host ""
        Write-Host "=== Executing paper run ==="
        & py runner.py --execute-paper
    } else {
        Write-Host ""
        Write-Host "=== Dry run (no orders) ==="
        & py runner.py
        Write-Host ""
        Write-Host "Dry run complete. To place PAPER orders later, run:"
        Write-Host "  .\START_HERE_WINDOWS.ps1 -ExecutePaper"
    }
}
finally {
    Remove-Item Env:ALPACA_API_KEY -ErrorAction SilentlyContinue
    Remove-Item Env:ALPACA_SECRET_KEY -ErrorAction SilentlyContinue
    Remove-Item Env:ALLOW_PAPER_ORDERS -ErrorAction SilentlyContinue
    if ($bstr -ne [IntPtr]::Zero) {
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)
    }
    $secret = $null
    $keyId = $null
}
