[CmdletBinding()]
param(
    [Parameter(Mandatory)]
    [ValidateSet('Open', 'Prepare', 'Start', 'Restore', 'Status', 'Bootstrap')]
    [string] $Action,

    [ValidatePattern('^COM[1-9][0-9]*$')]
    [string] $AppPort = 'COM3',

    [ValidatePattern('^COM[1-9][0-9]*$')]
    [string] $MaintenancePort = 'COM4',
    [int] $TimeoutSeconds = 120,
    [switch] $HostTxStopped,
    [switch] $OpenAfterStart,
    [switch] $ColdStart
)

$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..\..')).Path
$boardUart = Join-Path $repo 'scripts\benchmark\p1_004_board_uart.ps1'
$guiScript = Join-Path $repo 'scripts\host\serial_app.py'
$remoteLab = '/run/media/mmcblk0p1/asr-lab-v1/navigator_serial_lab.sh'

if ($TimeoutSeconds -lt 1) { throw '-TimeoutSeconds must be positive.' }
if ($Action -in @('Start', 'Restore', 'Status', 'Bootstrap') -and
    $AppPort -ieq $MaintenancePort) {
    throw 'AppPort and MaintenancePort must be distinct for board actions.'
}
if ($Action -eq 'Bootstrap' -and !$ColdStart) {
    throw 'Bootstrap is for a cold-booted board and requires the explicit -ColdStart switch.'
}
if (!(Test-Path -LiteralPath $boardUart -PathType Leaf)) { throw "Missing board UART helper: $boardUart" }
if (!(Test-Path -LiteralPath $guiScript -PathType Leaf)) { throw "Missing serial app: $guiScript" }

function Invoke-LabBoardAction([string] $Port, [string] $Operation) {
    if ($Operation -notin @('prepare', 'start', 'restore', 'status')) {
        throw "Internal error: invalid board operation '$Operation'."
    }
    $remoteCommand = "sh $remoteLab $Operation"
    if ($Operation -eq 'restore') { $remoteCommand += ' --host-tx-stopped' }
    Write-Host "Board action '$Operation' through $Port (115200 8N1)."
    & $boardUart -Action Run -RemoteCommand $remoteCommand -Port $Port -TimeoutSeconds $TimeoutSeconds
}

function Test-Python([string] $PythonPath) {
    if (!(Test-Path -LiteralPath $PythonPath -PathType Leaf)) { return $null }
    $probe = & $PythonPath -c 'import serial, tkinter; print(serial.VERSION)' 2>&1
    if ($LASTEXITCODE -eq 0 -and (($probe | Out-String).Trim() -eq '3.5')) {
        return [pscustomobject]@{ Path = $PythonPath; Source = 'verified pySerial 3.5 environment' }
    }
    return $null
}

function Resolve-SerialPython {
    $venvPython = Join-Path $repo 'build\host\p8-s04-serial\Scripts\python.exe'
    $verified = Test-Python $venvPython
    if ($verified) { return $verified }

    $system = Get-Command python -ErrorAction SilentlyContinue
    if ($system) {
        $verified = Test-Python $system.Source
        if ($verified) {
            $verified.Source = 'system Python with pySerial 3.5 and Tkinter'
            return $verified
        }
    }
    throw "No usable Python was found. Expected pySerial 3.5 and Tkinter. Restore $venvPython or install pyserial==3.5 into system Python."
}

function Open-Workbench {
    $python = Resolve-SerialPython

    # Avoid opening a second copy for the same COM port. This only inspects
    # local process command lines; it does not enumerate, open, or poll COM3.
    try {
        $portPattern = '(?i)--ui-port\s+"?' + [regex]::Escape($AppPort) + '(?="|\s|$)'
        $existing = Get-CimInstance Win32_Process -Filter "Name='python.exe' OR Name='pythonw.exe'" |
            Where-Object {
                $_.CommandLine -and
                $_.CommandLine.Contains('serial_app.py') -and
                $_.CommandLine.Contains('--control-ui') -and
                $_.CommandLine.Contains('--ui-mode physical') -and
                $_.CommandLine -match $portPattern
            } | Select-Object -First 1
        if ($existing) {
            Write-Host "Physical serial workbench for $AppPort is already open (PID $($existing.ProcessId))."
            return
        }
    } catch {
        Write-Warning "Could not inspect existing GUI processes; starting a new window. $($_.Exception.Message)"
    }

    $quotedGui = '"' + $guiScript + '"'
    $arguments = @($quotedGui, '--control-ui', '--ui-mode', 'physical', '--ui-port', $AppPort,
                   '--baud', '115200') -join ' '
    $guiPython = Join-Path (Split-Path -Parent $python.Path) 'pythonw.exe'
    if (!(Test-Path -LiteralPath $guiPython -PathType Leaf)) { $guiPython = $python.Path }
    $process = Start-Process -FilePath $guiPython -ArgumentList $arguments -WorkingDirectory $repo -PassThru
    Write-Host "Opened the Tk physical serial workbench on $AppPort using $($python.Source) (PID $($process.Id))."
    Write-Host 'The window does not connect or send anything until you click Connect.'
}

switch ($Action) {
    'Open' {
        Open-Workbench
    }
    'Prepare' {
        Invoke-LabBoardAction -Port $AppPort -Operation 'prepare'
    }
    'Start' {
        Invoke-LabBoardAction -Port $MaintenancePort -Operation 'start'
        if ($OpenAfterStart) { Open-Workbench }
    }
    'Restore' {
        if (!$HostTxStopped) {
            throw "Restore requires -HostTxStopped after you have closed the PC workbench and confirmed host transmit is stopped."
        }
        Invoke-LabBoardAction -Port $MaintenancePort -Operation 'restore'
    }
    'Status' {
        Invoke-LabBoardAction -Port $MaintenancePort -Operation 'status'
    }
    'Bootstrap' {
        Invoke-LabBoardAction -Port $AppPort -Operation 'prepare'
        $confirmation = Read-Host "Attach the USB Slave cable, wait for $MaintenancePort enumeration, then type ATTACHED"
        if ($confirmation -cne 'ATTACHED') { throw 'Bootstrap stopped before Start; no maintenance-port command was sent.' }
        if ([System.IO.Ports.SerialPort]::GetPortNames() -notcontains $MaintenancePort) {
            throw "$MaintenancePort is not enumerated by Windows. Start was not sent; check USB Slave cable/driver."
        }
        Invoke-LabBoardAction -Port $MaintenancePort -Operation 'start'
        Open-Workbench
    }
}
