param(
    [Parameter(Mandatory)] [ValidateSet('Run','Send','Receive')] [string] $Action,
    [string] $RemoteCommand,
    [string] $RemoteFile,
    [string] $LocalFile,
    [string] $Port = 'COM3',
    [int] $TimeoutSeconds = 1200,
    [switch] $PassThru
)

$ErrorActionPreference = 'Stop'
$tag = 'ASR_' + [guid]::NewGuid().ToString('N').Substring(0,12)
$serial = [System.IO.Ports.SerialPort]::new($Port,115200,'None',8,'One')
$serial.NewLine = "`n"
$serial.ReadTimeout = 1000
$serial.WriteTimeout = 15000
$deadline = [DateTime]::UtcNow.AddSeconds($TimeoutSeconds)

function Read-Until([string] $Prefix, [Collections.Generic.List[string]] $OutputLines = $null) {
    while ([DateTime]::UtcNow -lt $deadline) {
        try { $line = $serial.ReadLine().TrimEnd("`r") }
        catch [System.TimeoutException] { continue }
        if ($line.StartsWith($Prefix, [StringComparison]::Ordinal)) { return $line }
        if ($null -ne $OutputLines) {
            Write-Host $line
            if ($line.Trim()) {
                if (!$PassThru) { $OutputLines.Clear() }
                $OutputLines.Add($line)
            }
        }
    }
    throw "Board serial timed out while waiting for $Prefix"
}

function Invoke-Board([string] $Line) {
    $wire = 'printf ''\n{0}_BEGIN\n''; ( {1} ); printf ''\n{0}_END %s\n'' "$?"' -f $tag,$Line
    $serial.Write("$wire`r")
    $null = Read-Until "${tag}_BEGIN"
    $outputLines = [Collections.Generic.List[string]]::new()
    $end = Read-Until "${tag}_END " $outputLines
    $status = [int]($end.Split(' ')[1])
    if ($status -ne 0) {
        $detail = $outputLines | Select-Object -Last 1
        if ($detail) { throw "Board command exited ${status}: $detail" }
        throw "Board command exited $status"
    }
    if ($PassThru) { $outputLines.ToArray() }
}

function Confirm-Shell {
    $serial.Write("`r")
    $text = [System.Text.StringBuilder]::new()
    for ($attempt = 0; $attempt -lt 20; $attempt++) {
        Start-Sleep -Milliseconds 100
        $null = $text.Append($serial.ReadExisting())
        if ($text.ToString() -match '[#$]\s*$') { return }
    }
    throw "Board console must be at an authenticated shell prompt. Output: $text"
}

if ($Action -eq 'Run') {
    if (!$RemoteCommand) { throw '-RemoteCommand is required for Run' }
} else {
    if (!$LocalFile -or $RemoteFile -notmatch '^/tmp/[A-Za-z0-9_/.-]+$' -or ($RemoteFile.Split('/') -contains '..')) {
        throw 'Send/Receive requires a local file and a simple absolute board path under /tmp.'
    }
}

try {
    $serial.Open()
    Confirm-Shell
    switch ($Action) {
        'Run' { Invoke-Board $RemoteCommand }
        'Send' {
            $payload = [IO.File]::ReadAllBytes((Resolve-Path -LiteralPath $LocalFile).Path)
            if (!$payload.Length) { throw 'Cannot send an empty file' }
            $expected = (Get-FileHash -LiteralPath $LocalFile -Algorithm SHA256).Hash.ToLowerInvariant()
            $line = 'test ! -e {0} && ( saved=$(stty -g) || exit; trap ''stty "$saved"'' EXIT; stty raw -echo min 0 time 100 || exit; printf ''{1}_READY\n''; dd bs=1 count={2} of={0} 2>/dev/null || exit; stty "$saved"; printf ''{1}_DONE ''; sha256sum {0} )' -f $RemoteFile,$tag,$payload.Length
            $serial.Write("$line`r")
            $null = Read-Until "${tag}_READY"
            for ($offset=0; $offset -lt $payload.Length; $offset += 8192) {
                if ([DateTime]::UtcNow -gt $deadline) { throw 'Board send timed out' }
                $serial.Write($payload,$offset,[Math]::Min(8192,$payload.Length-$offset))
                if ($offset -gt 0 -and $offset % 1048576 -eq 0) {
                    Write-Host "Sent $offset/$($payload.Length) bytes"
                }
            }
            $digest = Read-Until "${tag}_DONE "
            if (!$digest.StartsWith("${tag}_DONE $expected  ",[StringComparison]::Ordinal)) {
                throw "Board upload SHA-256 mismatch: $digest"
            }
            Write-Output "Verified upload: $expected  $RemoteFile"
        }
        'Receive' {
            if (Test-Path -LiteralPath $LocalFile) { throw "Output exists: $LocalFile" }
            $line = '( size=$(wc -c < {0}) || exit; set -- $(sha256sum {0}); hash="$1"; saved=$(stty -g) || exit; trap ''stty "$saved"'' EXIT; stty raw -echo || exit; printf ''{1}_READY %s %s\n'' "$size" "$hash"; cat {0} )' -f $RemoteFile,$tag
            $serial.Write("$line`r")
            $header = Read-Until "${tag}_READY "
            if ($header -notmatch '^[A-Z0-9a-z_]+_READY\s+(\d+)\s+([0-9a-f]{64})$') { throw "Invalid board response: $header" }
            $remaining = [long]$Matches[1]
            $expected = $Matches[2]
            $buffer = [byte[]]::new(8192)
            $output = [IO.File]::Open($LocalFile,[IO.FileMode]::CreateNew)
            try {
                while ($remaining -gt 0) {
                    if ([DateTime]::UtcNow -gt $deadline) { throw 'Board receive timed out' }
                    try { $count = $serial.Read($buffer,0,[int][Math]::Min($buffer.Length,$remaining)) }
                    catch [System.TimeoutException] { continue }
                    $output.Write($buffer,0,$count)
                    $remaining -= $count
                }
            } finally { $output.Dispose() }
            if ((Get-FileHash -LiteralPath $LocalFile -Algorithm SHA256).Hash -ne $expected) {
                throw "Board download SHA-256 mismatch: $LocalFile"
            }
            Write-Output "Verified download: $expected  $LocalFile"
        }
    }
} finally { $serial.Dispose() }
