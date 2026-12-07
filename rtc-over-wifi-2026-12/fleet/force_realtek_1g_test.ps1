# One-shot test: force the Realtek PCIe GbE NIC to 1.0 Gbps Full Duplex.
# If the cable/port can carry 1000BASE-T, the link comes up at 1 Gbps.
# If it stays 100M or goes down, the cable/connector/port is the limit (or the
# driver ignores the forced setting). The script restores Auto Negotiation if
# 1 Gbps cannot be established, so the link remains usable.

[CmdletBinding()]
param([string]$InterfaceAlias = "")

$ErrorActionPreference = "Stop"
$logPath = "C:\Users\15732\AppData\Local\Temp\opencode\realtek_1g_test.log"
try { Start-Transcript -Path $logPath -Force | Out-Null } catch { }

function Assert-Admin {
    $id = [Security.Principal.WindowsIdentity]::GetCurrent()
    $p = New-Object Security.Principal.WindowsPrincipal($id)
    if (-not $p.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        throw "Run in an elevated PowerShell."
    }
}

function Resolve-EthernetAdapter {
    param([string]$Alias)
    if ($Alias) { return Get-NetAdapter -Name $Alias -ErrorAction Stop }
    $c = Get-NetAdapter | Where-Object {
        $_.Status -ne "Disabled" -and
        ($_.InterfaceDescription -match "Realtek PCIe GbE|Realtek Gaming|Intel\(R\) Ethernet|I225|I226" -or
         $_.Name -match "以太网|Ethernet")
    } | Sort-Object { if ($_.InterfaceDescription -match "Realtek PCIe GbE") { 0 } else { 1 } }
    if (-not $c) { throw "No wired Ethernet adapter found." }
    return $c | Select-Object -First 1
}

Assert-Admin
$ad = Resolve-EthernetAdapter -Alias $InterfaceAlias
Write-Host "Adapter: $($ad.Name) / $($ad.InterfaceDescription)"
Write-Host "Before : $($ad.LinkSpeed) / $($ad.FullDuplex)"

$g = Get-NetAdapterAdvancedProperty -Name $ad.Name -RegistryKeyword "GigaLite" -ErrorAction SilentlyContinue
if ($g) {
    Write-Host "GigaLite: registry=$($g.RegistryValue) display=$($g.DisplayValue)"
    if ("$($g.RegistryValue)" -ne "0") {
        Set-NetAdapterAdvancedProperty -Name $ad.Name -RegistryKeyword "GigaLite" -RegistryValue 0 -NoRestart
        Write-Host "GigaLite disabled."
    }
}

Write-Host "Forcing SpeedDuplex = 1.0 Gbps Full ..."
Set-NetAdapterAdvancedProperty -Name $ad.Name -RegistryKeyword "*SpeedDuplex" -RegistryValue 6 -NoRestart
Restart-NetAdapter -Name $ad.Name
Start-Sleep -Seconds 10

$ad2 = Get-NetAdapter -Name $ad.Name
Write-Host "After 1G: $($ad2.Status) / $($ad2.LinkSpeed) / $($ad2.FullDuplex)"

if ($ad2.Status -eq "Up" -and $ad2.LinkSpeed -eq "1 Gbps") {
    Write-Host "RESULT: 1 Gbps works. The cable and port can carry 1000BASE-T."
    Write-Host "Restoring Auto Negotiation (GigaLite is already off) ..."
    Set-NetAdapterAdvancedProperty -Name $ad.Name -RegistryKeyword "*SpeedDuplex" -RegistryValue 0 -NoRestart
    Restart-NetAdapter -Name $ad.Name
    Start-Sleep -Seconds 8
    $ad3 = Get-NetAdapter -Name $ad.Name
    Write-Host "After Auto: $($ad3.Status) / $($ad3.LinkSpeed)"
} else {
    Write-Host "RESULT: 1 Gbps did not come up. Restoring Auto Negotiation ..."
    Set-NetAdapterAdvancedProperty -Name $ad.Name -RegistryKeyword "*SpeedDuplex" -RegistryValue 0 -NoRestart
    Restart-NetAdapter -Name $ad.Name
    Start-Sleep -Seconds 8
    $ad3 = Get-NetAdapter -Name $ad.Name
    Write-Host "After Auto: $($ad3.Status) / $($ad3.LinkSpeed)"
    Write-Host "Next: try another LAN port (lan2/lan3) and a known-good cable."
}
try { Stop-Transcript | Out-Null } catch { }
