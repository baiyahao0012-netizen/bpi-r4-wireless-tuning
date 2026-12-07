# Fix the Realtek PCIe GbE link being stuck at 100 Mbps.
#
# The BPI-R4 lan1 advertises 10/100/1000, but this Realtek NIC was advertising
# only 10/100. The Realtek "Gigabit Lite" option (registry value 1 = enabled)
# is known to break 1000BASE-T autonegotiation and cap the link at 100 Mbps.
#
# Run in an elevated PowerShell:
#   powershell -ExecutionPolicy Bypass -File .\fleet\fix_realtek_1g.ps1
#   powershell -ExecutionPolicy Bypass -File .\fleet\fix_realtek_1g.ps1 -Force1G
#
# -Force1G additionally sets Speed & Duplex = 1.0 Gbps Full. Use it only if
# disabling Gigabit Lite alone does not renegotiate to 1 Gbps.

[CmdletBinding()]
param(
    [string]$InterfaceAlias = "",
    [switch]$Force1G
)

$ErrorActionPreference = "Stop"

function Assert-Admin {
    $id = [Security.Principal.WindowsIdentity]::GetCurrent()
    $p = New-Object Security.Principal.WindowsPrincipal($id)
    if (-not $p.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        throw "Run this script in an elevated PowerShell (Run as Administrator)."
    }
}

function Resolve-EthernetAdapter {
    param([string]$Alias)
    if ($Alias) { return Get-NetAdapter -Name $Alias -ErrorAction Stop }
    $candidates = Get-NetAdapter |
        Where-Object {
            $_.Status -ne "Disabled" -and
            ($_.InterfaceDescription -match "Realtek PCIe GbE|Realtek Gaming|Intel\(R\) Ethernet|I225|I226" -or
             $_.Name -match "以太网|Ethernet")
        } |
        Sort-Object { if ($_.InterfaceDescription -match "Realtek PCIe GbE") { 0 } else { 1 } }
    if (-not $candidates) { throw "No wired Ethernet adapter found." }
    return $candidates | Select-Object -First 1
}

Assert-Admin
$ad = Resolve-EthernetAdapter -Alias $InterfaceAlias
Write-Host "Adapter : $($ad.Name)"
Write-Host "Desc    : $($ad.InterfaceDescription)"
Write-Host "Link    : $($ad.LinkSpeed) / $($ad.FullDuplex)"

$g = Get-NetAdapterAdvancedProperty -Name $ad.Name -RegistryKeyword "GigaLite" -ErrorAction SilentlyContinue
if ($g) {
    Write-Host "GigaLite current: registry=$($g.RegistryValue) display=$($g.DisplayValue)"
    if ("$($g.RegistryValue)" -ne "0") {
        Write-Host "Disabling Gigabit Lite ..."
        Set-NetAdapterAdvancedProperty -Name $ad.Name -RegistryKeyword "GigaLite" -RegistryValue 0 -NoRestart
    }
} else {
    Write-Host "No GigaLite setting on this driver."
}

# Also make sure the driver is not in a forced 100M mode.
$sd = Get-NetAdapterAdvancedProperty -Name $ad.Name -RegistryKeyword "*SpeedDuplex" -ErrorAction SilentlyContinue
if ($sd) {
    Write-Host "SpeedDuplex current: registry=$($sd.RegistryValue) display=$($sd.DisplayValue)"
    if ($Force1G) {
        Write-Host "Forcing 1.0 Gbps Full Duplex ..."
        Set-NetAdapterAdvancedProperty -Name $ad.Name -RegistryKeyword "*SpeedDuplex" -RegistryValue 6 -NoRestart
    } elseif ("$($sd.RegistryValue)" -ne "0") {
        Write-Host "Restoring SpeedDuplex to Auto Negotiation ..."
        Set-NetAdapterAdvancedProperty -Name $ad.Name -RegistryKeyword "*SpeedDuplex" -RegistryValue 0 -NoRestart
    }
}

Write-Host "Restarting adapter ..."
Restart-NetAdapter -Name $ad.Name
Start-Sleep -Seconds 8

$ad2 = Get-NetAdapter -Name $ad.Name
Write-Host ""
Write-Host "New link: $($ad2.LinkSpeed) / FullDuplex=$($ad2.FullDuplex) / $($ad2.MediaConnectionState)"
if ($ad2.LinkSpeed -eq "1 Gbps") {
    Write-Host "OK: 1 Gbps negotiated."
} else {
    Write-Host "Still not 1 Gbps. Try -Force1G, another LAN port, or a known-good cable."
}
