param(
    [Parameter(Mandatory = $true, Position = 0)]
    [string]$Pdf
)

$ErrorActionPreference = "Stop"
$Root = $PSScriptRoot
Set-Location $Root

if (-not (Test-Path -LiteralPath $Pdf)) {
    $inSamples = Join-Path $Root (Join-Path "samples" $Pdf)
    if (Test-Path -LiteralPath $inSamples) {
        $Pdf = $inSamples
    } else {
        throw "PDF not found: $Pdf"
    }
}

$Pdf = (Resolve-Path -LiteralPath $Pdf).Path
$name = Split-Path -Leaf $Pdf
$months = @{
    jan = "Jan"; feb = "Feb"; mar = "Mar"; apr = "Apr"; may = "May"; jun = "Jun"
    jul = "Jul"; aug = "Aug"; sep = "Sep"; oct = "Oct"; nov = "Nov"; dec = "Dec"
}
if ($name -match '^SummaryBill(.+)\.pdf$' -and $Matches[1] -notmatch '\s') {
    $month = $Matches[1]
} elseif ($name -match '^(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) (\d{2})BillSummary\.pdf$') {
    $month = "$($months[$Matches[1].ToLower()])20$($Matches[2])"
} else {
    throw "File name must be SummaryBill{month}.pdf or {Mon} {yy}BillSummary.pdf"
}

if (-not $env:OPENAI_API_KEY) {
    throw "Set OPENAI_API_KEY"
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

$Python = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $Python)) {
    $Python = "python"
}

$env:FAIRLINE_TEST_MONTH = $month
$env:FAIRLINE_TEST_PDF = $name
& $Python -c @'
import os
from fairline.aws import dynamodb_table, s3_client
from fairline.settings import load_settings
from fairline.store import clear_month

settings = load_settings()
month = os.environ["FAIRLINE_TEST_MONTH"]
pdf_name = os.environ["FAIRLINE_TEST_PDF"]
table = dynamodb_table(settings)
clear_month(table, month)
client = s3_client(settings)

def delete_prefix(prefix, match_name=None):
    token = None
    while True:
        kwargs = {"Bucket": settings.bucket, "Prefix": prefix}
        if token:
            kwargs["ContinuationToken"] = token
        response = client.list_objects_v2(**kwargs)
        for item in response.get("Contents", []):
            key = item["Key"]
            if match_name and not key.endswith("/" + match_name):
                continue
            client.delete_object(Bucket=settings.bucket, Key=key)
        if not response.get("IsTruncated"):
            break
        token = response.get("NextContinuationToken")

delete_prefix(f"pending/{month}/")
delete_prefix(f"approved/{month}/")
delete_prefix("inbox/", pdf_name)
print(f"cleared {month}")
'@
if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
}

$outbox = Join-Path $Root "outbox"
if (Test-Path -LiteralPath $outbox) {
    Get-ChildItem -LiteralPath $outbox -Filter "*-$month-*" -File | Remove-Item -Force
}

& $Python -m fairline.local put $Pdf
if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
}
& $Python -m fairline.local once
if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
}

& $Python -c @'
import os
from fairline.aws import dynamodb_table
from fairline.settings import load_settings

month = os.environ["FAIRLINE_TEST_MONTH"]
item = dynamodb_table(load_settings()).get_item(
    Key={"Name": "Bills", "Type": f"Status_{month}"}
).get("Item") or {}
status = item.get("Status", "missing")
reason = item.get("FailureReason")
if reason:
    print(f"{month} status {status} reason {reason}")
else:
    print(f"{month} status {status}")
'@
if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
}

if (Test-Path -LiteralPath $outbox) {
    $mail = Get-ChildItem -LiteralPath $outbox -Filter "*-$month-*" -File
    foreach ($file in $mail) {
        Write-Host ""
        Write-Host "---- $($file.Name) ----"
        Get-Content -LiteralPath $file.FullName
    }
}
