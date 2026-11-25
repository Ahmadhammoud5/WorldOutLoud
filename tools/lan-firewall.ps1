<#
.SYNOPSIS
  Lets a phone on your own Wi-Fi reach WorldOutLoud's phone-access port (start-worldoutloud.ps1 -Lan).

.DESCRIPTION
  Creates ONE inbound Windows Firewall rule: TCP <Port>, Private network profile only, remote
  addresses limited to the local subnet. Public and Domain networks stay closed. Run it from an
  Administrator PowerShell. -Remove deletes the rule again; -ShowBlocks lists inbound Block rules
  for Python (created when a Windows firewall prompt was dismissed), which override allow rules.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\tools\lan-firewall.ps1            # add (port 8443)
  powershell -ExecutionPolicy Bypass -File .\tools\lan-firewall.ps1 -Remove    # remove
#>
[CmdletBinding()]
param([ValidateRange(1,65535)][int]$Port = 8443, [switch]$Remove, [switch]$ShowBlocks)
$ErrorActionPreference = 'Stop'
$Name = "WorldOutLoud phone access (TCP $Port)"

if ($ShowBlocks) {
    Get-NetFirewallRule -Direction Inbound -Action Block -Enabled True | Where-Object { $_.DisplayName -match 'python' } |
        Select-Object DisplayName, Profile, Enabled | Format-Table -AutoSize
    Write-Host 'To remove one (Administrator): Remove-NetFirewallRule -DisplayName "<name above>"  (only if you recognise it).'
    return
}
$Admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (!$Admin) { throw 'Run this script from an Administrator PowerShell (right-click PowerShell > Run as administrator).' }

if ($Remove) {
    Get-NetFirewallRule -DisplayName $Name -ErrorAction SilentlyContinue | Remove-NetFirewallRule
    Write-Host "Removed '$Name' (if it existed)."
    return
}
Get-NetFirewallRule -DisplayName $Name -ErrorAction SilentlyContinue | Remove-NetFirewallRule
New-NetFirewallRule -DisplayName $Name -Description 'WorldOutLoud LAN phone access. Private profile, local subnet only. Remove with tools\lan-firewall.ps1 -Remove.' `
    -Direction Inbound -Action Allow -Protocol TCP -LocalPort $Port -Profile Private -RemoteAddress LocalSubnet | Out-Null
Write-Host "Added '$Name': TCP $Port, Private networks, local subnet only."
$Public = @(Get-NetConnectionProfile | Where-Object { $_.NetworkCategory -eq 'Public' })
foreach ($NetProfile in $Public) {
    Write-Warning "'$($NetProfile.Name)' is a Public network, so this rule does not apply there. If it is your own Wi-Fi: Set-NetConnectionProfile -InterfaceAlias '$($NetProfile.InterfaceAlias)' -NetworkCategory Private"
}
