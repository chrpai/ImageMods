<#
  Reads the Ultimate Net driver's state from a running Image BBS through the
  C64 Ultimate's REST API and prints it decoded. Read-only; the BBS keeps running.

  .\Get-UltimateNetState.ps1 -C64 192.168.1.64
  .\Get-UltimateNetState.ps1 -C64 192.168.1.64 -Password secret
  .\Get-UltimateNetState.ps1 -C64 192.168.1.64 -Watch     # every 2 s, Ctrl+C to stop

  Variable layout matches ml.rs232.net 0.3 and later.
#>
param(
    [Parameter(Mandatory)] [string] $C64,
    [string] $Password,
    [switch] $Watch
)

$ErrorActionPreference = 'Stop'

function Read-Mem([string] $Address, [int] $Length) {
    $headers = @{}
    if ($Password) { $headers['X-Password'] = $Password }
    $uri = "http://$C64/v1/machine:readmem?address=$Address&length=$Length"
    $tmp = [System.IO.Path]::GetTempFileName()
    try {
        Invoke-WebRequest -Uri $uri -Headers $headers -OutFile $tmp -UseBasicParsing | Out-Null
        return [System.IO.File]::ReadAllBytes($tmp)
    } finally { Remove-Item $tmp -ErrorAction SilentlyContinue }
}

function Hex([byte[]] $b) { ($b | ForEach-Object { '{0:X2}' -f $_ }) -join ' ' }
function Chars([byte[]] $b) { -join ($b | ForEach-Object { if ($_ -ge 32 -and $_ -lt 127) { [char]$_ } else { '.' } }) }

function Show-State {
    $cfg  = Read-Mem '0812' 36
    $vars = Read-Mem '1764' 22
    $car  = (Read-Mem 'D009' 1)[0]
    $dev  = Read-Mem '0099' 2                  # KERNAL: current input, output device

    $id = Chars $cfg[0..1]
    $port = $cfg[2] + 256 * $cfg[3]
    $req = $cfg[4]
    $hostBytes = $cfg[5..35]
    $end = [Array]::IndexOf($hostBytes, [byte]0)
    if ($end -lt 0) { $end = $hostBytes.Length }
    $hostName = if ($end -gt 0) { Chars $hostBytes[0..($end - 1)] } else { '' }

    $states = @('no relay address', 'waiting to dial the relay', 'dialing the relay', 'connected to the relay')
    $state = $vars[0]
    $stateText = if ($state -lt $states.Count) { $states[$state] } else { 'unknown' }
    $pend = @{ 0 = 'none'; 1 = 'READ'; 2 = 'OPEN' }[[int]$vars[1]]

    Write-Host ("{0:HH:mm:ss}  driver {1}" -f (Get-Date), $(if ($id -eq 'UN') { 'Ultimate Net' } else { "not loaded (found '$id')" }))
    Write-Host ("  relay       {0}:{1}   reconnect requested: {2}" -f $hostName, $port, $(if ($req) { 'yes' } else { 'no' }))
    Write-Host ("  state       {0} ({1})   socket {2}   command running: {3}" -f $state, $stateText, $vars[5], $pend)
    Write-Host ("  carrier     {0}" -f $(if ($car -band 0x10) { 'yes ($10)' } else { 'no ($00)' }))
    Write-Host ("  KERNAL      input device {0}   output device {1}   (4 and up: a disk channel; the driver's NMI waits)" -f $dev[0], $dev[1])
    Write-Host ("  NMI         {0}   in NMI: {1}" -f $(if ($vars[2] -band 0x80) { 'OFF (driver disabled by Image)' } else { 'allowed' }), $vars[4])
    Write-Host ("  DTR drop    {0} pending   tx queued: {1}   retry in: {2} ticks" -f $vars[3], $vars[12], $vars[6])
    Write-Host ("  last status '{0}'   last BAD status '{1}'   bad so far: {2}   in a row: {3}" -f (Chars $vars[16..17]), (Chars $vars[18..19]), $vars[20], $vars[21])
    Write-Host ("  raw vars    {0}" -f (Hex $vars))
    Write-Host ''
}

do {
    Show-State
    if ($Watch) { Start-Sleep -Seconds 2 }
} while ($Watch)
