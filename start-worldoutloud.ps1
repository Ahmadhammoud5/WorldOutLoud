[CmdletBinding()]
param([ValidateRange(1,65535)][int]$Port = 8443, [switch]$NoBrowser, [switch]$CheckOnly,
      # Opt-in phone access on the same private Wi-Fi (see docs/PHONE_ACCESS.md). Off by default.
      [switch]$Lan, [string]$LanIp)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
if ((git branch --show-current) -notin @('integration/full-system','feature/web-responsive-ui','feature/real-device-fixes','feature/ios-privacy-voice-performance')) { throw 'Run this application on integration/full-system (or feature/web-responsive-ui, feature/real-device-fixes or feature/ios-privacy-voice-performance for testing). No branch was changed.' }
if ($Lan) {
    # Phone access needs the Private network profile and an inbound rule scoped to it (never Public).
    $WolProfiles = @(Get-NetConnectionProfile -ErrorAction SilentlyContinue | Where-Object { $_.IPv4Connectivity -ne 'Disconnected' })
    foreach ($WolProfile in $WolProfiles) {
        if ($WolProfile.NetworkCategory -ne 'Private' -and $WolProfile.NetworkCategory -ne 'DomainAuthenticated') {
            Write-Warning "Network '$($WolProfile.Name)' ($($WolProfile.InterfaceAlias)) is $($WolProfile.NetworkCategory). Only use phone access on your own trusted Wi-Fi. To mark it Private (Administrator PowerShell): Set-NetConnectionProfile -InterfaceAlias '$($WolProfile.InterfaceAlias)' -NetworkCategory Private"
        }
    }
    $WolRule = Get-NetFirewallRule -DisplayName "WorldOutLoud phone access (TCP $Port)" -ErrorAction SilentlyContinue
    if (!$WolRule -or $WolRule.Enabled -ne 'True') {
        Write-Warning "No Windows Firewall rule lets the phone reach port $Port. In an Administrator PowerShell run: powershell -ExecutionPolicy Bypass -File `"$PSScriptRoot\tools\lan-firewall.ps1`" -Port $Port"
    }
    $WolBlocks = @(Get-NetFirewallRule -Direction Inbound -Action Block -Enabled True -ErrorAction SilentlyContinue | Where-Object { $_.DisplayName -match 'python' })
    if ($WolBlocks.Count) {
        Write-Warning "Inbound 'Block' firewall rules for Python exist ($(($WolBlocks | ForEach-Object DisplayName | Select-Object -Unique) -join ', ')). Block rules override allow rules; tools\lan-firewall.ps1 -ShowBlocks lists them."
    }
}
# Free memory (2026-11-29): the 39.6 s answer of the 30-question test happened while free RAM fell below 300 MB and
# Windows swapped the backend out (docs/PERFORMANCE.md §17). Warn; never close anything automatically.
$WolFreeMb = [math]::Round((Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory / 1024)
if ($WolFreeMb -lt 4096) {
    Write-Warning "Only $WolFreeMb MB of memory is free. Answers can stall for 10-40 s when Windows starts swapping; close other large programs (browsers, Teams, games) before a demonstration."
}
$WolPython = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (!(Test-Path -LiteralPath $WolPython)) { throw 'Existing .venv Python is missing. Restore the existing environment before launching.' }
& $WolPython --version
if ($LASTEXITCODE -ne 0) { throw 'Existing Python launcher failed. Repair its installed interpreter path; do not recreate the environment over existing packages.' }
if (!(Test-Path -LiteralPath '.env')) { throw 'Private root .env is missing. Configure the existing PostgreSQL connection first.' }
foreach ($WolFile in @('data/tls/desktop-cert.pem','data/tls/desktop-key.pem')) {
    if (!(Test-Path -LiteralPath $WolFile)) { throw "Missing $WolFile. Reuse the trusted mkcert localhost certificate; do not bypass TLS." }
}
$WolSource = Get-ChildItem web/dashboard/src -File -Recurse | Sort-Object LastWriteTime -Descending | Select-Object -First 1
$WolBuilt = Get-Item web/dashboard/dist/index.html -ErrorAction SilentlyContinue
if (!$WolBuilt -or $WolSource.LastWriteTime -gt $WolBuilt.LastWriteTime -or (Get-Item web/dashboard/package-lock.json).LastWriteTime -gt $WolBuilt.LastWriteTime) {
    Push-Location web/dashboard
    try {
        & npm.cmd run build
        if ($LASTEXITCODE -ne 0) { throw 'Dashboard build failed. Check existing Node/dependencies and the TypeScript errors above.' }
    } finally { Pop-Location }
}
$env:HF_HUB_OFFLINE = '1'
$env:HF_DATASETS_OFFLINE = '1'
$env:TRANSFORMERS_OFFLINE = '1'
$env:PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK = 'True'
$env:PADDLE_PDX_ENABLE_MKLDNN_BYDEFAULT = 'False'  # Windows oneDNN+PIR fails PP-OCRv5 predict.
$env:OMP_NUM_THREADS = '1'
$env:PYTHONIOENCODING = 'utf-8'
$env:PYTHONUTF8 = '1'
$env:YOLO_CONFIG_DIR = Join-Path $PSScriptRoot 'data/runtime/ultralytics'
$env:YOLO_OFFLINE = '1'  # No Ultralytics analytics or runtime downloads.
$env:WOL_INTEGRATION_ENABLED = '1'
$env:WOL_LOCAL_ORIGIN = "https://localhost:$Port"
# Use project-local compatible inference packages when separately provisioned.
$WolRuntimePaths = @($PSScriptRoot)
if (Test-Path -LiteralPath 'data/runtime/detection') {
    $WolRuntimePaths = @((Join-Path $PSScriptRoot 'data/runtime/detection')) + $WolRuntimePaths
}
if (Test-Path -LiteralPath 'data/runtime/tts') { $WolRuntimePaths = @((Join-Path $PSScriptRoot 'data/runtime/tts')) + $WolRuntimePaths }
$env:PYTHONPATH = $WolRuntimePaths -join ';'
if ((Test-Path -LiteralPath '.venv-ocr/Scripts/python.exe') -and !$env:WOL_OCR_PYTHON) {
    $env:WOL_OCR_PYTHON = Join-Path $PSScriptRoot '.venv-ocr/Scripts/python.exe'
}
$WolLanArguments = @()
if ($Lan) { $WolLanArguments += '--lan'; if ($LanIp) { $WolLanArguments += @('--lan-ip', $LanIp) } }
if ($CheckOnly) {
    & $WolPython -m tools.local_app --check --port $Port @WolLanArguments
    if ($LASTEXITCODE -ne 0) { throw 'Local prerequisites failed. Resolve the actionable error above, then run this command again.' }
    return
}

# Versioned DPAPI CurrentUser storage, never plaintext and never printed.
Add-Type -AssemblyName System.Security
$WolPrivateDirectory = Join-Path $env:LOCALAPPDATA 'WorldOutLoud'
New-Item -ItemType Directory -Path $WolPrivateDirectory -Force | Out-Null
$WolAcl = New-Object System.Security.AccessControl.DirectorySecurity
$WolAcl.SetAccessRuleProtection($true, $false)
$WolIdentity = [System.Security.Principal.WindowsIdentity]::GetCurrent().User
$WolRule = New-Object System.Security.AccessControl.FileSystemAccessRule($WolIdentity, 'FullControl', 'ContainerInherit,ObjectInherit', 'None', 'Allow')
$WolAcl.AddAccessRule($WolRule)
& icacls.exe $WolPrivateDirectory /grant:r "*$($WolIdentity.Value):(OI)(CI)F" | Out-Null
if ($LASTEXITCODE -ne 0) {
    throw 'Could not grant access to the private key folder.'
}

& icacls.exe $WolPrivateDirectory /inheritance:r | Out-Null
if ($LASTEXITCODE -ne 0) {
    throw 'Could not restrict the private key folder.'
}
$WolKeyPath = Join-Path $WolPrivateDirectory 'operator-key.txt'
$WolOperatorKey = $null
if (Test-Path -LiteralPath $WolKeyPath) {
    try {
        $WolStored = (Get-Content -LiteralPath $WolKeyPath -Raw).Trim()
        if ($WolStored.StartsWith('{')) {
            $WolEnvelope = $WolStored | ConvertFrom-Json
            if ($WolEnvelope.version -ne 1 -or $WolEnvelope.encoding -ne 'dpapi-current-user') { throw 'Unsupported envelope' }
            $WolBytes = [System.Security.Cryptography.ProtectedData]::Unprotect([Convert]::FromBase64String($WolEnvelope.protected), $null, [System.Security.Cryptography.DataProtectionScope]::CurrentUser)
            $WolOperatorKey = [Text.Encoding]::UTF8.GetString($WolBytes)
        } else {
            $WolSecure = ConvertTo-SecureString -String $WolStored
            $WolOperatorKey = [System.Net.NetworkCredential]::new('', $WolSecure).Password
        }
        if ($WolOperatorKey.Length -lt 32 -or $WolOperatorKey.Length -gt 256 -or $WolOperatorKey -match '[\r\n]') { throw 'Invalid private key length' }
    } catch {
        # Preserve original bytes even if an earlier command produced invalid data.
        Copy-Item -LiteralPath $WolKeyPath -Destination ($WolKeyPath + '.invalid-preserved-' + [DateTime]::UtcNow.ToString('yyyyMMddHHmmssfff'))
        $WolOperatorKey = $null
        Write-Host 'The previous encrypted key was invalid; an untouched private backup was preserved.'
    }
}
if (!$WolOperatorKey) {
    $WolRandom = New-Object byte[] 32
    $WolGenerator = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try { $WolGenerator.GetBytes($WolRandom) } finally { $WolGenerator.Dispose() }
    $WolOperatorKey = [Convert]::ToBase64String($WolRandom)
    $WolProtected = [System.Security.Cryptography.ProtectedData]::Protect([Text.Encoding]::UTF8.GetBytes($WolOperatorKey), $null, [System.Security.Cryptography.DataProtectionScope]::CurrentUser)
    $WolEnvelope = @{ version=1; encoding='dpapi-current-user'; protected=[Convert]::ToBase64String($WolProtected) } | ConvertTo-Json -Compress
    [IO.File]::WriteAllText($WolKeyPath + '.new', $WolEnvelope, [Text.UTF8Encoding]::new($false))
    Move-Item -LiteralPath ($WolKeyPath + '.new') -Destination $WolKeyPath -Force
    Write-Host 'Provisioned a private Windows CurrentUser encrypted local key.'
}
$env:WOL_API_KEY = $WolOperatorKey
try {
    $WolArguments = @('-m','tools.local_app','--port',"$Port")
    if ($NoBrowser) { $WolArguments += '--no-browser' }
    $WolArguments += $WolLanArguments
    & $WolPython @WolArguments
    if ($LASTEXITCODE -ne 0) { throw 'WorldOutLoud did not start. See the diagnostic above.' }
} finally {
    Remove-Item Env:\WOL_API_KEY -ErrorAction SilentlyContinue
    $WolOperatorKey = $null; $WolBytes = $null; $WolSecure = $null
}
