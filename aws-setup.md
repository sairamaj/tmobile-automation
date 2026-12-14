# AWS setup

## Phone map

The deployed functions read `PhoneNames` from the `TMobile` table in `us-west-2`. They do not read `phones.csv`. `deploy/upload-phones.ps1` writes that file onto the table.

Each row becomes a `PhoneNames` item with `Phone`, `Email`, and `Primary`. The name is the sort key, so names have to be unique. The script needs at least one person, exactly one `Primary`, an email on every row, and a 10-digit phone on every row. A run replaces every existing `PhoneNames` row with the file.

Do not run `python -m fairline.local seed` against AWS. That command is for the local table.

If this shell was used for local testing, drop the local endpoints and the fake keys first. The script stops when `DYNAMODB_ENDPOINT`, `S3_ENDPOINT`, or `AWS_ACCESS_KEY_ID=local` is still set.

```powershell
Remove-Item Env:DYNAMODB_ENDPOINT, Env:S3_ENDPOINT, Env:S3_BUCKET, Env:MAIL_OUTBOX, Env:AWS_ACCESS_KEY_ID, Env:AWS_SECRET_ACCESS_KEY -ErrorAction SilentlyContinue
.\deploy\upload-phones.ps1
```

Optional arguments are `-Region us-west-2`, `-TableName TMobile`, and `-CsvPath` for a file other than `phones.csv`.

Addresses in `phones.csv` are stored as written. Mail to an `@example.com` address is not delivered.
