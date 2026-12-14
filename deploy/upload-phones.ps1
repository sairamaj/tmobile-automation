param(
    [string]$Region = "us-west-2",
    [string]$TableName = "TMobile",
    [string]$CsvPath = ""
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

if ($env:DYNAMODB_ENDPOINT -or $env:S3_ENDPOINT) {
    throw "Unset DYNAMODB_ENDPOINT and S3_ENDPOINT. This script writes PhoneNames on the AWS table."
}
if ($env:AWS_ACCESS_KEY_ID -eq "local") {
    throw "Unset AWS_ACCESS_KEY_ID. This shell still has the local test key."
}

$python = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    $python = "python"
}

$uploadArgs = @("-m", "fairline.upload_phones", "--region", $Region, "--table", $TableName)
if ($CsvPath) {
    $uploadArgs += @("--csv", $CsvPath)
}

& $python @uploadArgs
if ($LASTEXITCODE -ne 0) {
    throw "PhoneNames upload failed"
}
