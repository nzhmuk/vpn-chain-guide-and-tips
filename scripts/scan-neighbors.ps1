# scan-neighbors.ps1 - finds camouflage sites (SNI) hosted next to a server. Windows version.
#
# Run on YOUR OWN computer, NOT on the servers: scanning from a VPS can get it flagged.
# Use your home network, not an office network.
#
# Usage (PowerShell):
#   powershell -ExecutionPolicy Bypass -File scripts\scan-neighbors.ps1 203.0.113.10 ru
#   powershell -ExecutionPolicy Bypass -File scripts\scan-neighbors.ps1 198.51.100.20 exit
#
# Scans the 256 addresses around the server (takes a few minutes), saves all results
# to scan-NAME.csv and prints the usable candidates. Then check your favourites on the
# server with check-sni.sh.

param(
  [Parameter(Mandatory = $true)][string]$Ip,
  [string]$Name = "scan"
)
$ErrorActionPreference = "Stop"

if ($Ip -notmatch '^\d+\.\d+\.\d+\.\d+$') { Write-Host "usage: scripts\scan-neighbors.ps1 SERVER_IP NAME"; exit 1 }

$scanner = Join-Path $env:USERPROFILE "go\bin\RealiTLScanner.exe"
if (-not (Test-Path $scanner)) {
  if (-not (Get-Command go -ErrorAction SilentlyContinue)) {
    Write-Host "Go is not installed. Run:  winget install GoLang.Go"
    Write-Host "Then close PowerShell, open a new window and run this script again."
    exit 1
  }
  Write-Host "Installing RealiTLScanner..."
  go install github.com/xtls/RealiTLScanner@latest
}

$out = "scan-$Name.csv"
$net = ($Ip -replace '\.\d+$', '.0')
Write-Host "Scanning $net/24 - this takes a few minutes..."
& $scanner -addr "$Ip/24" -thread 20 -timeout 5 -out $out *> $null
if (-not (Test-Path $out) -or (Get-Item $out).Length -eq 0) {
  Write-Host "No results - check your internet connection and try again."; exit 1
}

# Skip: wildcards, bare IPs, hosting panels/defaults, internal tools, big brands
$skip = '^\*|^[0-9.]+$|fvds|firstvds|vultr|bitrix|parking|_default|default|kubernetes|openlitespeed|litespeed|sslip\.io|nip\.io|localhost|cloudwaysapps|wpmudev|gridpane|hestia|fastpanel|plesk|cpanel|^admin|admin\.|^gitlab|^mx\.|^mail\.|^dev-|^dev\.|^test|^api\.|\.3cx\.|yandex|vk\.com|google|yahoo|microsoft|apple|amazon|cloudflare'

$rows = Import-Csv $out | Where-Object {
  $_.IP -ne $Ip -and $_.TLS -eq 'TLS 1.3' -and $_.ALPN -eq 'h2' -and $_.CERT_DOMAIN -notmatch $skip
} | Sort-Object @{Expression = { $_.CURVE }; Descending = $true }, CERT_DOMAIN

# keep the first row per site
$seen = @{}
$list = foreach ($r in $rows) {
  if (-not $seen.ContainsKey($r.CERT_DOMAIN)) { $seen[$r.CERT_DOMAIN] = $true; $r }
}

Write-Host ""
Write-Host "Candidates (best first: X25519MLKEM768 = matches modern Chrome a bit better):"
Write-Host ("{0,-16} {1,-34} {2}" -f "IP", "SITE", "CURVE")
foreach ($r in $list) { Write-Host ("{0,-16} {1,-34} {2}" -f $r.IP, $r.CERT_DOMAIN, $r.CURVE) }
Write-Host ""
Write-Host "All results: $out"
Write-Host "Next: on the server, run   bash check-sni.sh SITE1 SITE2 ...   with 3-4 sites from this list."
