# Add a temporary 192.168.7.2/24 alias so this laptop can reach OW1's
# factory/current LAN at 192.168.7.1 without disturbing the lab addresses.
$ErrorActionPreference = "Stop"
$alias = "以太网"
if (-not (Get-NetIPAddress -InterfaceAlias $alias -IPAddress "192.168.7.2" -ErrorAction SilentlyContinue)) {
    New-NetIPAddress -InterfaceAlias $alias -IPAddress "192.168.7.2" -PrefixLength 24 | Out-Null
}
Get-NetIPAddress -InterfaceAlias $alias -AddressFamily IPv4 |
    Select-Object InterfaceAlias, IPAddress, PrefixLength |
    Format-Table -AutoSize
