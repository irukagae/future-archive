param([string]$Compiler)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path "$PSScriptRoot\..\..").Path
Push-Location $root
try {
    if (!$Compiler) {
        $Compiler = @(
            (Get-Command ISCC.exe -ErrorAction SilentlyContinue).Source
            "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe"
            "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe"
        ) | Where-Object { $_ -and (Test-Path -LiteralPath $_) } | Select-Object -First 1
    }
    if (!$Compiler) { throw 'Install Inno Setup 6 or pass -Compiler with the full path to ISCC.exe.' }
    $python = '.\.venv\Scripts\python.exe'
    & $python -c "import sys, sysconfig; sys.exit(sys.version_info[:2] != (3, 14) or sysconfig.get_platform() != 'win-amd64')"
    if ($LASTEXITCODE) { throw 'The build requires x64 CPython 3.14.' }
    & $python -m PyInstaller --noconfirm --log-level WARN "$PSScriptRoot\FutureArchive.spec"
    if ($LASTEXITCODE) { throw 'PyInstaller failed.' }
    & $Compiler /Qp "$PSScriptRoot\FutureArchive.iss"
    if ($LASTEXITCODE) { throw 'Inno Setup failed.' }
} finally {
    Pop-Location
}
