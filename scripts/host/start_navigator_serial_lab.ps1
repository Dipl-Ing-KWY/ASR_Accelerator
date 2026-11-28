[CmdletBinding()]
param(
    [Parameter(Mandatory)]
    [ValidateSet('Open', 'Prepare', 'Start', 'Restore', 'Status', 'Bootstrap', 'Launch')]
    [string] $Action,

    [ValidatePattern('^COM[1-9][0-9]*$')]
    [string] $AppPort = 'COM3',

    [ValidatePattern('^COM[1-9][0-9]*$')]
    [string] $MaintenancePort = 'COM4',
    [int] $TimeoutSeconds = 120,
    [switch] $HostTxStopped,
    [switch] $OpenAfterStart,
    [switch] $ColdStart,
    [switch] $VoiceTts
)

$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..\..')).Path
$boardUart = Join-Path $repo 'scripts\benchmark\p1_004_board_uart.ps1'
$guiScript = Join-Path $repo 'scripts\host\serial_app.py'
$remoteLab = '/run/media/mmcblk0p1/asr-lab-v1/navigator_serial_lab.sh'
$voiceLab = '/tmp/p9_serial_voice/navigator_tts_serial_lab.sh'

if ($TimeoutSeconds -lt 1) { throw '-TimeoutSeconds must be positive.' }
if ($Action -in @('Start', 'Restore', 'Status', 'Bootstrap', 'Launch') -and
    $AppPort -ieq $MaintenancePort) {
    throw 'AppPort and MaintenancePort must be distinct for board actions.'
}
if ($Action -eq 'Bootstrap' -and !$ColdStart) {
    throw 'Bootstrap is for a cold-booted board and requires the explicit -ColdStart switch.'
}
if ($Action -eq 'Launch' -and !$VoiceTts) { throw 'Launch requires -VoiceTts.' }
if (!(Test-Path -LiteralPath $boardUart -PathType Leaf)) { throw "Missing board UART helper: $boardUart" }
if (!(Test-Path -LiteralPath $guiScript -PathType Leaf)) { throw "Missing serial app: $guiScript" }

function Invoke-LabBoardAction([string] $Port, [string] $Operation) {
    if ($Operation -notin @('prepare', 'start', 'restore', 'status')) {
        throw "Internal error: invalid board operation '$Operation'."
    }
    $entry = if ($VoiceTts -and $Operation -ne 'prepare') { $voiceLab } else { $remoteLab }
    $remoteCommand = "sh $entry $Operation"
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

function Find-OpenWorkbench {
    # Avoid opening a second copy for the same COM port. This only inspects
    # local process command lines; it does not enumerate, open, or poll COM3.
    try {
        $portPattern = '(?i)--ui-port\s+"?' + [regex]::Escape($AppPort) + '(?="|\s|$)'
        Get-CimInstance Win32_Process -Filter "Name='python.exe' OR Name='pythonw.exe'" |
            Where-Object {
                $_.CommandLine -and
                $_.CommandLine.Contains('serial_app.py') -and
                $_.CommandLine.Contains('--control-ui') -and
                $_.CommandLine -match '--ui-mode\s+(physical|tts)(?=\s|$)' -and
                $_.CommandLine -match $portPattern
            } | Select-Object -First 1
    } catch {
        Write-Warning "Could not inspect existing GUI processes. $($_.Exception.Message)"
    }
}

function Open-Workbench([switch] $AutoConnect, $PythonEnvironment) {
    $python = if ($PythonEnvironment) { $PythonEnvironment } else { Resolve-SerialPython }
    $mode = if ($VoiceTts) { 'tts' } else { 'physical' }
    $existing = Find-OpenWorkbench
    if ($existing) {
        Write-Host "Physical serial workbench for $AppPort is already open (PID $($existing.ProcessId))."
        return
    }
    $quotedGui = '"' + $guiScript + '"'
    $arguments = @($quotedGui, '--control-ui', '--ui-mode', $mode, '--ui-port', $AppPort,
                   '--baud', '115200') -join ' '
    if ($AutoConnect) { $arguments += ' --ui-auto-connect' }
    $guiPython = Join-Path (Split-Path -Parent $python.Path) 'pythonw.exe'
    if (!(Test-Path -LiteralPath $guiPython -PathType Leaf)) { $guiPython = $python.Path }
    $process = Start-Process -FilePath $guiPython -ArgumentList $arguments -WorkingDirectory $repo -PassThru
    Write-Host "Opened the Tk physical serial workbench on $AppPort using $($python.Source) (PID $($process.Id))."
    if ($AutoConnect) {
        Write-Host "The workbench connects to $AppPort automatically and waits for the board's TTS hello."
    } else {
        Write-Host 'The window does not connect or send anything until you click Connect.'
    }
}

function Install-VoiceWorkbench([string] $extension, [string] $hash) {
    $sd = '/run/media/mmcblk0p1/voice-workbench-' + $hash.Substring(0, 16) + '.tgz'
    $tag = 'p9-voice-workbench-' + [guid]::NewGuid().ToString('N')
    $upload = '/tmp/' + $tag + '.tgz'
    $probe = 'if test -r ' + $sd + '; then echo P9_EXTENSION_PRESENT; fi'
    $check = @(& $boardUart -Action Run -Port $MaintenancePort -TimeoutSeconds $TimeoutSeconds -PassThru -RemoteCommand $probe)
    if ($check -notcontains 'P9_EXTENSION_PRESENT') {
        & $boardUart -Action Send -Port $MaintenancePort -LocalFile $extension -RemoteFile $upload -TimeoutSeconds $TimeoutSeconds
        $persist = 'set -e; test ! -e ' + $sd + '; cp ' + $upload + ' ' + $sd + '.part; printf "%s  %s\n" ' + $hash + ' ' + $sd + '.part | sha256sum -c; mv -n ' + $sd + '.part ' + $sd + '; sync'
        & $boardUart -Action Run -Port $MaintenancePort -RemoteCommand $persist -TimeoutSeconds $TimeoutSeconds
    }
    $install = 'set -e; test "$(tty)" = /dev/ttyGS0; test "$(cat /sys/class/tty/ttyPS0/console)" = Y; test ! -e /tmp/p9_serial_voice/uart-state; printf "%s  %s\n" ' + $hash + ' ' + $sd + ' | sha256sum -c; tmp=$(mktemp -d /tmp/p9-voice-workbench.XXXXXX); tar -xzf ' + $sd + ' -C "$tmp"; cd /tmp/p9_serial_voice; for f in navigator_tts_serial navigator_tts_serial_lab.sh VOICE_SERIAL_SHA256SUMS; do chmod 700 "$tmp/$f"; mv "$tmp/$f" "$f"; done; sha256sum -c VOICE_SERIAL_SHA256SUMS; echo ' + $hash + ' > .unified-voice; echo P9_VOICE_EXTENSION_STAGED'
    & $boardUart -Action Run -Port $MaintenancePort -RemoteCommand $install -TimeoutSeconds $TimeoutSeconds
}

function Invoke-VoiceLaunch {
    $existing = Find-OpenWorkbench
    if ($existing) {
        if ($existing.CommandLine -match '--ui-auto-connect(?:\s|$)') {
            Write-Host "The TTS workbench for $AppPort is already open (PID $($existing.ProcessId))."
            return
        }
        throw "Close the existing serial workbench for $AppPort before the first one-click launch."
    }
    $python = Resolve-SerialPython
    $extension = Join-Path $repo 'artifacts\board\20261128-navigator-voice-workbench-r3\voice-workbench.tgz'
    if (!(Test-Path -LiteralPath $extension -PathType Leaf)) {
        throw "Missing voice workbench board extension: $extension"
    }
    $extensionHash = (Get-FileHash -LiteralPath $extension -Algorithm SHA256).Hash.ToLowerInvariant()
    if ([IO.Ports.SerialPort]::GetPortNames() -notcontains $MaintenancePort) {
        $prepare = 'if test -d /sys/kernel/config/device-tree/overlays/asr-lab-v1-usb && test ! -d /sys/class/udc/ci_hdrc.0; then echo "USB3320 probe failed this boot. Unplug USB Slave, power-cycle the board, and run Launch again."; exit 1; fi; sh ' + $remoteLab + ' prepare'
        try {
            & $boardUart -Action Run -RemoteCommand $prepare -Port $AppPort -TimeoutSeconds $TimeoutSeconds
        } catch {
            if ($_.Exception.Message -like '*did not probe*') {
                throw "$($_.Exception.Message) Unplug USB Slave, power-cycle the board, and run Launch again."
            }
            throw
        }
        $deadline = [DateTime]::UtcNow.AddSeconds($TimeoutSeconds)
        $announced = $false
        while ([IO.Ports.SerialPort]::GetPortNames() -notcontains $MaintenancePort) {
            if ([DateTime]::UtcNow -ge $deadline) {
                throw "$MaintenancePort did not enumerate. Connect the board's USB Slave data cable and rerun Launch."
            }
            if (!$announced) {
                Write-Host "Waiting for $MaintenancePort. Connect the board's USB Slave data cable if needed."
                $announced = $true
            }
            Start-Sleep -Milliseconds 500
        }
    }

    # Check for our running service on the independent maintenance UART.
    $probe = 'test "$(tty)" = /dev/ttyGS0 || { echo "Expected the board USB maintenance shell on ttyGS0."; exit 1; }; if test -r ' + $voiceLab + '; then sh ' + $voiceLab + ' status; else echo P9_TTS_KIT_MISSING; if test ! -e /run/media/mmcblk0p1/navigator-tts-serial.tar && test -r /run/media/mmcblk0p1/navigator-tts-serial.tgz; then echo P9_TTS_LEGACY_SD_KIT; fi; fi; if ! grep -qsx ' + $extensionHash + ' /tmp/p9_serial_voice/.unified-voice; then echo P9_EXTENSION_REQUIRED; fi'
    $status = @(& $boardUart -Action Run -RemoteCommand $probe -Port $MaintenancePort -TimeoutSeconds $TimeoutSeconds -PassThru)
    $running = [bool]($status -match '^P9_TTS_SERIAL_RUNNING pid=\d+$')
    $extensionRequired = $status -contains 'P9_EXTENSION_REQUIRED'
    if ($running -and $extensionRequired) {
        Write-Host 'Stopping the idle legacy workbench before installing the unified extension.'
        Invoke-LabBoardAction -Port $MaintenancePort -Operation 'restore'
        $status = @('ttyPS0_console=Y')
        $running = $false
    }
    if ($running) {
        if ($status -notcontains 'ttyPS0_console=N') { throw "TTS is running but $AppPort is still a kernel console." }
    } else {
        if ($status -match '^P9_TTS_KIT_MISSING$') {
            $release = Join-Path $repo 'artifacts\board\20261128-p9-t06-tts-serial-r2'
            $localKit = Join-Path $release 'navigator-tts-serial.tar'
            if (!(Test-Path -LiteralPath $localKit -PathType Leaf)) { throw "Local verification package missing: $localKit" }
            if ($status -contains 'P9_TTS_LEGACY_SD_KIT') {
                $upgrade = Join-Path $release 'upgrade-r1.tgz'
                $remoteUpgrade = '/tmp/p9-voice-upgrade-' + [guid]::NewGuid().ToString('N') + '.tgz'
                & $boardUart -Action Send -Port $MaintenancePort -LocalFile $upgrade -RemoteFile $remoteUpgrade -TimeoutSeconds $TimeoutSeconds
                $install = 'set -e; work=$(mktemp -d /tmp/p9-voice-upgrade.XXXXXX); tar -xzf ' + $remoteUpgrade + ' -C "$work"; sh "$work/install-sd-r2.sh"'
                & $boardUart -Action Run -Port $MaintenancePort -RemoteCommand $install -TimeoutSeconds $TimeoutSeconds
            }
            $sha = (Get-FileHash -LiteralPath $localKit -Algorithm SHA256).Hash.ToLowerInvariant()
            $stage = 'set -e; kit=/run/media/mmcblk0p1/navigator-tts-serial.tar; test -r "$kit" || { echo "Copy navigator-tts-serial.tar to the SD root once before Launch."; exit 1; }; test ! -e /tmp/p9_serial_voice || { echo "A partial TTS staging directory exists. Inspect it from the maintenance shell."; exit 1; }; printf "%s  %s\n" ' + $sha + ' "$kit" | sha256sum -c; stage=$(mktemp -d /tmp/p9-voice-stage.XXXXXX); tar -xf "$kit" -C "$stage"; chmod 700 "$stage/navigator_tts_serial"; mv "$stage" /tmp/p9_serial_voice'
            & $boardUart -Action Run -RemoteCommand $stage -Port $MaintenancePort -TimeoutSeconds $TimeoutSeconds
        } elseif ($status -notcontains 'ttyPS0_console=Y') {
            throw "$AppPort is already assigned to another board application. Restore that application before starting TTS."
        }
        if ($extensionRequired) { Install-VoiceWorkbench $extension $extensionHash }
        Invoke-LabBoardAction -Port $MaintenancePort -Operation 'start'
    }
    Open-Workbench -AutoConnect -PythonEnvironment $python
}

switch ($Action) {
    'Open' {
        Open-Workbench
    }
    'Launch' {
        Invoke-VoiceLaunch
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
