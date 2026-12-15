[CmdletBinding()]
param(
    [ValidateSet("", "ws", "mqtt", "both")]
    [string]$Transport = "",
    [string]$WsUrl = "",
    [string]$WsToken = "",
    [string]$GrpcTarget = "",
    [double]$SpawnTimeout = -1,
    [switch]$Mock,
    [string]$MockScenario = "",
    [double]$MockHz = -1,
    [string]$RecordPath = "",
    [string]$ReplayPath = "",
    [double]$ReplaySpeed = -1,
    [switch]$ReplayLoop,
    [switch]$RedactPii,
    [string]$MqttHost = "",
    [int]$MqttPort = -1,
    [string]$MqttUser = "",
    [string]$MqttPassword = "",
    [switch]$MqttSsl,
    [string]$EnvFile = "",
    [switch]$ForceReinstall,
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$ExtraArgs
)

$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$BridgeDir = Split-Path -Parent $ScriptDir
$RepoRoot = Split-Path -Parent $BridgeDir
$VenvDir = Join-Path $BridgeDir ".venv"
$VenvPython = Join-Path $VenvDir "Scripts\python.exe"
$RequirementsFile = Join-Path $BridgeDir "requirements.txt"
$InstallStamp = Join-Path $VenvDir ".requirements.installed"
$GeneratorScript = Join-Path $ScriptDir "generate_proto.py"
$ProtoGenDir = Join-Path $BridgeDir "sc_bridge\proto_gen"
$Pb2File = Join-Path $ProtoGenDir "sc_telemetry_v1_pb2.py"
$Pb2GrpcFile = Join-Path $ProtoGenDir "sc_telemetry_v1_pb2_grpc.py"

function Import-DotEnvFile {
    param([string]$PathToEnv)
    if (-not (Test-Path -LiteralPath $PathToEnv -PathType Leaf)) {
        return
    }
    Write-Host "[sc-bridge] Loading environment from $PathToEnv"
    foreach ($rawLine in Get-Content -LiteralPath $PathToEnv -Encoding UTF8) {
        $line = $rawLine.Trim()
        if ([string]::IsNullOrWhiteSpace($line) -or $line.StartsWith("#")) {
            continue
        }
        if ($line.StartsWith("export ")) {
            $line = $line.Substring(7).Trim()
        }
        $eqIdx = $line.IndexOf("=")
        if ($eqIdx -lt 1) {
            continue
        }
        $key = $line.Substring(0, $eqIdx).Trim()
        $val = $line.Substring($eqIdx + 1).Trim()
        if (($val.StartsWith('"') -and $val.EndsWith('"')) -or ($val.StartsWith("'") -and $val.EndsWith("'"))) {
            if ($val.Length -ge 2) {
                $val = $val.Substring(1, $val.Length - 2)
            }
        }
        $existing = [Environment]::GetEnvironmentVariable($key, "Process")
        if ([string]::IsNullOrEmpty($existing)) {
            [Environment]::SetEnvironmentVariable($key, $val, "Process")
        }
    }
}

# Load .env if present (explicit -EnvFile, pc-bridge\.env, or repo-root\.env)
if (-not [string]::IsNullOrWhiteSpace($EnvFile)) {
    if (-not (Test-Path -LiteralPath $EnvFile -PathType Leaf)) {
        throw "Specified EnvFile not found: $EnvFile"
    }
    Import-DotEnvFile -PathToEnv $EnvFile
} else {
    $BridgeEnv = Join-Path $BridgeDir ".env"
    $RootEnv = Join-Path $RepoRoot ".env"
    if (Test-Path -LiteralPath $BridgeEnv -PathType Leaf) {
        Import-DotEnvFile -PathToEnv $BridgeEnv
    } elseif (Test-Path -LiteralPath $RootEnv -PathType Leaf) {
        Import-DotEnvFile -PathToEnv $RootEnv
    }
}

# Locate Python 3.12+
$UsePyLauncher = $false
if (Get-Command py -ErrorAction SilentlyContinue) {
    & py -3.12 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 12) else 1)" 2>$null
    if ($LASTEXITCODE -eq 0) {
        $UsePyLauncher = $true
    }
}

if (-not $UsePyLauncher) {
    $PyCmd = Get-Command python -ErrorAction SilentlyContinue
    if ($null -eq $PyCmd) {
        throw "Python 3.12+ is required. Install Python 3.12 (with py launcher) and retry."
    }
    & python -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 12) else 1)" 2>$null
    if ($LASTEXITCODE -ne 0) {
        throw "Python 3.12+ is required (py -3.12 was not found and default python is < 3.12)."
    }
}

# Create .venv if missing
if (-not (Test-Path -LiteralPath $VenvPython -PathType Leaf)) {
    Write-Host "[sc-bridge] Creating virtual environment at $VenvDir ..."
    if ($UsePyLauncher) {
        & py -3.12 -m venv $VenvDir
    } else {
        & python -m venv $VenvDir
    }
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to create virtual environment at $VenvDir"
    }
    $ForceReinstall = $true
}

# Activate .venv for current session
$ActivateScript = Join-Path $VenvDir "Scripts\Activate.ps1"
if (Test-Path -LiteralPath $ActivateScript -PathType Leaf) {
    . $ActivateScript
}

# Install requirements if new venv, requirements changed, or -ForceReinstall
$NeedInstall = $ForceReinstall -or (-not (Test-Path -LiteralPath $InstallStamp -PathType Leaf))
if (-not $NeedInstall -and (Test-Path -LiteralPath $RequirementsFile -PathType Leaf)) {
    $ReqTime = (Get-Item -LiteralPath $RequirementsFile).LastWriteTimeUtc
    $StampTime = (Get-Item -LiteralPath $InstallStamp).LastWriteTimeUtc
    if ($ReqTime -gt $StampTime) {
        $NeedInstall = $true
    }
}

if ($NeedInstall) {
    Write-Host "[sc-bridge] Installing dependencies from $RequirementsFile ..."
    & $VenvPython -m pip install --upgrade pip
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to upgrade pip in $VenvDir"
    }
    & $VenvPython -m pip install -r $RequirementsFile
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to install requirements from $RequirementsFile"
    }
    Set-Content -LiteralPath $InstallStamp -Value (Get-Date -Format "o") -Encoding UTF8
}

# Generate protobuf stubs if missing
if ((-not (Test-Path -LiteralPath $Pb2File -PathType Leaf)) -or (-not (Test-Path -LiteralPath $Pb2GrpcFile -PathType Leaf))) {
    Write-Host "[sc-bridge] Generating protobuf/gRPC stubs ..."
    & $VenvPython $GeneratorScript
    if ($LASTEXITCODE -ne 0) {
        throw "Protobuf code generation failed."
    }
}

# Configure runtime paths
if ([string]::IsNullOrWhiteSpace($env:SC_CONTRACT_DIR)) {
    $env:SC_CONTRACT_DIR = Join-Path $RepoRoot "shared\contract"
}
$env:PYTHONPATH = $BridgeDir

# Resolve effective transport and prompt interactively only if required endpoints are missing
$EffectiveTransport = if (-not [string]::IsNullOrWhiteSpace($Transport)) {
    $Transport
} elseif (-not [string]::IsNullOrWhiteSpace($env:SC_TRANSPORT)) {
    $env:SC_TRANSPORT
} else {
    "ws"
}

function Test-ExtraArgFlag {
    param([string[]]$ArgList, [string]$FlagName)
    if ($null -eq $ArgList) {
        return $false
    }
    foreach ($item in $ArgList) {
        if ($item -eq $FlagName -or $item -like "$FlagName=*") {
            return $true
        }
    }
    return $false
}

$IsInteractivePrompt = [Environment]::UserInteractive -and (-not [Console]::IsInputRedirected)
$HasWsUrlInExtra = Test-ExtraArgFlag -ArgList $ExtraArgs -FlagName "--ws-url"
$HasWsTokenInExtra = Test-ExtraArgFlag -ArgList $ExtraArgs -FlagName "--ws-token"
$HasMqttHostInExtra = Test-ExtraArgFlag -ArgList $ExtraArgs -FlagName "--mqtt-host"

if (($EffectiveTransport -eq "ws" -or $EffectiveTransport -eq "both") -and (-not $HasWsUrlInExtra)) {
    if ([string]::IsNullOrWhiteSpace($WsUrl) -and [string]::IsNullOrWhiteSpace($env:SC_WS_URL)) {
        if ($IsInteractivePrompt) {
            $WsUrl = Read-Host "Enter Home Assistant App WebSocket URL (e.g. ws://<HA_HOST>:8765/ws)"
        }
        if ([string]::IsNullOrWhiteSpace($WsUrl)) {
            throw "WebSocket URL is required for transport '$EffectiveTransport'. Pass -WsUrl, --ws-url, or set SC_WS_URL (e.g. ws://<HA_HOST>:8765/ws)."
        }
    }
    if ([string]::IsNullOrWhiteSpace($WsToken) -and [string]::IsNullOrWhiteSpace($env:SC_WS_TOKEN) -and (-not $HasWsTokenInExtra)) {
        if ($IsInteractivePrompt) {
            $SecToken = Read-Host "Enter WebSocket Bearer Token (SC_WS_TOKEN; leave blank only for local loopback tests)" -AsSecureString
            if ($null -ne $SecToken -and $SecToken.Length -gt 0) {
                $Bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($SecToken)
                try {
                    $WsToken = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($Bstr)
                } finally {
                    [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($Bstr)
                }
            }
        }
    }
}

if (($EffectiveTransport -eq "mqtt" -or $EffectiveTransport -eq "both") -and (-not $HasMqttHostInExtra)) {
    if ([string]::IsNullOrWhiteSpace($MqttHost) -and [string]::IsNullOrWhiteSpace($env:SC_MQTT_HOST)) {
        if ($IsInteractivePrompt) {
            $MqttHost = Read-Host "Enter MQTT Broker Host (e.g. <HA_HOST>)"
        }
        if ([string]::IsNullOrWhiteSpace($MqttHost)) {
            throw "MQTT host is required for transport '$EffectiveTransport'. Pass -MqttHost, --mqtt-host, or set SC_MQTT_HOST."
        }
    }
}

# Build CLI arguments
$CliArgs = New-Object System.Collections.Generic.List[string]
if (-not [string]::IsNullOrWhiteSpace($Transport)) {
    $CliArgs.Add("--transport"); $CliArgs.Add($Transport)
}
if (-not [string]::IsNullOrWhiteSpace($WsUrl)) {
    $CliArgs.Add("--ws-url"); $CliArgs.Add($WsUrl)
}
if (-not [string]::IsNullOrWhiteSpace($WsToken)) {
    $CliArgs.Add("--ws-token"); $CliArgs.Add($WsToken)
}
if (-not [string]::IsNullOrWhiteSpace($GrpcTarget)) {
    $CliArgs.Add("--grpc-target"); $CliArgs.Add($GrpcTarget)
}
if ($SpawnTimeout -ge 0) {
    $CliArgs.Add("--spawn-timeout"); $CliArgs.Add([string]$SpawnTimeout)
}
if ($Mock) {
    $CliArgs.Add("--mock")
}
if (-not [string]::IsNullOrWhiteSpace($MockScenario)) {
    $CliArgs.Add("--mock-scenario"); $CliArgs.Add($MockScenario)
}
if ($MockHz -gt 0) {
    $CliArgs.Add("--mock-hz"); $CliArgs.Add([string]$MockHz)
}
if (-not [string]::IsNullOrWhiteSpace($RecordPath)) {
    $CliArgs.Add("--record"); $CliArgs.Add($RecordPath)
}
if (-not [string]::IsNullOrWhiteSpace($ReplayPath)) {
    $CliArgs.Add("--replay"); $CliArgs.Add($ReplayPath)
}
if ($ReplaySpeed -ge 0) {
    $CliArgs.Add("--replay-speed"); $CliArgs.Add([string]$ReplaySpeed)
}
if ($ReplayLoop) {
    $CliArgs.Add("--replay-loop")
}
if ($RedactPii) {
    $CliArgs.Add("--redact-pii")
}
if (-not [string]::IsNullOrWhiteSpace($MqttHost)) {
    $CliArgs.Add("--mqtt-host"); $CliArgs.Add($MqttHost)
}
if ($MqttPort -gt 0) {
    $CliArgs.Add("--mqtt-port"); $CliArgs.Add([string]$MqttPort)
}
if (-not [string]::IsNullOrWhiteSpace($MqttUser)) {
    $CliArgs.Add("--mqtt-user"); $CliArgs.Add($MqttUser)
}
if (-not [string]::IsNullOrWhiteSpace($MqttPassword)) {
    $CliArgs.Add("--mqtt-password"); $CliArgs.Add($MqttPassword)
}
if ($MqttSsl) {
    $CliArgs.Add("--mqtt-ssl")
}
if ($null -ne $ExtraArgs) {
    foreach ($arg in $ExtraArgs) {
        $CliArgs.Add($arg)
    }
}

Write-Host "[sc-bridge] Launching sc_bridge.cli ..."
& $VenvPython -m sc_bridge.cli @CliArgs
exit $LASTEXITCODE
