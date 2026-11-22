# Fairline

Fairline reads a T-Mobile summary bill, splits the Plans total across the people on the account, and emails each person after the primary approves.

The local run uses DynamoDB Local, a local S3 server, and an outbox folder. It does not sign in to T-Mobile, and it does not write to the real AWS table.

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

Prepare the local table and the 11 sample lines. `init` and `seed` refuse to run unless `DYNAMODB_ENDPOINT` and `S3_ENDPOINT` are set.

```powershell
python -m fairline.local init
python -m fairline.local seed
```

`seed` replaces every `PhoneNames` row on the local table with the 11 numbers from the sample bills. One of them is `primary@example.com`.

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
