# Design: Fairline

Fairline waits for a bill PDF in S3. When a new file appears, it splits the bill and emails the primary. Approved months are kept. Denied and failed months are not sent to anyone else.

The primary downloads the PDF from T-Mobile and uploads it. Fairline does not sign in to T-Mobile.

This design follows `intent.md`. It names the AWS pieces and the behavior. It does not list build tasks.

## Decisions

- Region is `us-west-2`. Times are America/Los_Angeles.
- The primary uploads one PDF to `inbox/` in the Fairline bucket. The file is named `SummaryBill{month}.pdf`, for example `SummaryBillOct2025.pdf`. The month key is the `{month}` token, `Oct2025`, which is the key `existing/dynamodb/uploadbill.py` already uses.
- A new object in `inbox/` starts the run. S3 sends the event. There is no schedule and no sign-in.
- One run per bill month. A second object for a month that already has a marker does not create another proposal.
- OpenAI reads the PDF and divides the bill. The request includes the phone map and the split rules. The app checks that division. It does not classify charges or divide the pool itself.
- The primary approves or denies by a button on a page opened from the proposal email. The email link itself changes nothing, so a mail scanner cannot approve the bill.
- The button works through the end of the 7th weekday after the proposal is sent, at 23:59 Pacific. Saturday and Sunday are not counted. US holidays are counted.
- The kept bill on approval is the PDF in S3 and the `Summary_{month}` and `Details_{month}_{phone}` items that `uploadbill.py` already writes to `TMobile`. A month marker is written when the proposal goes out, including when the primary later denies it, so the same month cannot be proposed again. The existing script writes those bill items as soon as the totals match. Fairline writes them only after approval.
- Amazon SES sends every email.
- There is no participant website and no payment.

## Monthly run

```
Primary uploads a PDF to s3://<bucket>/inbox/
        |
        v
S3 event invokes the proposal Lambda
        |
        +-- this month already has a marker
        |       same object delivered again --> stop, no second email
        |       a different object --> warning email, delete that object, stop
        |
        +-- file is not a readable bill, or the people map is unusable
        |       delete the uploaded file
        |       write month marker: failed
        |       warning email to the primary
        |       stop
        |
        +-- PDF accepted
                move it to pending/{month}/bill.pdf
                OpenAI divides the bill
                check the division in code
                |
                +-- a person is missing, shares are unequal, or the total is off by more than $1.00
                |       delete the pending PDF
                |       write month marker: failed
                |       warning email to the primary
                |       stop
                |
                +-- checks pass
                        keep the pending PDF until the decision
                        write month marker: pending, with the breakdown
                        email the proposal to the primary
```

The proposal Lambda does that whole path. A separate endpoint handles only approve and deny.

The people map is unusable when it is empty, has more than 12 people, or has no primary. That fails the same way as an unreadable bill.

The event notification is limited to the `inbox/` prefix. Moving the file to `pending/` or `approved/` does not start another run.

The Lambda writes the month marker before calling OpenAI. A second delivery of the same S3 event sees the marker and stops.

## Approval

The proposal email contains two links, Approve and Deny. Each link opens a page with one button. The button submits the decision. A signed token ties the button to that month and that action. The token secret lives in Secrets Manager. The token expires at the deadline above.

The endpoint accepts the decision only when the month marker is `pending` and the token is still valid.

Approve:

1. Set the marker to `approved`.
2. Copy the PDF to the durable S3 location.
3. Write the `Summary_{month}` item and one `Details_{month}_{phone}` item per person, in the shape `uploadbill.py` already uses.
4. Delete the pending PDF.
5. Email each person, including the primary, their own split.

Deny:

1. Set the marker to `denied` and drop the stored breakdown from that marker.
2. Delete the pending PDF.
3. Write no split items.
4. Email nobody else.

The first valid decision wins. A second click shows the decision already recorded and does not send email again. An approve after a deny, or a deny after an approve, is refused. An expired token is refused. The month is not proposed again in any of these cases.

This version sends no reminder. The primary answers within 7 business days.

If a participant email fails during approval, the action tries that address once more immediately. The month stays approved. The primary then receives one notice listing any address that still failed. There is no later resend.

## Split

Phone numbers are matched on their last 10 digits. The people map supplies the name and email.

OpenAI is given three things: the PDF, the people map, and the split rules from `intent.md`. It reads the charges from the PDF and returns the divided bill:

- Bill total
- Shared pool by category: base, taxes, surcharges, discounts and credits, device protection, international
- Shared pool total, and the one equal share
- One entry per person in the map, including a person with no personal charges: phone, equipment total, services total, one-time total, the lines behind those totals, shared share, and total owed
- NA lines: description, amount, and phone when the PDF printed one

The model follows the same placement rules:

| What the PDF shows | Where OpenAI puts the amount |
| --- | --- |
| Equipment, services, or a one-time charge on a known phone | That person |
| Equipment, services, or a one-time charge with no phone, or a phone that is not in the map | NA |
| Base, taxes, surcharges, discounts, credits, device protection, international | Shared pool, even when printed on one line |
| A charge that fits none of those | NA |

Credits and discounts reduce the shared pool. The share is the pool divided by the number of people in the map, rounded to the nearest cent, half a cent away from zero. Every person receives that same share. A person's total is their equipment, plus services, plus one-time charges, plus their share. A total may be negative when credits make the pool negative.

Code then checks the returned division. It does not move amounts between people.

- Every person in the map appears once.
- Every person's shared share is the same amount.
- The difference is `bill total − (every person's total + NA)`.
- Absolute difference of $1.00 or less: the proposal can be approved, and the proposal email shows the difference.
- A missing person, unequal shares, or a difference greater than $1.00: the month fails as unreadable or over tolerance. The uploaded PDF is not kept.

NA is a bucket, not a person. It takes none of the shared pool and gets no email. Its lines appear on the proposal so the primary can see unmatched dollars.

## Existing code

`existing/dynamodb/` is the current bill pipeline. It is Python, and it talks to one DynamoDB table named `TMobile`.

`docker-compose.yaml` runs DynamoDB Local on port 8000. `create-table.py` creates `TMobile` against that local endpoint. `uploadbill.py` writes to the real AWS table: the local endpoint in that file is commented out. `rund.bat` starts the local container. `cleand.bat` deletes the local database file.

The table has partition key `Name` and sort key `Type`, both strings.

`uploadbill.py` reads page 2 of a `SummaryBill{month}.pdf` with tabula. The month token is the file name with `SummaryBill` and `.pdf` removed, so `SummaryBillOct2025.pdf` is `Oct2025`. It takes the Plans total from the summary's Totals row and divides by `numberOfLines`, which is fixed at 12. It skips the Account row. For each phone row it stores equipment, services, and one-time charges, and sets that person's total to the share plus those three. It rejects the bill when the person totals differ from the bill total by more than $1.00. A passing bill is written immediately, with no approval step.

Fairline keeps that table, those keys, and that $1.00 check. Two things change. The share is the Plans total divided by the people in the phone map, not by a fixed 12. These sample bills have 11 voice lines, and dividing by 12 leaves the person totals more than $1.00 short of the bill. The bill items are written only after the primary approves.

Other scripts on the same table:

| Script | What it stores or reads |
| --- | --- |
| `create-phone-names.py`, `list-phone-names.py` | `Name=PhoneNames`. Sort key `Type` is the person's name. `Phone` is the number, for example `503 111 1111`. |
| `create-primary-users.py`, `list-primary-users.py` | `Name=Users`, `Type=Details`. `Value` is the raw JSON from the users file. `sampleusers.json` shows the shape: a list of primaries, each with users that have `name` and `phone`. |
| `create-roles.py`, `list-roles.py` | `Name=Users`, `Type=Roles`. `Value` is the raw JSON from `userroles.json`. That file is not in this folder. |
| `add-payment.py`, `get-payments.py` | `Name=Payments`. A payment is `Type=Payment_{name}_{id}` with amount, date, method, comment, and id. Applying it to a line is `Type={month}_{number}` with the phone and the payment id. |
| `list-bills.py` | Queries `Name=Bills` and `Type` beginning with `Summary`. |
| `list-bill-details.py` | Queries `Name=Bills` and `Type` beginning with `Details_{month}`. |

This version does not record payments. The payment items stay in the table as they are.

## Records

Everything lives in the existing `TMobile` table. No second table is added.

### Phone map

The map is the existing `PhoneNames` items, plus the `Users` / `Details` JSON. It must be filled before the first upload.

Those items have a name and a phone. They do not have an email. Each `PhoneNames` item gains an `Email` attribute, and exactly one of them has `Primary` set, so the proposal and the warnings have an address. The phone on the bill is matched to `Phone` on the last 10 digits.

### Month marker

Written when a run reaches a result. This is the one-proposal lock. It is not one of the bill items `list-bills.py` reads.

| | |
| --- | --- |
| `Name` | `Bills` |
| `Type` | `Status_{month}`, for example `Status_Oct2025` |

| Status | What is kept |
| --- | --- |
| `pending` | Breakdown, bill total, difference, shared pool, per-person share, NA lines, proposal time, deadline, pending PDF location |
| `approved` | The same breakdown, decision time, durable PDF location |
| `denied` | Status, month, decision time. Breakdown removed. PDF deleted. |
| `failed` | Status, month, failure reason. No breakdown. No PDF. |

Failure reasons: `unreadable`, `over_tolerance`, `people_map`.

### Bill items

Written only by a successful approve. Amounts are strings with two decimal places, as `uploadbill.py` writes them. The phone is the number as printed on the summary, for example `(503) 333-8192`.

Summary, one per month:

| Field | Example |
| --- | --- |
| `Name` | `Bills` |
| `Type` | `Summary_Oct2025` |
| `Total` | `398.98` |
| `PerLine` | `21.89` |

One detail item per person. `PlanAmount` is that person's equal share of Plans. `Total` is the share plus equipment, services, and one-time charges.

| Field | Example |
| --- | --- |
| `Name` | `Bills` |
| `Type` | `Details_Oct2025_(503) 333-8192` |
| `Number` | `(503) 333-8192` |
| `PlanAmount` | `21.89` |
| `Equipment` | `25.00` |
| `Services` | `0.00` |
| `OneTimeCharge` | `0.54` |
| `Total` | `47.43` |

NA stays on the month marker so the primary can see it. It is not a `Details` item, and `list-bill-details.py` does not return it.

### Bill PDF

One private S3 bucket. Public access blocked. Objects encrypted.

| Location | When it exists |
| --- | --- |
| `inbox/` | Where the primary uploads the PDF. A new object here starts a run. The proposal Lambda moves it out. |
| `pending/{month}/bill.pdf` | From a successful parse until approve or deny. `{month}` is `Oct2025` for `SummaryBillOct2025.pdf`. |
| `approved/{month}/bill.pdf` | After approve, this is the kept bill |

A pending object left behind is deleted by a lifecycle rule after 30 days. Approve and deny delete it themselves first.

Participant emails do not include the PDF.

## Emails

SES sender is an address the primary controls. The account is out of the SES sandbox so every participant can be mailed.

Proposal, to the primary only:

- Run month, bill total, and the difference
- Shared pool by category, the pool total, and one person's share
- One row per person: name, phone, equipment, services, one-time, share, total
- NA lines
- Approve and Deny links, and the deadline

Participant split, after approve, one email per person including the primary:

- Run month and their name
- Their equipment, services, and one-time lines
- Their shared share as one amount
- Their total

Warning, to the primary only:

- The failure reason, or that this month was already handled
- For `over_tolerance`, the difference, then the same per-line split as the proposal: each phone's equipment, services, one-time, share, and total, with that phone's charge lines listed under the row
- For any other parsed bill that fails the check, including `unreadable`, that same per-line split. A blank phone is named `a line has no phone number` and shown as `(no phone)`
- A statement that this month stops and will not be proposed again

No warning contains the OpenAI key or an approval link.

## AWS pieces

| Piece | Role |
| --- | --- |
| S3 | Inbox, pending PDF, and the kept bill. Object-created events on `inbox/` start a run. |
| Lambda | Proposal function: parse, split, write the month, send the proposal or the warning |
| API Gateway + Lambda | The approve and deny pages |
| DynamoDB | Existing table `TMobile`. Partition key `Name`, sort key `Type`. |
| Secrets Manager | OpenAI API key, approval-token secret |
| SES | Proposal, warning, and participant mail |
| CloudWatch Logs | Run result, month, status, difference. Secrets are not logged. |

The proposal Lambda can read the OpenAI secret, read and write the bucket and `TMobile`, and send SES. The decision Lambda can read the token secret, read and write `TMobile`, copy and delete the PDF, and send SES.

The OpenAI model name is configuration, not code, so it can change without a new design. The key is in Secrets Manager.

## Sample bills

`samples/SummaryBillOct2025.pdf`, `samples/SummaryBillNov2025.pdf`, and `samples/SummaryBillDec2025.pdf` are the test of OpenAI's division, run locally with the phone map and the split rules, before the inbox notification is turned on. `samples/expected.md` is the expected result for each file. A run that differs from that file fails the check.

The inbox notification stays disabled until those samples pass.

How these bills are read:

- The amounts are the "THIS BILL SUMMARY" table. It has an Account row and one row per phone, with Plans, Equipment, Services, One-time charges, and Total.
- The Plans column already includes that row's plan charge and its taxes and fees. The whole column, including Account, is the shared pool.
- Equipment, Services, and One-time stay on that phone. Those figures are already net of device promotions and already include tax on that charge.
- The tax breakdown later in the PDF, and usage details marked for information only, repeat amounts already in the summary. They are not added again.
- The Account row is not a person and does not get an email.
- Two voice lines are "Included" in the account plan, so their own plan charge is $0 before taxes. They still receive an equal share of the pool.
- These three bills are issued on the 24th. Each has 11 voice lines. December marks (971) 340-5485 removed and shows $0 on that row. The expected split still gives that number a share, because the map treats every listed person as active.

## Left for the plan

- Repository layout, languages, and the exact commands
- SES identity verification and leaving the sandbox
- Creating the bucket, the `inbox/` event, and secrets. `TMobile` already exists.
- Seeding `PhoneNames` with the 11 voice lines on these bills, including each person's email and the one primary
