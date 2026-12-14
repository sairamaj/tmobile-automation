# Plan: Fairline

Build order for `intent.md` and `design.md`. Every check in this plan runs on the local machine. Nothing in the build order deploys to AWS or writes to the real `TMobile` table.

The OpenAI key is the environment variable `OPENAI_API_KEY`. It is not written into source, tests, or this file.

## Done

A PDF named `SummaryBill{month}.pdf` dropped in the local inbox produces one proposal message for the primary. Approve writes `Summary_{month}` and `Details_{month}_{phone}` on local DynamoDB, keeps the PDF under `approved/{month}/`, and writes each person only their own split. Deny deletes the PDF and writes no participant message. A second file for that month does not create a second proposal.

## Stack

Python 3.11 or newer. The existing table code is Python, and the new code stays Python so the `TMobile` items match `existing/dynamodb/uploadbill.py`.

New code lives in `src/fairline/`. Tests live in `tests/`. `existing/dynamodb/` stays as the reference for the table shape. It is not the new pipeline. That script divides by a fixed 12 and writes before any approval.

| Piece | Local choice |
| --- | --- |
| App | `src/fairline/` |
| Tests | `pytest` |
| Table | DynamoDB Local from `existing/dynamodb/docker-compose.yaml`, host port 8001 |
| Bucket | S3-compatible server from the same compose file, port 9000. Prefixes `inbox/`, `pending/`, `approved/` |
| Model | OpenAI. Key in `OPENAI_API_KEY`. Model name in `OPENAI_MODEL` |
| Mail | Files written under `outbox/`. One file per message |
| Decisions | `python -m fairline.local`, which calls the same handlers the Lambdas will call |

`src/fairline/local.py` is the local runner. It polls `inbox/`, builds the same event the S3 notification will carry, and calls `proposal.py`. Approve and deny call `decision.py`. Deployed AWS uses the same two handlers. The local runner is how they are exercised here.

## Environment

Set these in the shell before a local run. The sample tests and the full month run read `OPENAI_API_KEY` from the environment.

```
OPENAI_API_KEY
OPENAI_MODEL
APPROVAL_TOKEN_SECRET
DYNAMODB_ENDPOINT=http://localhost:8001
S3_ENDPOINT=http://localhost:9000
S3_BUCKET=fairline-local
MAIL_OUTBOX=outbox
AWS_ACCESS_KEY_ID=local
AWS_SECRET_ACCESS_KEY=localsecret
AWS_DEFAULT_REGION=us-west-2
```

`pytest` tests that do not call OpenAI run with the key unset. `tests/test_samples.py` and the local month run require `OPENAI_API_KEY`.

Start the local services once:

```
docker compose -f existing/dynamodb/docker-compose.yaml up -d
python existing/dynamodb/create-table.py
```

The compose file publishes DynamoDB Local on host port 8001 and a local S3 server on port 9000. Fairline reads `DYNAMODB_ENDPOINT`. The bucket `fairline-local` is created by the local runner on startup.

The phone map for local runs is a fixture of the 11 numbers on the sample bills, loaded into local `PhoneNames` with a name, an email, and one `Primary`. Real participant emails are not required for the local outbox.

## Layout

```
src/fairline/
  month.py        month token from SummaryBill{month}.pdf, and the 7-weekday deadline
  phones.py       load PhoneNames, match on the last 10 digits
  check.py        every person once, equal shares, difference within $1.00
  divide.py       send the PDF, the map, and the split rules to OpenAI
  store.py        Status_, Summary_, and Details_ items on TMobile
  mail.py         proposal, participant, and warning messages
  tokens.py       signed approve and deny tokens
  proposal.py     inbox handler
  decision.py     approve and deny
  local.py        poll inbox, call the handlers, write the outbox
tests/
  test_month.py
  test_check.py
  test_store.py
  test_tokens.py
  test_decision.py
  test_proposal.py
  test_samples.py
template.yaml     saved for a later deploy. Not used by the local checks
```

`samples/expected.md` is the oracle for `test_samples.py` and for the local month run.

## Build order

### 1. Checker and month token

Implement `month.py` and `check.py` with no AWS and no OpenAI.

`month.py` accepts only `SummaryBill{month}.pdf`. `SummaryBillOct2025.pdf` yields `Oct2025`. Any other name is unreadable. The deadline is 23:59 Pacific on the 7th weekday after the proposal time. Saturday and Sunday are skipped. A US holiday on a weekday counts.

`check.py` takes the division and the phone map. It passes only when every map phone appears once, every shared share is the same, and `bill total − (person totals + NA)` is at most $1.00 in absolute value. It does not move money between people.

Check: `pytest tests/test_month.py tests/test_check.py`. Include a case where the shares are off by $0.05, which passes, and a case off by $1.01, which fails. Include the October numbers from `samples/expected.md` as a fixture that passes.

### 2. Table writer

Implement `store.py` against DynamoDB Local.

Write and read these items, and no others:

- `Bills` / `Status_{month}` for `pending`, `approved`, `denied`, and `failed`
- `Bills` / `Summary_{month}` with `Total` and `PerLine` as two-decimal strings
- `Bills` / `Details_{month}_{phone}` with `Number`, `PlanAmount`, `Equipment`, `Services`, `OneTimeCharge`, and `Total` as two-decimal strings

`Summary_` and `Details_` are written only by the approve path. A failed or denied month has a `Status_` item and no `Summary_` or `Details_` items. Creating `Status_` is conditional, so a second write for the same month does not replace a marker that is already there.

`store.py` uses `DYNAMODB_ENDPOINT`. The local tests set that to `http://localhost:8001`.

Check: `pytest tests/test_store.py`. The test queries local DynamoDB and shows the approved October fixture. A denied month has no `Summary_` item.

### 3. OpenAI division against the sample PDFs

Implement `divide.py`. It reads `OPENAI_API_KEY` and `OPENAI_MODEL` from the environment. The request sends the PDF, the phone map, and the split rules from `intent.md`. The reply is the bill total, the shared pool, one entry per person, and any NA lines.

`tests/test_samples.py` runs the three files in `samples/` through `divide.py` and `check.py`, and compares each person total, the NA total, and the difference with `samples/expected.md`.

Check, from the repo root:

```
pytest tests/test_samples.py
```

All three bills pass. This is a local test. It is the gate for the full month run in step 7.

### 4. Messages and tokens

Implement `mail.py` and `tokens.py`.

When `MAIL_OUTBOX` is set, `mail.py` writes each message as a file in that directory and does not call SES. The file names the recipient and the kind: proposal, participant, or warning.

Proposal mail goes to the primary and lists every person and NA, plus Approve and Deny links. Each row also lists that phone's charge lines. Participant mail lists only that person's equipment, services, one-time lines, share, and total. Warning mail goes to the primary, has no approval link, and names the failure: `unreadable`, `over_tolerance`, `people_map`, or already handled. A warning for a parsed bill that fails the check, including `over_tolerance` and `unreadable`, includes the same per-line split as the proposal. A blank phone is shown as `(no phone)`.

A link opens a page. Locally, `python -m fairline.local decide` performs that button. The token carries the month and the action, is signed with `APPROVAL_TOKEN_SECRET`, and expires at the deadline from step 1.

Check: `pytest tests/test_tokens.py`. The tests render all three message types into a temporary outbox, and reject a token that is expired, signed with the wrong secret, or aimed at the other action.

### 5. Approve and deny

Implement `decision.py` on top of `store.py` and `mail.py`.

The decision is accepted only when `Status_{month}` is `pending` and the token is valid. Approve sets the marker to `approved`, copies the PDF to `approved/{month}/bill.pdf`, writes the `Summary_` and `Details_` items, deletes `pending/{month}/bill.pdf`, and writes one participant message per person, including the primary. Deny sets the marker to `denied`, removes the breakdown from that marker, deletes the pending PDF, writes no bill items, and writes no participant message.

The status change is conditional on `pending`. The request that wins writes the mail. A repeat click, an approve after a deny, and a deny after an approve change nothing and write nothing. A failed participant write is tried once more immediately. If it still fails, the month stays approved and the primary gets one notice naming the addresses that failed.

Check: `pytest tests/test_decision.py` against DynamoDB Local, the local S3 server, and `MAIL_OUTBOX`. Cover approve, deny, a second click, and one address that fails both attempts.

### 6. Proposal handler

Implement `proposal.py`. The local runner and, later, the S3 notification both call this handler with the same event.

The handler writes `Status_{month}` before calling OpenAI. The same object delivered again stops with no second message. A different object for a month that already has a marker writes one warning and deletes that object. An unreadable file, an unusable map, or a failed check deletes the PDF, marks the month `failed`, and warns the primary. A passing check moves the PDF to `pending/{month}/bill.pdf`, stores the breakdown on the marker, and writes the proposal.

The map is unusable when it is empty, has more than 12 people, or has no primary.

`divide.py` is called with `OPENAI_API_KEY` on the sample path. The handler tests that do not need a real division pass a fake division into the handler.

Check: `pytest tests/test_proposal.py` against DynamoDB Local and the local S3 server. Cover a passing October fixture, a difference over $1.00, a second delivery of the same object, and a second different object.

### 7. Full month on the local stack

Run this only after step 3 has passed for the current `OPENAI_MODEL`.

Seed the local `PhoneNames` fixture. Copy a sample PDF into the local inbox and let `python -m fairline.local watch` handle it. Read `outbox/`. Decide with `python -m fairline.local decide`.

Check, in order:

1. Copy `samples/SummaryBillOct2025.pdf` into `inbox/`. The primary proposal file in `outbox/` matches `samples/expected.md`. Local DynamoDB has `Status_Oct2025` = `pending`. It has no `Summary_Oct2025`. `outbox/` has no participant message.
2. Deny October. The pending PDF is gone. `Status_Oct2025` is `denied`. There is no `Summary_Oct2025`. Copying the October file in again writes one already-handled warning.
3. Copy `samples/SummaryBillNov2025.pdf` into `inbox/`, then approve it. `Summary_Nov2025` and 11 `Details_Nov2025_` items exist. The PDF is at `approved/Nov2025/bill.pdf`. `outbox/` has one participant file per person, and each file contains only that person's split. Running approve again does not write another round.
4. Copy a non-PDF, and a copy of a sample whose totals cannot match, into `inbox/`. Each writes one warning and leaves no `Summary_` item.
5. Copy `samples/SummaryBillDec2025.pdf` into `inbox/` and approve it. The totals match the December section of `samples/expected.md`, including $20.39 for (971) 340-5485.

## Deploy

Deploy is a later step, after the local month run has passed. It is not part of the test loop.

SAM in `us-west-2` then maps the same handlers to a private bucket, an inbox notification, and an HTTP API. The deployed Lambdas read `OPENAI_API_KEY` from Secrets Manager `fairline/openai` and the token secret from `fairline/approval-token`. Locally those values stay in the environment. SES replaces `MAIL_OUTBOX` only on that deploy. The real `PhoneNames` rows, with real emails and one primary, are seeded at that time.

## Not in this plan

- Signing in to T-Mobile, or storing that password.
- Recording payments. `add-payment.py` and the existing `Payments` items stay unused.
- A page for editing `PhoneNames`.
- A reminder before the 7-weekday deadline.
- A second proposal, or a correction, after a month is approved or denied.
