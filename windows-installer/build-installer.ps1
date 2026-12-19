<#
.SYNOPSIS
    Builds the Windows 11 Star Citizen Telemetry Bridge per-user MSI installer and SHA256SUMS.txt.
#>
[CmdletBinding()]
param(
    [Parameter()]
    [string]$Version = "2.0.0",

    [Parameter()]
    [switch]$SkipProtoCodegen
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$InstallerDir = $PSScriptRoot
$RepoRoot = Split-Path -Parent $InstallerDir
$PcBridgeDir = Join-Path $RepoRoot "pc-bridge"
$VenvPython = Join-Path $PcBridgeDir ".venv\Scripts\python.exe"
$PyInstallerExe = Join-Path $PcBridgeDir ".venv\Scripts\pyinstaller.exe"
$AppCsproj = Join-Path $RepoRoot "windows-app\src\StarCitizenTelemetryBridge.App\StarCitizenTelemetryBridge.App.csproj"
$WixProj = Join-Path $InstallerDir "StarCitizenTelemetryBridge.wixproj"
$StagingDir = Join-Path $InstallerDir "staging"
$DistDir = Join-Path $InstallerDir "dist"

if (-not (Test-Path $VenvPython)) {
    throw "Python 3.12 virtualenv not found at '$VenvPython'. Create it and install requirements.txt + requirements-build.txt first."
}
if (-not (Test-Path $PyInstallerExe)) {
    throw "PyInstaller not found at '$PyInstallerExe'. Install pc-bridge/requirements-build.txt first."
}

if (-not $SkipProtoCodegen) {
    Write-Host "[1/5] Generating protobuf/gRPC stubs..." -ForegroundColor Cyan
    & (Join-Path $PcBridgeDir "scripts\generate_proto.ps1")
    if ($LASTEXITCODE -ne 0) {
        throw "generate_proto.ps1 failed with exit code $LASTEXITCODE"
    }
}
else {
    Write-Host "[1/5] Skipping protobuf codegen (-SkipProtoCodegen)." -ForegroundColor Yellow
}

Write-Host "[2/5] Building PyInstaller --onedir worker (upx=False)..." -ForegroundColor Cyan
Push-Location $PcBridgeDir
try {
    & $PyInstallerExe --noconfirm --clean "sc_bridge_worker.spec"
    if ($LASTEXITCODE -ne 0) {
        throw "PyInstaller failed with exit code $LASTEXITCODE"
    }
}
finally {
    Pop-Location
}

$WorkerDist = Join-Path $PcBridgeDir "dist\sc-bridge-worker"
if (-not (Test-Path (Join-Path $WorkerDist "sc-bridge-worker.exe"))) {
    throw "Expected PyInstaller worker executable not found under '$WorkerDist'."
}

Write-Host "[3/5] Publishing Windows 11 GUI (.NET 9 win-x64 self-contained single-file)..." -ForegroundColor Cyan
if (Test-Path $StagingDir) {
    Remove-Item -Recurse -Force $StagingDir
}
New-Item -ItemType Directory -Path $StagingDir -Force | Out-Null

& dotnet publish $AppCsproj -c Release -r win-x64 --self-contained true "-p:Version=$Version" "-p:PublishSingleFile=true" "-p:IncludeNativeLibrariesForSelfExtract=true" "-p:EnableCompressionInSingleFile=true" "-p:DebugType=none" "-p:DebugSymbols=false" -m:1 -o $StagingDir
if ($LASTEXITCODE -ne 0) {
    throw "dotnet publish failed with exit code $LASTEXITCODE"
}

Write-Host "[4/5] Assembling staging directory with bundled worker and shared contracts..." -ForegroundColor Cyan
$StagedBridgeDir = Join-Path $StagingDir "bridge"
New-Item -ItemType Directory -Path $StagedBridgeDir -Force | Out-Null
Copy-Item -Path (Join-Path $WorkerDist "*") -Destination $StagedBridgeDir -Recurse -Force

$StagedLicensesDir = Join-Path $StagingDir "licenses"
New-Item -ItemType Directory -Path $StagedLicensesDir -Force | Out-Null
Copy-Item -Path (Join-Path $RepoRoot "NOTICE") -Destination $StagedLicensesDir -Force
Copy-Item -Path (Join-Path $RepoRoot "THIRD_PARTY_LICENSES.md") -Destination $StagedLicensesDir -Force
Copy-Item -Path (Join-Path $RepoRoot "LICENSES\LicenseRef-StarCitizen-Developer-Terms.txt") -Destination $StagedLicensesDir -Force

$RequiredFiles = @(
    (Join-Path $StagingDir "StarCitizenTelemetryBridge.exe"),
    (Join-Path $StagingDir "bridge\sc-bridge-worker.exe"),
    (Join-Path $StagingDir "contract\entity_catalog.json"),
    (Join-Path $StagingDir "contract\actions_allowlist.json"),
    (Join-Path $StagedLicensesDir "NOTICE"),
    (Join-Path $StagedLicensesDir "THIRD_PARTY_LICENSES.md"),
    (Join-Path $StagedLicensesDir "LicenseRef-StarCitizen-Developer-Terms.txt")
)
foreach ($req in $RequiredFiles) {
    if (-not (Test-Path $req)) {
        throw "Missing required staged artifact: $req"
    }
}

Write-Host "[5/5] Generating WiX component manifest and building per-user MSI..." -ForegroundColor Cyan
function Get-WixShortId([string]$Prefix, [string]$RelativeKey) {
    $sha = [System.Security.Cryptography.SHA256]::Create()
    try {
        $bytes = [System.Text.Encoding]::UTF8.GetBytes($RelativeKey.ToLowerInvariant())
        $hashBytes = $sha.ComputeHash($bytes)
        $hex = ([System.BitConverter]::ToString($hashBytes) -replace "-", "").Substring(0, 20)
        return "${Prefix}_${hex}"
    }
    finally {
        $sha.Dispose()
    }
}

function Get-WixDeterministicGuid([string]$NamespaceKey) {
    $sha = [System.Security.Cryptography.SHA256]::Create()
    try {
        $bytes = [System.Text.Encoding]::UTF8.GetBytes("sc-telemetry-bridge:$NamespaceKey".ToLowerInvariant())
        $hash = $sha.ComputeHash($bytes)
        $guidBytes = New-Object byte[] 16
        [Array]::Copy($hash, 0, $guidBytes, 0, 16)
        # RFC 4122 version 4/variant bits so MSI treats the GUID as a valid UUID
        $guidBytes[7] = [byte](($guidBytes[7] -band 0x0F) -bor 0x40)
        $guidBytes[8] = [byte](($guidBytes[8] -band 0x3F) -bor 0x80)
        $guid = New-Object System.Guid (,$guidBytes)
        return "{$($guid.ToString().ToUpperInvariant())}"
    }
    finally {
        $sha.Dispose()
    }
}

$ObjDir = Join-Path $InstallerDir "obj"
New-Item -ItemType Directory -Path $ObjDir -Force | Out-Null
$HarvestedWxs = Join-Path $ObjDir "HarvestedFiles.g.wxs"

$sb = New-Object System.Text.StringBuilder
[void]$sb.AppendLine('<?xml version="1.0" encoding="UTF-8"?>')
[void]$sb.AppendLine('<Wix xmlns="http://wixtoolset.org/schemas/v4/wxs">')
[void]$sb.AppendLine('  <Fragment>')
[void]$sb.AppendLine('    <DirectoryRef Id="INSTALLFOLDER">')

$dirIdMap = @{ "" = "INSTALLFOLDER" }
$subDirs = Get-ChildItem -Path $StagingDir -Directory -Recurse | Sort-Object { $_.FullName.Length }, FullName

# Emit nested <Directory> hierarchy recursively
function Write-DirTree([string]$CurrentPath, [string]$RelPrefix, [int]$Indent) {
    $pad = " " * $Indent
    $children = Get-ChildItem -Path $CurrentPath -Directory | Sort-Object Name
    foreach ($child in $children) {
        $rel = if ($RelPrefix) { "$RelPrefix\$($child.Name)" } else { $child.Name }
        $dirId = Get-WixShortId "d" $rel
        $dirIdMap[$rel] = $dirId
        $escapedName = [System.Security.SecurityElement]::Escape($child.Name)
        [void]$sb.AppendLine("$pad<Directory Id=""$dirId"" Name=""$escapedName"">")
        Write-DirTree -CurrentPath $child.FullName -RelPrefix $rel -Indent ($Indent + 2)
        [void]$sb.AppendLine("$pad</Directory>")
    }
}
Write-DirTree -CurrentPath $StagingDir -RelPrefix "" -Indent 6

[void]$sb.AppendLine('    </DirectoryRef>')
[void]$sb.AppendLine('    <ComponentGroup Id="HarvestedStagingFiles">')

# Add RemoveFolder component for every subdirectory (satisfies ICE38 & ICE64 cleanly)
foreach ($d in $subDirs) {
    $relDir = $d.FullName.Substring($StagingDir.Length).TrimStart('\')
    $dirId = $dirIdMap[$relDir]
    $rmCompId = Get-WixShortId "rc" $relDir
    $rmGuid = Get-WixDeterministicGuid "dir:$relDir"
    $rfId = Get-WixShortId "rf" $relDir
    [void]$sb.AppendLine("      <Component Id=""$rmCompId"" Directory=""$dirId"" Guid=""$rmGuid"">")
    [void]$sb.AppendLine("        <RemoveFolder Id=""$rfId"" On=""uninstall"" />")
    [void]$sb.AppendLine("        <RegistryValue Root=""HKCU"" Key=""Software\StarCitizenTelemetryBridge\Dirs"" Name=""$dirId"" Type=""integer"" Value=""1"" KeyPath=""yes"" />")
    [void]$sb.AppendLine('      </Component>')
}

$allFiles = Get-ChildItem -Path $StagingDir -File -Recurse | Sort-Object FullName
foreach ($file in $allFiles) {
    $relFile = $file.FullName.Substring($StagingDir.Length).TrimStart('\')
    $relParent = Split-Path -Parent $relFile
    $dirId = if ([string]::IsNullOrEmpty($relParent)) { "INSTALLFOLDER" } else { $dirIdMap[$relParent] }
    $compId = Get-WixShortId "fc" $relFile
    $compGuid = Get-WixDeterministicGuid "file:$relFile"
    $fileId = Get-WixShortId "fl" $relFile
    $escapedSrc = [System.Security.SecurityElement]::Escape($file.FullName)
    [void]$sb.AppendLine("      <Component Id=""$compId"" Directory=""$dirId"" Guid=""$compGuid"">")
    [void]$sb.AppendLine("        <File Id=""$fileId"" Source=""$escapedSrc"" />")
    [void]$sb.AppendLine("        <RegistryValue Root=""HKCU"" Key=""Software\StarCitizenTelemetryBridge\Components"" Name=""$compId"" Type=""integer"" Value=""1"" KeyPath=""yes"" />")
    [void]$sb.AppendLine('      </Component>')
}

[void]$sb.AppendLine('    </ComponentGroup>')
[void]$sb.AppendLine('  </Fragment>')
[void]$sb.AppendLine('</Wix>')
[System.IO.File]::WriteAllText($HarvestedWxs, $sb.ToString(), (New-Object System.Text.UTF8Encoding($false)))

& dotnet build $WixProj -c Release "-p:ProductVersion=$Version" "-p:StagingDir=$StagingDir" -m:1
if ($LASTEXITCODE -ne 0) {
    throw "WiX MSI build failed with exit code $LASTEXITCODE"
}

$MsiName = "StarCitizenTelemetryBridge-$Version-win-x64.msi"
$BuiltMsi = Get-ChildItem -Path (Join-Path $InstallerDir "bin\Release") -Recurse -Filter "*.msi" | Select-Object -First 1
if ($null -eq $BuiltMsi) {
    throw "MSI build completed but no .msi file was found under windows-installer\bin\Release."
}

New-Item -ItemType Directory -Path $DistDir -Force | Out-Null
$FinalMsiPath = Join-Path $DistDir $MsiName
Copy-Item -Path $BuiltMsi.FullName -Destination $FinalMsiPath -Force

$Hash = (Get-FileHash -Path $FinalMsiPath -Algorithm SHA256).Hash.ToLowerInvariant()
$SumsPath = Join-Path $DistDir "SHA256SUMS.txt"
"$Hash  $MsiName" | Set-Content -Path $SumsPath -Encoding ASCII

Write-Host "Build succeeded:" -ForegroundColor Green
Write-Host "  MSI:    $FinalMsiPath"
Write-Host "  SHA256: $SumsPath ($Hash)"
