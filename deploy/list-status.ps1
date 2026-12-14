param(
    [string]$Region = "us-west-2",
    [string]$TableName = "TMobile",
    [string]$Month = ""
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

if ($env:DYNAMODB_ENDPOINT -or $env:S3_ENDPOINT) {
    throw "Unset DYNAMODB_ENDPOINT and S3_ENDPOINT. This script reads the AWS table."
}
if ($env:AWS_ACCESS_KEY_ID -eq "local") {
    throw "Unset AWS_ACCESS_KEY_ID. This shell still has the local test key."
}

$python = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    $python = "python"
}

$listArgs = @("-m", "fairline.list_status", "--region", $Region, "--table", $TableName)
if ($Month) {
    $listArgs += $Month
}

& $python @listArgs
if ($LASTEXITCODE -ne 0) {
    throw "Bill status query failed"
}
