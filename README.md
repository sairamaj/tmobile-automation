# Fairline

Fairline reads a T-Mobile summary bill, splits the Plans total across the people on the account, and emails each person after the primary approves.

The local run uses DynamoDB Local, a local S3 server, and an outbox folder. It does not sign in to T-Mobile, and it does not write to the real AWS table.

## Architecture

The primary downloads the summary PDF from T-Mobile and uploads `SummaryBill{month}.pdf` to `inbox/`. A new object there starts the proposal function. That function reads `PhoneNames` from the `TMobile` table, asks OpenAI to divide the bill, and checks the division. The proposal email links to `/decide`. Opening the link does not approve or deny. The button does. Approval writes `Summary_{month}` and one `Details_{month}_` item per phone, keeps the PDF under `approved/`, and emails each person their own split.

```mermaid
flowchart TD
  primary["Primary"]
  participants["Participants"]
  tmobile["T-Mobile"]
  openai["OpenAI"]
  ses["Amazon SES"]

  subgraph aws ["AWS us-west-2"]
    inbox["S3 inbox/"]
    files["S3 pending/ and approved/"]
    table[("DynamoDB TMobile")]
    secrets["Secrets Manager"]
    proposal["Proposal function"]
    api["HTTP API /decide"]
    decision["Decision function"]
  end

  tmobile -->|"summary PDF"| primary
  primary -->|"SummaryBill{month}.pdf"| inbox
  inbox -->|"object created"| proposal
  proposal -->|"PDF, phone map, split rules"| openai
  proposal -->|"read PhoneNames, write Status"| table
  proposal -->|"API key and token secret"| secrets
  proposal -->|"move the PDF to pending/"| files
  proposal -->|"proposal or warning"| ses
  primary -->|"link, then the button"| api
  api --> decision
  decision -->|"token secret"| secrets
  decision -->|"Status, Summary, and Details"| table
  decision -->|"keep or delete the PDF"| files
  decision -->|"each person's split"| ses
  ses -->|"proposal, warning, and own split"| primary
  ses -->|"own split"| participants
```

`python -m fairline.local` runs the same proposal and decision functions. DynamoDB Local, the local S3 server, and `outbox/` stand in for the table, the bucket, and SES.

## Local testing

Python 3.11 or newer, Docker, and an OpenAI API key for the sample-bill check.

From the repo root in PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
docker compose -f existing/dynamodb/docker-compose.yaml up -d
```

Set the local environment. `OPENAI_API_KEY` stays in the shell. Do not put it in a file.

```powershell
$env:OPENAI_API_KEY = "sk-..."
$env:OPENAI_MODEL = "gpt-4.1"
$env:APPROVAL_TOKEN_SECRET = "local-token-secret"
$env:DYNAMODB_ENDPOINT = "http://127.0.0.1:8001"
$env:S3_ENDPOINT = "http://127.0.0.1:9000"
$env:S3_BUCKET = "fairline-local"
$env:MAIL_OUTBOX = "outbox"
$env:AWS_ACCESS_KEY_ID = "local"
$env:AWS_SECRET_ACCESS_KEY = "localsecret"
$env:AWS_DEFAULT_REGION = "us-west-2"
```

The local CLI sets `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY` to the local pair when the S3 endpoint is on this machine. The local S3 server does not use those values as a login.

Prepare the local table and the phone map. `init` and `seed` refuse to run unless `DYNAMODB_ENDPOINT` and `S3_ENDPOINT` are set.

```powershell
python -m fairline.local init
python -m fairline.local seed
```

`seed` reads `phones.csv` and replaces every `PhoneNames` row on the local table. One row is the primary. `once` and `Test-Pdf.ps1` load that same file before they read the inbox, so a number added there is a person on the next proposal and can be emailed after approval. The deployed functions never read that file. They load `PhoneNames` from DynamoDB.

### Unit tests

These do not call OpenAI. The table and bucket tests start only when ports 8001 and 9000 are open. DynamoDB Local is published on 8001 so it does not collide with another service on 8000.

```powershell
pytest
```

### Sample bills

This calls OpenAI with `OPENAI_API_KEY` and compares October, November, and December to `samples/expected.md`.

```powershell
pytest tests/test_samples.py
```

Without the key, that file is skipped.

### One month by hand

Upload a sample, let the inbox handler run once, then approve or deny. Messages are files in `outbox/`.

```powershell
python -m fairline.local put samples/SummaryBillOct2025.pdf
python -m fairline.local once
Get-Content outbox\proposal-*
python -m fairline.local decide deny Oct2025
```

`once` prints `Oct2025 pending`. The proposal file lists every person. DynamoDB has `Status_Oct2025` and does not have `Summary_Oct2025`. Deny prints `Oct2025 denied`, removes the pending PDF, and writes no summary.

Approve November:

```powershell
python -m fairline.local put samples/SummaryBillNov2025.pdf
python -m fairline.local once
python -m fairline.local decide approve Nov2025
Get-Content outbox\participant-*
```

Approve writes `Summary_Nov2025`, 11 `Details_Nov2025_` items, and `approved/Nov2025/bill.pdf`. Each participant file contains only that person's split. A second approve prints `month is approved` and does not send another round.

A second file for a month that already has a marker writes one warning and does not start another proposal:

```powershell
python -m fairline.local put samples/SummaryBillOct2025.pdf --key inbox/again/SummaryBillOct2025.pdf
python -m fairline.local once
```

`python -m fairline.local watch` polls `inbox/` every 5 seconds. Ctrl+C stops it.

December is the removed-line case. (971) 340-5485 still owes the share, $20.39, because that number stays in the map.

```powershell
python -m fairline.local put samples/SummaryBillDec2025.pdf
python -m fairline.local once
python -m fairline.local decide approve Dec2025
```

## Deploy

Deploy targets the existing `TMobile` table in `us-west-2`. It does not create that table, and it does not replace the `PhoneNames` rows. Run the sample bills locally before the first real upload.

You need the AWS CLI, the SAM CLI, and credentials for the account that owns `TMobile`. `samconfig.toml` sets the stack name to `fairline`, the region to `us-west-2`, and asks you to confirm the changeset.

If this shell was used for local testing, drop the local endpoints and the fake keys first. Otherwise the CLI talks to the local servers.

```powershell
Remove-Item Env:DYNAMODB_ENDPOINT, Env:S3_ENDPOINT, Env:S3_BUCKET, Env:MAIL_OUTBOX, Env:AWS_ACCESS_KEY_ID, Env:AWS_SECRET_ACCESS_KEY -ErrorAction SilentlyContinue
```

Use a real profile after that, for example `$env:AWS_PROFILE = "fairline"`.

### Before the script

`-SesSource` is the From address on every Fairline email: the proposal, a failure warning, and each person's split. PowerShell asks for it because the parameter is required. Pass the address you want people to see, for example `bills@yourdomain.com`.

That address, or its whole domain, has to be a verified identity in Amazon SES in `us-west-2`. The script stops when the verification status is not `Success`. Move the account out of the SES sandbox as well. Mail from the sandbox only reaches other verified addresses. The functions are allowed to send only as this identity.

`PhoneNames` on the real table needs one row per line: `Phone`, `Email`, and exactly one `Primary`. Names are the sort key, so they have to be unique. Match phones on the last 10 digits. Do not run `python -m fairline.local seed` against AWS. That command replaces every `PhoneNames` row with the addresses in `phones.csv`.

### What the script does

`deploy/deploy.ps1` stores the two secrets, builds `template.yaml`, and deploys the stack. The secrets are `fairline/openai` and `fairline/approval-token`. They come from `OPENAI_API_KEY` and `APPROVAL_TOKEN_SECRET` in the shell. A later run updates the same secrets. The template never contains the values. The functions read them at runtime.

The stack adds:

- A private S3 bucket. Public access is blocked, objects are encrypted with AES-256, and `pending/` expires after 30 days.
- A proposal function, started only when the inbox notification is on. It divides the PDF and emails the primary.
- A decision function on `GET` and `POST` `/decide`. The proposal email links there. Opening the link does not approve or deny. The button does.
- Permission for the bucket to invoke the proposal function, and permission for both functions to use `TMobile`, the bucket, the SES sender, and the secrets.

The inbox notification is applied after the stack exists. The default is off, so a PDF uploaded during the first deploy does not start a month.

```powershell
$env:OPENAI_API_KEY = "sk-..."
$env:APPROVAL_TOKEN_SECRET = "a-long-random-string"
.\deploy\deploy.ps1 -SesSource "bills@yourdomain.com"
```

If you run `.\deploy\deploy.ps1` with no arguments, PowerShell prompts `SesSource:`. Type the same verified From address. It is not an AWS account id, a secret name, or an S3 bucket.

Optional arguments are `-Region us-west-2`, `-StackName fairline`, and `-OpenAIModel gpt-4.1`.

SAM prints the changeset and waits for a yes. The script then prints the bucket and the decision URL:

```text
Bucket: s3://<bucket>/inbox/
Decisions: https://<api-id>.execute-api.us-west-2.amazonaws.com/decide
```

### Turn the inbox on

Leave the notification off until `pytest tests/test_samples.py` passes for the model you deploy. Then deploy again with the same sender:

```powershell
.\deploy\deploy.ps1 -SesSource "bills@yourdomain.com" -EnableInbox true
```

Upload the file you downloaded from T-Mobile. The name has to be `SummaryBill{month}.pdf`, for example `SummaryBillOct2025.pdf`. Any other name stops as unreadable.

```powershell
aws s3 cp .\SummaryBillOct2025.pdf s3://<bucket>/inbox/SummaryBillOct2025.pdf --region us-west-2
```

That upload emails the primary. Approve keeps the PDF at `approved/{month}/bill.pdf` and writes `Summary_{month}` plus one `Details_{month}_` item per phone. Deny deletes the PDF and writes no bill items. Each person, including the primary, receives only their own split. A second click does not send another round.
