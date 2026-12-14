param([string]$Installer = "$PSScriptRoot\..\..\dist\FutureArchive-v1.0.0-Windows-x64-Setup.exe")
$ErrorActionPreference = 'Stop'
$Installer = (Resolve-Path -LiteralPath $Installer).Path
$key = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\{1940F372-689B-40C7-9B80-7203E407ED59}_is1'
if (![Environment]::Is64BitProcess) { throw 'Use 64-bit PowerShell for this test.' }
if (Test-Path -LiteralPath $key) { throw 'Use a test account without an existing Future Archive installation.' }
$group = 'Future Archive test ' + [guid]::NewGuid().ToString('N')
$installDir = Join-Path ([IO.Path]::GetTempPath()) $group
$shortcut = Join-Path ([Environment]::GetFolderPath('Programs')) "$group\Future Archive.lnk"
$app = Join-Path $installDir 'FutureArchive.exe'
$uninstaller = Join-Path $installDir 'unins000.exe'
$previous = @{}
$live = $null

function Invoke-CheckedProcess($file, $arguments) {
    $process = Start-Process -FilePath $file -ArgumentList $arguments -WorkingDirectory ([IO.Path]::GetTempPath()) -WindowStyle Hidden -PassThru
    if (!$process.WaitForExit(120000)) {
        $process.Kill()
        throw "$file timed out."
    }
    if ($process.ExitCode -ne 0) { throw "$file exited with code $($process.ExitCode)." }
}

try {
    Invoke-CheckedProcess $Installer "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /NOCLOSEAPPLICATIONS /NORESTARTAPPLICATIONS /DIR=`"$installDir`" /GROUP=`"$group`" /TASKS=`"`""
    if (!(Test-Path -LiteralPath $key) -or !(Test-Path -LiteralPath $shortcut)) {
        throw 'Missing uninstall registration or Start menu shortcut.'
    }
    $target = (New-Object -ComObject WScript.Shell).CreateShortcut($shortcut).TargetPath
    if ($target -ne $app) { throw "Unexpected Start menu target: $target" }

    foreach ($name in 'Path','PYTHONHOME','PYTHONPATH','VIRTUAL_ENV','QT_PLUGIN_PATH','QT_QPA_PLATFORM_PLUGIN_PATH','QT_QPA_PLATFORM') {
        $previous[$name] = [Environment]::GetEnvironmentVariable($name, 'Process')
        [Environment]::SetEnvironmentVariable($name, $null, 'Process')
    }
    $env:Path = "$env:SystemRoot\System32;$env:SystemRoot"
    Invoke-CheckedProcess $app '--self-test'
    Write-Output 'Installed forecast replay and offscreen card render passed.'

    $live = Start-Process -FilePath $target -WorkingDirectory ([IO.Path]::GetTempPath()) -WindowStyle Hidden -PassThru
    Start-Sleep -Seconds 5
    $live.Refresh()
    if ($live.HasExited) { throw "Desktop app exited early with code $($live.ExitCode)." }
    $modules = $live.Modules
    foreach ($dll in 'python314.dll','Qt6Widgets.dll','qwindows.dll','win32gui.pyd') {
        $loaded = $modules | Where-Object { $_.ModuleName -eq $dll }
        if (!$loaded -or !$loaded.FileName.StartsWith("$installDir\", [StringComparison]::OrdinalIgnoreCase)) {
            throw "Desktop app did not load bundled $dll."
        }
    }
    Write-Output 'Desktop launch passed with the installed Python, Qt and Win32 libraries.'
} finally {
    if ($live -and !$live.HasExited) { $live.Kill(); $live.WaitForExit() }
    foreach ($name in $previous.Keys) {
        [Environment]::SetEnvironmentVariable($name, $previous[$name], 'Process')
    }
    if (Test-Path -LiteralPath $uninstaller) {
        Invoke-CheckedProcess $uninstaller '/VERYSILENT /SUPPRESSMSGBOXES /NORESTART'
    }
}
# Inno's temporary cleanup process can outlive the uninstaller we launched.
$cleanup = [Diagnostics.Stopwatch]::StartNew()
do {
    $remaining = @($installDir, $shortcut, $key) | Where-Object { Test-Path -LiteralPath $_ }
    if (!$remaining) { break }
    Start-Sleep -Milliseconds 250
} while ($cleanup.Elapsed.TotalSeconds -lt 30)
if ($remaining) { throw "Uninstall left behind: $($remaining -join ', ')" }
Write-Output 'Uninstall passed.'
