# Set the laptop Ethernet port for the RTC-over-MAC testbed.
#
#   Lab       : 192.168.240.10/24 only (normal experiment)
#   Provision : 192.168.1.2/24 only (fresh OpenWrt at 192.168.1.1)
#   Both      : 192.168.240.10/24 + 192.168.1.2/24 (recommended: provision and
#               experiment without replugging / changing IP)
#   Dhcp      : restore DHCP and remove the static lab addresses
#
# No default gateway is set, so Internet keeps using Wi-Fi.
# Run in an elevated PowerShell.

[CmdletBinding()]
param(
    [string]$InterfaceAlias = "",
    [ValidateSet("Lab", "Provision", "Both", "Dhcp")]
    [string]$Mode = "Both",
    [switch]$DisableIPv6,
    [switch]$EnableIPv6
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
    if ($Alias) {
        $ad = Get-NetAdapter -Name $Alias -ErrorAction Stop
        return $ad
    }
    $candidates = Get-NetAdapter |
        Where-Object {
            $_.Status -ne "Disabled" -and
            ($_.InterfaceDescription -match "Realtek PCIe GbE|Intel\(R\) Ethernet|I225|I226|USB.*Ethernet|ASIX|RTL815" -or
             $_.Name -match "以太网|Ethernet")
        } |
        Sort-Object { if ($_.InterfaceDescription -match "Realtek PCIe GbE") { 0 } else { 1 } }
    if (-not $candidates) {
        throw "No wired Ethernet adapter found. Pass -InterfaceAlias explicitly (Get-NetAdapter)."
    }
    return $candidates | Select-Object -First 1
}

function Remove-IPv4Addresses {
    param([string]$Alias)
    Get-NetIPAddress -InterfaceAlias $Alias -AddressFamily IPv4 -ErrorAction SilentlyContinue |
        Where-Object { $_.IPAddress -ne "127.0.0.1" } |
        ForEach-Object {
            Remove-NetIPAddress -InterfaceAlias $Alias -IPAddress $_.IPAddress -PrefixLength $_.PrefixLength -Confirm:$false -ErrorAction SilentlyContinue
        }
}

Assert-Admin

$ad = Resolve-EthernetAdapter -Alias $InterfaceAlias
$InterfaceAlias = $ad.Name
Write-Host "Adapter : $($ad.Name)"
Write-Host "Desc    : $($ad.InterfaceDescription)"
Write-Host "MAC     : $($ad.MacAddress)"
Write-Host "Mode    : $Mode"

if ($Mode -eq "Dhcp") {
    Set-NetIPInterface -InterfaceAlias $InterfaceAlias -AddressFamily IPv4 -Dhcp Enabled -ErrorAction SilentlyContinue
    Remove-IPv4Addresses -Alias $InterfaceAlias
    Set-DnsClientServerAddress -InterfaceAlias $InterfaceAlias -ResetServerAddresses -ErrorAction SilentlyContinue
    Enable-NetAdapterBinding -Name $InterfaceAlias -ComponentID ms_tcpip6 -ErrorAction SilentlyContinue
    Set-NetIPInterface -InterfaceAlias $InterfaceAlias -AddressFamily IPv4 -InterfaceMetric 50 -ErrorAction SilentlyContinue
    Write-Host "Restored DHCP. Reconnect the cable / renew if needed."
} else {
    Set-NetIPInterface -InterfaceAlias $InterfaceAlias -AddressFamily IPv4 -Dhcp Disabled -ErrorAction SilentlyContinue
    Remove-IPv4Addresses -Alias $InterfaceAlias
    Set-DnsClientServerAddress -InterfaceAlias $InterfaceAlias -ResetServerAddresses -ErrorAction SilentlyContinue

    if ($Mode -eq "Lab" -or $Mode -eq "Both") {
        New-NetIPAddress -InterfaceAlias $InterfaceAlias -IPAddress "192.168.240.10" -PrefixLength 24 -Type Unicast | Out-Null
    }
    if ($Mode -eq "Provision" -or $Mode -eq "Both") {
        New-NetIPAddress -InterfaceAlias $InterfaceAlias -IPAddress "192.168.1.2" -PrefixLength 24 -Type Unicast | Out-Null
    }

    # Prefer the lab link for 192.168.x destinations; no default gateway is set.
    Set-NetIPInterface -InterfaceAlias $InterfaceAlias -AddressFamily IPv4 -InterfaceMetric 10 -ErrorAction SilentlyContinue

    if ($DisableIPv6) {
        Disable-NetAdapterBinding -Name $InterfaceAlias -ComponentID ms_tcpip6 -ErrorAction SilentlyContinue
        Write-Host "IPv6 disabled on this adapter."
    }
    if ($EnableIPv6) {
        Enable-NetAdapterBinding -Name $InterfaceAlias -ComponentID ms_tcpip6 -ErrorAction SilentlyContinue
        Write-Host "IPv6 enabled on this adapter."
    }
}

# Mark the lab network as Private when Windows can identify it (best effort).
try {
    Get-NetConnectionProfile -InterfaceAlias $InterfaceAlias -ErrorAction Stop |
        Set-NetConnectionProfile -NetworkCategory Private -ErrorAction SilentlyContinue
} catch { }

Write-Host ""
Write-Host "Current IPv4 addresses:"
Get-NetIPAddress -InterfaceAlias $InterfaceAlias -AddressFamily IPv4 -ErrorAction SilentlyContinue |
    Select-Object InterfaceAlias, IPAddress, PrefixLength, PrefixOrigin |
    Format-Table -AutoSize

Write-Host "Current IPv4 routes (default route should stay on Wi-Fi):"
Get-NetRoute -InterfaceAlias $InterfaceAlias -AddressFamily IPv4 -ErrorAction SilentlyContinue |
    Select-Object DestinationPrefix, NextHop, RouteMetric |
    Format-Table -AutoSize
