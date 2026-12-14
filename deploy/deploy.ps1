param(
    [Parameter(Mandatory = $true)]
    [string]$SesSource,
    [string]$Region = "us-west-2",
    [string]$StackName = "fairline",
    [string]$OpenAIModel = "gpt-4.1",
    [ValidateSet("true", "false")]
    [string]$EnableInbox = "false"
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

function Require-Command([string]$Name) {
    if (-not (Get-Command $Name -ErrorAction SilentlyContinue)) {
        throw "Install $Name and run this script again."
    }
}

function Invoke-Aws {
    param([Parameter(ValueFromRemainingArguments = $true)][string[]]$AwsArgs)
    & aws @AwsArgs --region $Region
    if ($LASTEXITCODE -ne 0) {
        throw "aws $($AwsArgs -join ' ') failed"
    }
}

function Ensure-Secret([string]$Name, [string]$Value) {
    & aws secretsmanager describe-secret --secret-id $Name --region $Region --query Name --output text 1>$null 2>$null
    if ($LASTEXITCODE -eq 0) {
        Invoke-Aws secretsmanager put-secret-value --secret-id $Name --secret-string $Value | Out-Null
        Write-Host "Updated secret $Name"
        return
    }
    Invoke-Aws secretsmanager create-secret --name $Name --secret-string $Value | Out-Null
    Write-Host "Created secret $Name"
}

Require-Command aws
Require-Command sam

if (-not $env:OPENAI_API_KEY) {
    throw "Set OPENAI_API_KEY in this shell. The script stores it in Secrets Manager and does not write it into the template."
}
if (-not $env:APPROVAL_TOKEN_SECRET) {
    throw "Set APPROVAL_TOKEN_SECRET in this shell. The script stores it in Secrets Manager and does not write it into the template."
}

$verification = aws ses get-identity-verification-attributes --identities $SesSource --region $Region --output json
if ($LASTEXITCODE -ne 0) {
    throw "Could not check SES for $SesSource"
}
$verified = $verification | ConvertFrom-Json
$status = $verified.VerificationAttributes.$SesSource.VerificationStatus
if ($status -ne "Success") {
    throw "SES identity $SesSource is not verified in $Region. Verify it, leave the SES sandbox, then run this script again."
}

Ensure-Secret "fairline/openai" $env:OPENAI_API_KEY
Ensure-Secret "fairline/approval-token" $env:APPROVAL_TOKEN_SECRET

sam build
if ($LASTEXITCODE -ne 0) { throw "sam build failed" }

# EnableInbox is an S3 notification applied after the stack exists. An unchanged
# template is still a successful deploy so that step can run.
sam deploy --config-file samconfig.toml --region $Region --stack-name $StackName --no-fail-on-empty-changeset --parameter-overrides "SesSource=$SesSource" "OpenAIModel=$OpenAIModel"
if ($LASTEXITCODE -ne 0) { throw "sam deploy failed" }

$bucket = aws cloudformation describe-stacks --stack-name $StackName --region $Region --query "Stacks[0].Outputs[?OutputKey=='BucketName'].OutputValue" --output text
if ($LASTEXITCODE -ne 0 -or -not $bucket) { throw "Could not read the bucket name" }
$functionName = aws cloudformation describe-stack-resource --stack-name $StackName --region $Region --logical-resource-id ProposalFunction --query "StackResourceDetail.PhysicalResourceId" --output text
if ($LASTEXITCODE -ne 0 -or -not $functionName) { throw "Could not read the proposal function" }
$functionArn = aws lambda get-function --function-name $functionName --region $Region --query "Configuration.FunctionArn" --output text
if ($LASTEXITCODE -ne 0 -or -not $functionArn) { throw "Could not read the proposal function ARN" }

$notificationPath = Join-Path $env:TEMP "fairline-inbox-notification.json"
if ($EnableInbox -eq "true") {
    @{
        LambdaFunctionConfigurations = @(
            @{
                Id                = "fairline-inbox"
                LambdaFunctionArn = $functionArn
                Events            = @("s3:ObjectCreated:*")
                Filter            = @{
                    Key = @{
                        FilterRules = @(
                            @{ Name = "prefix"; Value = "inbox/" },
                            @{ Name = "suffix"; Value = ".pdf" }
                        )
                    }
                }
            }
        )
    } | ConvertTo-Json -Depth 6 | Set-Content -Path $notificationPath -Encoding ascii
    Write-Host "Inbox notification is on for s3://$bucket/inbox/"
} else {
    '{"LambdaFunctionConfigurations":[]}' | Set-Content -Path $notificationPath -Encoding ascii
    Write-Host "Inbox notification is off. Deploy again with -EnableInbox true after the sample bills pass."
}
aws s3api put-bucket-notification-configuration --bucket $bucket --notification-configuration "file://$notificationPath" --region $Region
if ($LASTEXITCODE -ne 0) { throw "Could not set the inbox notification" }
Remove-Item $notificationPath

$decision = aws cloudformation describe-stacks --stack-name $StackName --region $Region --query "Stacks[0].Outputs[?OutputKey=='DecisionUrl'].OutputValue" --output text
Write-Host "Bucket: s3://$bucket/inbox/"
Write-Host "Decisions: $decision"
