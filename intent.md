# Intent: Fairline

Fairline takes the monthly T-Mobile bill for one shared account and tells each person what they owe. The primary account holder reviews the split before anything is stored or sent to the other people.

## One sentence

Each month, the primary account holder of a shared T-Mobile account (up to 12 people) receives a split of that month's bill — an equal share of the shared charges, plus that person's equipment, services, and one-time charges — and, after they approve it, each person is emailed what they owe and the month is saved.

## Problem

- Who has this problem: One primary account holder and up to 12 people on a single T-Mobile account. The primary is the one who can see the bill.
- What they do today: On the 5th of each month a bill PDF appears in the T-Mobile account. The primary downloads it and works out, by hand, which charges everyone shares and which belong to each person, then tells each person what they owe.
- Why that fails: The same breakdown has to be redone every month. The bill is detailed, so shared charges and personal charges are easy to mix up, and everyone waits on that manual pass.
- Why now: The bill has a stable format, sample PDFs are available to check a parse against, and the primary wants the path from PDF to an approved split to run without redoing the arithmetic.

## Users

- Primary account holder: The person on the T-Mobile account who reviews the proposed split and approves or denies it within 7 business days. They receive the proposal before anyone else is notified. They are also a participant.
- Participants: The people on the account, up to 12, including the primary. Each is identified by a phone number. Each has an email address. Each is emailed their own split only after the primary approves.
- Out of scope: Other carriers, accounts with more than 12 people, and anyone who is not on this account.

## Split rules

OpenAI reads the PDF and divides the bill. It is given the phone map and the rules below. The PDF holds the charges. The app checks the division. It does not divide the bill itself.

People are matched by phone number, using a map from phone number to name. Everyone in that map is treated as active.

Personal charges stay with the phone number they appear on:

- Equipment
- Services
- One-time charges

The amounts come from the bill summary table: Plans, Equipment, Services, One-time charges, and Total, for the Account row and each phone. Equipment, Services, and One-time on that table already include any tax on those charges, and they already include device promotions. Later pages that break taxes out again, and usage details marked as information only, are not added a second time.

Shared charges are the whole Plans column, including the Account row, the per-line plan amounts, and the taxes and fees inside Plans. That pool is divided equally across the people in the map. On these bills that pool is the base price, taxes, and surcharges. Device protection, discounts, and credits are shared the same way when they appear outside Equipment, Services, and One-time.

An international roaming charge printed in One-time stays with that phone.

A personal charge with no phone number, or a phone number that is not in the map, is placed in a bucket named NA.

- NA is shown on the proposal the primary reviews.
- NA is not a person. It does not take a share of the shared pool, and it is not emailed.
- NA exists so those dollars stay visible and the bill can still be checked.

A person's amount is their equipment, services, and one-time charges, plus their equal share of the shared pool.

The check against the bill is: every person's amount, plus NA, compared with the bill total.

- A difference of $1.00 or less is acceptable, and the primary can approve.
- A difference greater than $1.00 is a failure.

## Outcome

When this works, every month the primary can:

1. Download that month's T-Mobile bill PDF themselves and upload it to S3. Fairline notices the new file and starts the split. Fairline does not sign in to T-Mobile.
2. Receive an email with the proposed split for every person, plus the NA bucket.
3. Approve or deny that split within 7 business days. Approval is available when the difference from the bill total is $1.00 or less.
4. After approval, have three things happen: the uploaded PDF is kept as that month's bill in S3, each person's split is stored in DynamoDB, and each person, including the primary, is emailed their own split. A denial removes the uploaded PDF, stores nothing, and emails no one else.

This version succeeds when:

- On a sample bill, OpenAI's division matches a careful hand reading of that PDF: personal charges on the right phone number, shared charges split equally, and unmatched charges under NA.
- Every person's amount plus NA is within $1.00 of the bill total.
- Participants are not emailed, the uploaded PDF is not kept as that month's bill, and splits are not written to DynamoDB until the primary approves.
- A participant can see how their amount was built: their equipment, services, and one-time charges, their share of the shared pool, and the total they owe.

## When a month stops

These cases send one warning email to the primary and then stop for that month. There is no further attempt, no approval, the uploaded PDF is not kept, no DynamoDB write of splits, and no participant email:

- The uploaded file cannot be read as a bill.
- The split differs from the bill total by more than $1.00.

An unmatched phone number or charge does not stop the month. It is filed under NA.

The month is proposed once. The primary approves or denies that proposal within 7 business days. A denial stores nothing and emails no one else. This version does not generate the same month again.

## Scope of this version

In:

- Notice a bill PDF the primary uploaded to S3, and start the split from that file.
- Parse the PDF and produce the split described above.
- Email the proposed split to the primary account holder.
- After approval: keep the PDF as that month's bill in S3, save each person's split to DynamoDB, and email each person their split.

Out:

- Signing in to T-Mobile, or storing the T-Mobile password.
- Collecting or moving the money. The product tells each person what they owe.
- Any carrier other than T-Mobile.
- More than one T-Mobile account, or more than 12 people.
- Changing the plan, the lines, or anything else inside the T-Mobile account.
- Sending one person the line-item detail of another person's charges. The primary's proposal is the exception: it lists every person and the NA bucket, because that is what they approve.
- Correcting or resending a month after it has been approved and emailed.
- Generating a second proposal for the same month. The primary answers the one proposal within 7 business days.

## Constraints

- The bill PDF is available in the T-Mobile account on the 5th of each month. The primary downloads it and uploads it to the Fairline S3 inbox.
- A new file in that inbox is what starts the month. Fairline does not sign in to T-Mobile.
- Secrets such as the OpenAI API key live in a secret store. They do not go in source code, in this document, or in email.
- An approved bill PDF is kept in AWS S3. Approved per-person splits are stored in AWS DynamoDB.
- OpenAI divides the bill from the PDF. The app accepts that division only after the checks in the split rules pass.
- Sample PDFs are the reference for whether a parse and split are correct.
- The account has at most 12 people.
- The primary approves or denies the proposal within 7 business days.

## Principles

1. The primary's approval is the gate. Uploading the PDF starts the split, and the proposal may be emailed to the primary as soon as the split is ready. The primary approves or denies it within 7 business days. The kept bill, the per-person splits, and participant emails happen only after approval. A denial ends the month and removes the uploaded PDF.
2. The split is acceptable when every person's amount plus NA is within $1.00 of the bill total. A larger gap stops the month.
3. Equipment, services, and one-time charges stay on their phone number. The shared pool is divided equally across the people in the map.
4. A participant email contains that person's split and how it was calculated.
5. An unreadable upload is told only to the primary. The file is not kept, and nothing is sent to participants.

## Assumptions

- There is one T-Mobile account. The people on it are already known, each with a phone number and an email address, in the phone-number-to-name map.
- Everyone in the map is active, and the shared pool is divided by that full count.
- Device protection and international charges are shared even when the bill prints them on a single line.
- The app calculates and records what each person owes. It does not request or take payment.
- A run starts when the primary uploads that month's PDF to S3. That upload is the only proposal for the month.
- The primary always approves or denies within 7 business days.
- An approved month is final. A denied month is not stored and is not sent to participants.
