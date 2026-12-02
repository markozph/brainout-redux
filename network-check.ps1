# BrainOut Redux — markozph. Read-only diagnostics; writes only its JSON report.
$ErrorActionPreference = 'Stop'
$report = [ordered]@{
    build = '20261202-network-check-2'
    collected_utc = [DateTime]::UtcNow.ToString('o')
    administrator = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
    changes_made = $false
    errors = @()
}
if (-not $report.administrator) {
    Write-Host 'Administrator access is required. Run START-NETWORK-CHECK.bat and accept the Windows prompt.'
    exit 1
}
function Read-Section($Name, [scriptblock]$Read) {
    try { $report[$Name] = @(& $Read) }
    catch { $report.errors += [ordered]@{ section = $Name; message = $_.Exception.Message } }
}
Write-Host 'BRAINOUT REDUX - NETWORK CHECK'
Write-Host 'Only reads settings. Does not change firewall, VPN or network configuration.'
Read-Section 'adapters' {
    Get-NetAdapter | Select-Object Name, InterfaceDescription, Status, ifIndex
}
Read-Section 'connected_ipv4_interfaces' {
    Get-NetIPInterface -AddressFamily IPv4 | Where-Object ConnectionState -eq 'Connected' |
        Select-Object InterfaceAlias, InterfaceIndex, InterfaceMetric, AutomaticMetric, Dhcp
}
Read-Section 'network_profiles' {
    Get-NetConnectionProfile | ForEach-Object {
        [ordered]@{ interface = $_.InterfaceAlias; category = $_.NetworkCategory.ToString(); ipv4 = $_.IPv4Connectivity.ToString() }
    }
}
Read-Section 'default_routes' {
    Get-NetRoute -AddressFamily IPv4 | Where-Object {
        $_.DestinationPrefix -in @('0.0.0.0/0','0.0.0.0/1','128.0.0.0/1')
    } | Select-Object DestinationPrefix, InterfaceAlias, InterfaceIndex, RouteMetric
}
Read-Section 'firewall_profiles' {
    Get-NetFirewallProfile -PolicyStore ActiveStore | ForEach-Object {
        [ordered]@{
            name = $_.Name; enabled = $_.Enabled.ToString()
            inbound = $_.DefaultInboundAction.ToString(); outbound = $_.DefaultOutboundAction.ToString()
            allow_inbound_rules = $_.AllowInboundRules.ToString()
            allow_local_rules = $_.AllowLocalFirewallRules.ToString()
        }
    }
}
Read-Section 'python_and_probe_rules' {
    $filters = Get-NetFirewallApplicationFilter -PolicyStore ActiveStore |
        Where-Object { $_.Program -match '(?i)(brainout|python[^\\]*\.exe$|SotaVPN\.exe$)' }
    foreach ($filter in $filters) {
        foreach ($rule in @(Get-NetFirewallRule -AssociatedNetFirewallApplicationFilter $filter)) {
            $ports = @(Get-NetFirewallPortFilter -AssociatedNetFirewallRule $rule)
            [ordered]@{
                program_file = [IO.Path]::GetFileName($filter.Program)
                matches_probe_folder = [bool]($filter.Program -match '(?i)BrainOut-Direct-Test')
                enabled = $rule.Enabled.ToString(); direction = $rule.Direction.ToString()
                action = $rule.Action.ToString(); profile = $rule.Profile.ToString()
                protocols = @($ports | ForEach-Object { $_.Protocol.ToString() })
                local_ports = @($ports | ForEach-Object { $_.LocalPort -join ',' })
            }
        }
    }
}
# Return success/failure and elapsed time only, never URL query strings, tokens or IPs.
Read-Section 'signaling_https' {
    $watch = [Diagnostics.Stopwatch]::StartNew()
    try {
        $health = Invoke-RestMethod -Uri 'https://brainout-redux-signaling.semensehov20624.workers.dev/health' -TimeoutSec 20 -Headers @{ 'User-Agent' = 'BrainOut-Redux-Network-Check/1' }
        [ordered]@{ reachable = $true; ready = $health.ready; relay = $health.relay; elapsed_ms = $watch.ElapsedMilliseconds }
    } catch { [ordered]@{ reachable = $false; elapsed_ms = $watch.ElapsedMilliseconds; error_type = $_.Exception.GetType().Name } }
}
Read-Section 'stun_dns' {
    $records = @(Resolve-DnsName 'stun.cloudflare.com' -Type A -DnsOnly)
    [ordered]@{ ipv4_records = @($records | Where-Object Type -eq 'A').Count }
}
# Do not include host name, account name, full paths, interface addresses, SDP or VPN config.
$output = Join-Path $PSScriptRoot ('network-report-' + [DateTime]::Now.ToString('yyyyMMdd-HHmmss') + '.json')
$report | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath $output -Encoding UTF8
Write-Host ''
if (-not $report.administrator) {
    Write-Host 'Not running as Administrator. Firewall rules may be missing.'
    Write-Host 'Right-click START-NETWORK-CHECK.bat and choose Run as administrator.'
}
Write-Host 'Saved report:' $output
Write-Host 'Send this JSON report. Do not send your VPN configuration or passwords.'
