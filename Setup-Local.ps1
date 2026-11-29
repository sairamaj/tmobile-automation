$ErrorActionPreference = "Stop"
$Root = $PSScriptRoot
Set-Location $Root

$Python = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $Python)) {
    python -m venv .venv
}

& $Python -m pip install -e ".[dev]"
if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
}

$env:AWS_ACCESS_KEY_ID = "local"
$env:AWS_SECRET_ACCESS_KEY = "localsecret"
$env:AWS_DEFAULT_REGION = "us-west-2"
$env:DYNAMODB_ENDPOINT = "http://127.0.0.1:8001"
$env:S3_ENDPOINT = "http://127.0.0.1:9000"
$env:S3_BUCKET = "fairline-local"
$env:MAIL_OUTBOX = "outbox"
if (-not $env:OPENAI_MODEL) {
    $env:OPENAI_MODEL = "gpt-4.1"
}
if (-not $env:APPROVAL_TOKEN_SECRET) {
    
    $env:APPROVAL_TOKEN_SECRET = "local-token-secret"
}

docker compose -f existing/dynamodb/docker-compose.yaml up -d
if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
}

function Wait-HttpReady {
    param(
        [Parameter(Mandatory = $true)][string]$Url,
        [int]$TimeoutSec = 90
    )
    $deadline = (Get-Date).AddSeconds($TimeoutSec)
    while ((Get-Date) -lt $deadline) {
        try {
            Invoke-WebRequest -Uri $Url -Method GET -TimeoutSec 2 -UseBasicParsing | Out-Null
            return
        } catch {
            # DynamoDB Local answers GET / with 400 once it is serving.
            # A missing response means the port is open but the process is not ready.
            if ($_.Exception.Response) {
                return
            }
            Start-Sleep -Seconds 1
        }
    }
    throw "Timed out waiting for $Url"
}

Wait-HttpReady "http://127.0.0.1:8001/"
Wait-HttpReady "http://127.0.0.1:9000/"

& $Python -m fairline.local init
if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
}
& $Python -m fairline.local seed
if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
}
