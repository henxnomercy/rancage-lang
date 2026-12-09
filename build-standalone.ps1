[CmdletBinding()]
param(
    [string]$GoExe = 'C:\Users\Hendra\dev-tools\go\bin\go.exe'
)

# Standalone Windows build: no Python in the artifact.
#
# Python is used only at BUILD time, to freeze the self-host compiler into
# selfhost/compiler-ir.json (tools/freeze_compiler.py). The shipped binary is a
# single statically linked Go executable: it embeds that frozen compiler IR, so
# it compiles .rcg and runs the result with no interpreter beside it. There is
# no PyInstaller, no bundled pythoncore, and no Go runtime requirement on the
# target machine.
#
# Contrast with build-windows.ps1, which bundles the Python reference
# implementation and still ships Python inside the artifact.

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

if (-not (Test-Path -LiteralPath $GoExe)) {
    throw "Go toolchain not found: $GoExe (set -GoExe to your go.exe)"
}

# Resolve the build-time Python the way this repo always does: the py launcher,
# never a bare 'python' (on some machines that is a Microsoft Store stub).
$PyLauncher = Get-Command py -ErrorAction SilentlyContinue
if ($PyLauncher) {
    $Probe = @(& $PyLauncher.Source -3 -c 'import sys; print(sys.executable)' 2>$null)
    if ($LASTEXITCODE -eq 0 -and $Probe) {
        $PythonArgs = @('-3')
        $PythonExe = $PyLauncher.Source
    }
}
if (-not $PythonExe) {
    $PythonCommand = Get-Command python -ErrorAction SilentlyContinue
    if (-not $PythonCommand) {
        throw 'Python is required at BUILD time only, to freeze the self-host compiler.'
    }
    $PythonExe = $PythonCommand.Source
    $PythonArgs = @()
}
Write-Host "Build-time Python: $PythonExe $($PythonArgs -join ' ')" -ForegroundColor DarkGray

$GoVm = Join-Path $Root 'tools\go-vm'
$Artifact = Join-Path $Root 'selfhost\compiler-ir.json'
$PackageRoot = Join-Path $Root 'dist\cage-standalone-windows-x64'
$ExeName = 'cage.exe'
$CageExe = Join-Path $GoVm $ExeName

Write-Host 'Freezing the self-host compiler to IR (build-time Python)...' -ForegroundColor Cyan
& $PythonExe @PythonArgs tools\freeze_compiler.py
if ($LASTEXITCODE -ne 0) { throw "freeze_compiler.py failed with exit code $LASTEXITCODE" }
if (-not (Test-Path -LiteralPath $Artifact)) { throw "artifact not produced: $Artifact" }

Write-Host 'Verifying the frozen compiler reproduces the reference compiler...' -ForegroundColor Cyan
& $PythonExe @PythonArgs tools\freeze_compiler.py --verify
if ($LASTEXITCODE -ne 0) { throw "freeze verification failed with exit code $LASTEXITCODE" }

# go:embed cannot reach outside its own directory, so stage a copy next to the
# Go sources. tools/go-vm/.gitignore keeps the copy out of the tree.
Copy-Item -LiteralPath $Artifact -Destination (Join-Path $GoVm 'compiler-ir.json') -Force

Write-Host 'Running Go unit tests...' -ForegroundColor Cyan
Push-Location $GoVm
try {
    & $GoExe test ./...
    if ($LASTEXITCODE -ne 0) { throw "go test failed with exit code $LASTEXITCODE" }

    Write-Host 'Building the standalone executable...' -ForegroundColor Cyan
    & $GoExe build -trimpath -o $ExeName .
    if ($LASTEXITCODE -ne 0) { throw "go build failed with exit code $LASTEXITCODE" }
} finally {
    Pop-Location
}
if (-not (Test-Path -LiteralPath $CageExe)) { throw "build produced no executable: $CageExe" }

# Assemble the package.
if (Test-Path -LiteralPath $PackageRoot) {
    Remove-Item -LiteralPath $PackageRoot -Recurse -Force
}
New-Item -ItemType Directory -Force -Path $PackageRoot, (Join-Path $PackageRoot 'licenses') | Out-Null
Copy-Item -LiteralPath $CageExe -Destination (Join-Path $PackageRoot $ExeName) -Force
Copy-Item -LiteralPath (Join-Path $Root 'examples') -Destination $PackageRoot -Recurse -Force
Copy-Item -LiteralPath (Join-Path $Root 'docs\project\README-STANDALONE.md') `
    -Destination (Join-Path $PackageRoot 'README.txt') -Force
Copy-Item -LiteralPath (Join-Path $Root 'THIRD-PARTY-NOTICES.md') `
    -Destination (Join-Path $PackageRoot 'THIRD-PARTY-NOTICES.txt') -Force

$RepoLicense = Join-Path $Root 'LICENSE'
if (Test-Path -LiteralPath $RepoLicense) {
    Copy-Item -LiteralPath $RepoLicense -Destination (Join-Path $PackageRoot 'LICENSE.txt') -Force
} else {
    throw 'Repository LICENSE file was not found; refusing to package without the project licensing notice.'
}
Copy-Item -Path (Join-Path $Root 'licenses\*') -Destination (Join-Path $PackageRoot 'licenses') -Recurse -Force

$GoLicense = Join-Path (Split-Path -Parent (Split-Path -Parent $GoExe)) 'LICENSE'
if (Test-Path -LiteralPath $GoLicense) {
    Copy-Item -LiteralPath $GoLicense -Destination (Join-Path $PackageRoot 'licenses\GO-LICENSE.txt') -Force
} else {
    throw "Go license not found: $GoLicense"
}

# The whole point of this build: no Python inside the artifact.
Write-Host 'Checking the package contains no Python runtime...' -ForegroundColor Cyan
$PythonTraces = @(
    Get-ChildItem -LiteralPath $PackageRoot -Recurse -File |
        Where-Object { $_.Name -match '(?i)^python|pythoncore|\.pyd$' -or $_.Extension -eq '.py' }
)
if ($PythonTraces.Count -gt 0) {
    throw ("Python traces found in the standalone package: " +
        (($PythonTraces | ForEach-Object { $_.Name }) -join ', '))
}
Write-Host '  no Python runtime files present' -ForegroundColor Green

function Test-StandaloneExecutable {
    param(
        [Parameter(Mandatory = $true)][string]$Executable,
        [Parameter(Mandatory = $true)][string]$Example
    )

    Write-Host "Smoke test: --version" -ForegroundColor Cyan
    $VersionOutput = @(& $Executable --version 2>&1)
    if ($LASTEXITCODE -ne 0) { throw "--version failed with exit code $LASTEXITCODE" }
    $VersionText = $VersionOutput -join "`n"
    if ($VersionText -notmatch 'RANCAGE\s+\S+') { throw "unexpected version output: $VersionText" }
    Write-Host $VersionText

    Write-Host "Smoke test: run hello.rcg" -ForegroundColor Cyan
    $RunOutput = @(& $Executable run $Example 2>&1)
    if ($LASTEXITCODE -ne 0) { throw "hello.rcg failed with exit code $LASTEXITCODE" }
    $RunText = $RunOutput -join "`n"
    if ($RunText -notmatch 'Hello from RANCAGE' -or $RunText -notmatch 'RANCAGE v0\.1 is running\.') {
        throw "unexpected program output: $RunText"
    }
    Write-Host $RunText

    Write-Host "Smoke test: check hello.rcg" -ForegroundColor Cyan
    & $Executable check $Example
    if ($LASTEXITCODE -ne 0) { throw "check failed with exit code $LASTEXITCODE" }

    Write-Host "Smoke test: dump-ir hello.rcg" -ForegroundColor Cyan
    $IrOutput = @(& $Executable dump-ir $Example 2>&1)
    if ($LASTEXITCODE -ne 0) { throw "dump-ir failed with exit code $LASTEXITCODE" }
    $IrText = $IrOutput -join ''
    if ($IrText -notmatch '"format":"RANCAGE-IR"' -and $IrText -notmatch '"format": "RANCAGE-IR"') {
        throw "dump-ir did not produce RANCAGE-IR: $($IrText.Substring(0, [Math]::Min(200, $IrText.Length)))"
    }
    Write-Host '  IR text looks valid'
}

$PackagedExe = Join-Path $PackageRoot $ExeName
$ExamplePath = Join-Path $PackageRoot 'examples\hello.rcg'
Test-StandaloneExecutable -Executable $PackagedExe -Example $ExamplePath

$TarCommand = Get-Command tar.exe -ErrorAction SilentlyContinue
if (-not $TarCommand) { throw 'tar.exe was not found. It is required to create the ZIP archive.' }
$TarExe = $TarCommand.Source
$ZipPath = Join-Path $Root 'dist\cage-standalone-windows-x64.zip'

for ($Attempt = 1; $Attempt -le 3; $Attempt++) {
    if (Test-Path -LiteralPath $ZipPath) { Remove-Item -LiteralPath $ZipPath -Force }
    Write-Host "Creating ZIP (attempt $Attempt of 3)..." -ForegroundColor Cyan
    & $TarExe -a -c -f $ZipPath -C $PackageRoot .
    if ($LASTEXITCODE -eq 0 -and (Test-Path -LiteralPath $ZipPath) -and (Get-Item -LiteralPath $ZipPath).Length -gt 0) {
        break
    }
    if ($Attempt -eq 3) { throw 'ZIP creation failed after 3 attempts.' }
    Start-Sleep -Seconds 2
}

$ArchiveListing = @(& $TarExe -tf $ZipPath 2>&1)
if ($LASTEXITCODE -ne 0) { throw 'The generated ZIP could not be listed.' }
$ListingText = $ArchiveListing -join "`n"
foreach ($Required in @($ExeName, 'README.txt', 'LICENSE.txt', 'THIRD-PARTY-NOTICES.txt',
                        'licenses/CORE-PROPRIETARY.txt', 'licenses/GO-LICENSE.txt',
                        'examples/hello.rcg')) {
    $Pattern = '(?m)(^|/)' + [regex]::Escape($Required) + '$'
    if ($ListingText -notmatch $Pattern) { throw "The generated ZIP is missing: $Required" }
}
if ($ListingText -match '(?im)(^|/)python') { throw 'The generated ZIP contains a Python file.' }

$HashLines = @(
    "SHA256  $ExeName  $((Get-FileHash -LiteralPath $PackagedExe -Algorithm SHA256).Hash)",
    "SHA256  cage-standalone-windows-x64.zip  $((Get-FileHash -LiteralPath $ZipPath -Algorithm SHA256).Hash)"
)
$HashPath = Join-Path $Root 'dist\SHA256SUMS-standalone.txt'
$HashLines | Set-Content -LiteralPath $HashPath -Encoding ascii

Write-Host ''
Write-Host 'Standalone build (no Python in the artifact) completed:' -ForegroundColor Green
Write-Host "  $PackagedExe"
Write-Host "  $ZipPath"
Write-Host "  $HashPath"
