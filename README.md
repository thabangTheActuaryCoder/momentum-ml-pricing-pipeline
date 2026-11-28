# Group Pricing Pipeline — Excel to AWS + Fabric

A hands-on project that migrates a South African group insurer's Excel-based
pricing process onto AWS, with Microsoft Fabric for reporting and dashboards.
Built for interview preparation (Momentum Corporate ML Engineer role) using
synthetic data.

**Scenario:** Every Friday at 06:00 Johannesburg time, the insurer prices group
policies renewing the following week.  One example policy — Limpopo Mining
Cooperative — has R10 million of cover at an approved rate of R2.40 per R1,000,
giving an expected annual premium of **R24,000**.

---

## Table of Contents

1. [Architecture](#1-architecture)
2. [Start on Your Laptop](#2-start-on-your-laptop)
3. [AWS Build Order](#3-aws-build-order)
4. [Success and Failure Demos](#4-success-and-failure-demos)
5. [What You Own in Production](#5-what-you-own-in-production)
6. [Real-Time Extension](#6-real-time-extension)
7. [Fabric Reporting Layer](#7-fabric-reporting-layer)
8. [Interview Answer](#8-interview-answer)

---

## 1. Architecture

### Batch Pipeline (weekly Friday run)

```
 ┌──────────────────┐
 │  EventBridge      │
 │  Scheduler        │──── triggers (Fri 06:00 SAST) ────┐
 │  (cron schedule)  │                                     │
 └──────────────────┘                                     ▼
                                                ┌──────────────────┐
                                                │  Step Functions   │
                                                │  Orchestrator     │
                                                └────────┬─────────┘
                                                         │ starts job
                                                         ▼
 ┌────────────────────────┐              ┌──────────────────────────┐
 │  S3 Bucket              │◄── reads ───│  AWS Glue Python Shell   │
 │  input/                 │             │  glue_job.py + pricing.py│
 │   ├─ policies/          │             └──────────┬───────────────┘
 │   └─ rates/             │                        │
 └────────────────────────┘                        │ writes
                                                    ▼
 ┌────────────────────────┐              ┌──────────────────────────┐
 │  S3 Bucket              │              │  S3 Bucket               │
 │  output/prices/         │              │  output/errors/          │
 │  (published report)     │              │  (failed policies)       │
 └────────┬───────────────┘              └──────────────────────────┘
          │
          │ Step Functions reads manifest
          ▼
 ┌──────────────────┐         ┌──────────────────┐
 │  SNS Topic        │── email │  Underwriter      │
 │  pricing-alerts   │────────►│  (reviews report) │
 └──────────────────┘         └──────────────────┘

                        ┌─── Microsoft Fabric (Fri 07:00 SAST) ───┐
                        │                                          │
 S3 output/prices/ ────►│  Data Pipeline ──► Lakehouse ──► Power BI│──► Actuary
 S3 output/errors/  ────►│  (Copy + Spark)   (Delta)    (Direct   │    Management
 S3 output/manifests/ ──►│                               Lake)    │
                        └──────────────────────────────────────────┘
```

**Data flow (solid arrows):** EventBridge triggers Step Functions → Step
Functions starts the Glue job → Glue reads policies and rates from S3 →
Glue writes priced output and errors to separate S3 keys → Step Functions
reads the manifest to decide the alert path → SNS emails the underwriter.
One hour later, a Fabric Data Pipeline copies the S3 output into the
Lakehouse as Delta tables, which Power BI reads via Direct Lake.

**Failure path:** If the Glue job crashes, Step Functions catches the error
and sends an alert via SNS.  If pricing succeeds but some policies have
missing rates, those errors are written to `output/errors/` and kept out of
the published report.  The alert email lists the failed policy IDs.  The
Fabric pipeline still runs — the dashboard shows the error count tile in red.

### Where to find each piece

| Component          | What it does                        | Doc |
|--------------------|-------------------------------------|-----|
| EventBridge Scheduler | Fires every Friday at 06:00 SAST | [EventBridge Scheduler](https://docs.aws.amazon.com/scheduler/latest/UserGuide/what-is-scheduler.html) |
| Step Functions     | Orchestrates Glue → check → alert   | [Step Functions](https://docs.aws.amazon.com/step-functions/latest/dg/welcome.html) |
| AWS Glue           | Runs the Python pricing script      | [Glue Python Shell](https://docs.aws.amazon.com/glue/latest/dg/add-job-python.html) |
| S3                 | Stores inputs, outputs, manifests   | [S3 User Guide](https://docs.aws.amazon.com/AmazonS3/latest/userguide/Welcome.html) |
| SNS                | Sends email alerts                  | [SNS Developer Guide](https://docs.aws.amazon.com/sns/latest/dg/welcome.html) |
| Fabric Lakehouse   | Stores Delta tables for analytics   | [Lakehouse overview](https://learn.microsoft.com/en-us/fabric/data-engineering/lakehouse-overview) |
| Fabric Data Pipeline | Copies S3 → Lakehouse weekly     | [Data Pipeline](https://learn.microsoft.com/en-us/fabric/data-factory/activity-overview) |
| Power BI (Direct Lake) | Dashboard for actuaries / mgmt | [Direct Lake](https://learn.microsoft.com/en-us/power-bi/enterprise/directlake-overview) |

> To generate PNG diagrams: `pip install diagrams && python architecture/diagrams.py`

---

## 2. Start on Your Laptop

### 2.1 The Excel formula

The actuary's workbook computes premiums with:

```
=ROUND((cover_amount / 1000) * rate_per_thousand, 2)
```

For GRP-2025-0012: `=ROUND((10000000 / 1000) * 2.40, 2)` = **R24,000.00**

See [`excel/pricing_formula.md`](excel/pricing_formula.md) for the full
workbook layout and its limitations.

### 2.2 The data files

**`data/policies.csv`** — five synthetic group policies renewing on 2025-02-07:

| policy_id     | group_name                      | cover_amount | industry | scheme   |
|---------------|---------------------------------|--------------|----------|----------|
| GRP-2025-0012 | Limpopo Mining Cooperative      | 10,000,000   | B05      | employer |
| GRP-2025-0045 | Cape Winelands Agricultural Trust | 5,000,000  | A01      | voluntary|
| GRP-2025-0078 | Gauteng Teachers Mutual         | 2,500,000    | P85      | employer |
| GRP-2025-0091 | Durban Port Workers Fund        | 15,000,000   | H52      | employer |
| GRP-2025-0103 | Free State Retail Union         | 750,000      | G47      | voluntary|

**`data/rate_table.csv`** — effective-dated rates (approved by the actuary):

| industry | scheme   | rate | effective_from | effective_to | version |
|----------|----------|------|----------------|--------------|---------|
| B05      | employer | 2.40 | 2024-01-01     | 2025-06-30   | v2024.1 |
| B05      | employer | 2.55 | 2025-07-01     | 9999-12-31   | v2025.1 |

The rate table uses effective date windows.  The Python code filters by
renewal date, eliminating the Excel problem of manually filtering the sheet.

### 2.3 The Python pricing function

```python
# src/pricing.py — core formula
def calculate_premium(cover_amount: int, rate_per_thousand: Decimal) -> Decimal:
    raw = (Decimal(cover_amount) / Decimal(1000)) * rate_per_thousand
    return raw.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
```

Key design decisions:
- **`Decimal` arithmetic** avoids floating-point drift (R24,000.00, not 23999.999...).
- **`ROUND_HALF_UP`** matches Excel's `ROUND()` function.
- **Effective-date lookup** replaces the manual VLOOKUP filter.
- **Same module** is used by tests, Glue and Lambda — no logic duplication.

### 2.4 Run the tests

```bash
cd momentum-ml-pricing-pipeline
pip install pytest
pytest tests/ -v
```

Expected output:

```
tests/test_pricing.py::TestExcelReproduction::test_premium_formula        PASSED
tests/test_pricing.py::TestExcelReproduction::test_rate_lookup_before_change PASSED
tests/test_pricing.py::TestExcelReproduction::test_full_pricing_gives_24000 PASSED
tests/test_pricing.py::TestRateChange::test_new_rate_on_effective_date    PASSED
tests/test_pricing.py::TestRateChange::test_old_rate_day_before           PASSED
tests/test_pricing.py::TestRateChange::test_premium_at_new_rate           PASSED
tests/test_pricing.py::TestMissingRate::test_lookup_raises                PASSED
tests/test_pricing.py::TestMissingRate::test_price_policy_captures_error  PASSED
tests/test_pricing.py::TestBatchPricing::test_all_five_policies_priced    PASSED
tests/test_pricing.py::TestBatchPricing::test_known_premiums              PASSED
tests/test_pricing.py::TestRounding::test_fractional_premium_rounds_correctly PASSED
tests/test_pricing.py::TestRounding::test_half_cent_rounds_up             PASSED

12 passed
```

**What you verified:**
- R24,000 matches the Excel result exactly (test 1–3).
- A renewal on 2025-07-01 picks up the new R2.55 rate → R25,500 (test 4–6).
- A missing rate produces a captured error, not a crash (test 7–8).
- All five sample policies price correctly (test 9–10).
- Banker's rounding matches Excel's ROUND() (test 11–12).

---

## 3. AWS Build Order

### 3.1 Create the S3 bucket

**Open:** AWS Console → S3 → Create bucket

| Setting            | Value                       |
|--------------------|-----------------------------|
| Bucket name        | `momentum-group-pricing`    |
| Region             | `af-south-1` (Cape Town)    |
| Block public access| All checked (default)       |
| Versioning         | Enabled                     |

**Why versioning:** Every rate table and policy file version is preserved.
Six months later you can retrieve the exact inputs used for any run.

**Upload the data files:**

```bash
aws s3 cp data/policies.csv s3://momentum-group-pricing/input/policies/renewals_next_week.csv
aws s3 cp data/rate_table.csv s3://momentum-group-pricing/input/rates/rate_table.csv
```

**How you know it worked:**

```bash
aws s3 ls s3://momentum-group-pricing/input/ --recursive
# 2025-01-31 08:00:00        345 input/policies/renewals_next_week.csv
# 2025-01-31 08:00:01        512 input/rates/rate_table.csv
```

> AWS doc: [Creating a bucket](https://docs.aws.amazon.com/AmazonS3/latest/userguide/create-bucket-overview.html)

### 3.2 Create the IAM role for Glue

**Open:** AWS Console → IAM → Roles → Create role

| Setting        | Value                                            |
|----------------|--------------------------------------------------|
| Trusted entity | AWS service → Glue                               |
| Role name      | `glue-pricing-job-role`                          |

**Attach policies:**
1. AWS managed: `AWSGlueServiceRole` (required for Glue to run).
2. Inline policy: paste the contents of [`infra/iam_policy.json`](infra/iam_policy.json)
   (the `GlueJobS3Access` and `GlueJobCloudWatchLogs` statements).

**Principle of least privilege:** The role can only read/write the
`momentum-group-pricing` bucket and write to the Glue log group.  It
cannot access other buckets, delete objects, or assume other roles.

> AWS doc: [IAM roles for Glue](https://docs.aws.amazon.com/glue/latest/dg/create-an-iam-role.html)

### 3.3 Package and upload the Glue job

```bash
# From the project root
bash scripts/package_glue.sh

# Upload to S3
aws s3 cp dist/glue_job.py s3://momentum-group-pricing/scripts/glue_job.py
aws s3 cp dist/pricing.py  s3://momentum-group-pricing/scripts/pricing.py
```

### 3.4 Create the Glue job

**Open:** AWS Console → AWS Glue → Jobs → Create job → Python Shell

| Setting              | Value                                                    |
|----------------------|----------------------------------------------------------|
| Name                 | `group-pricing-job`                                      |
| IAM role             | `glue-pricing-job-role`                                  |
| Type                 | Python Shell                                             |
| Python version       | 3.9                                                      |
| Script location      | `s3://momentum-group-pricing/scripts/glue_job.py`        |
| Extra Python files   | `s3://momentum-group-pricing/scripts/pricing.py`         |
| Max capacity         | 0.0625 DPU (minimum — this is a lightweight CSV job)     |
| Max retries          | 0 (Step Functions handles retries)                       |
| Timeout              | 10 minutes                                               |

**Run it manually to verify:**

```bash
aws glue start-job-run \
  --job-name group-pricing-job \
  --arguments '{
    "--BUCKET": "momentum-group-pricing",
    "--POLICIES_KEY": "input/policies/renewals_next_week.csv",
    "--RATES_KEY": "input/rates/rate_table.csv",
    "--RUN_DATE": "2025-01-31"
  }'
```

**How you know it worked:**

```bash
# Check the job status
aws glue get-job-runs --job-name group-pricing-job --max-results 1

# Check the output
aws s3 cp s3://momentum-group-pricing/output/prices/run_date=2025-01-31/prices.csv -
```

You should see the five priced policies, including GRP-2025-0012 at R24,000.00.

> AWS doc: [Adding a Python Shell job](https://docs.aws.amazon.com/glue/latest/dg/add-job-python.html)

### 3.5 Create the SNS topic

**Open:** AWS Console → SNS → Create topic

| Setting  | Value              |
|----------|--------------------|
| Type     | Standard           |
| Name     | `pricing-alerts`   |

Create a subscription:

| Setting  | Value                              |
|----------|------------------------------------|
| Protocol | Email                              |
| Endpoint | `underwriter@momentum.co.za`       |

Confirm the subscription from the email.

> AWS doc: [Creating an SNS topic](https://docs.aws.amazon.com/sns/latest/dg/sns-create-topic.html)

### 3.6 Create the Step Functions state machine

**Open:** AWS Console → Step Functions → Create state machine → Write workflow in code

Paste the contents of [`infra/step_function.json`](infra/step_function.json).

| Setting          | Value                              |
|------------------|------------------------------------|
| Name             | `group-pricing-pipeline`           |
| Type             | Standard                           |
| IAM role         | Create new (or use custom with the policies from `infra/iam_policy.json`) |

The state machine does:
1. **RunGluePricingJob** — starts the Glue job and waits (`.sync`).
2. **ReadManifest** — reads the manifest JSON from S3.
3. **CheckForErrors** — if `error_count > 0`, branches to alert path.
4. **NotifySuccess / AlertPricingErrors** — sends the appropriate SNS email.
5. **AlertGlueFailure** — catches any Glue crash and alerts immediately.

**Test it manually:**

```bash
aws stepfunctions start-execution \
  --state-machine-arn arn:aws:states:af-south-1:123456789012:stateMachine:group-pricing-pipeline \
  --input '{
    "bucket": "momentum-group-pricing",
    "policies_key": "input/policies/renewals_next_week.csv",
    "rates_key": "input/rates/rate_table.csv",
    "run_date": "2025-01-31"
  }'
```

**How you know it worked:** Open the execution in the console.  Every state
should be green.  The underwriter receives a "Pricing complete — 5 policies
priced" email.

> AWS doc: [Step Functions developer guide](https://docs.aws.amazon.com/step-functions/latest/dg/welcome.html)

### 3.7 Schedule with EventBridge

**Open:** AWS Console → EventBridge → Schedules → Create schedule

| Setting              | Value                                              |
|----------------------|----------------------------------------------------|
| Name                 | `weekly-pricing-schedule`                          |
| Schedule expression  | `cron(0 4 ? * FRI *)`                              |
| Timezone             | `Africa/Johannesburg`                              |
| Flexible time window | Off                                                |
| Target               | Step Functions → `group-pricing-pipeline`          |
| Input                | (see `infra/eventbridge_schedule.json`)             |

**Why `cron(0 4 ? * FRI *)`:** EventBridge Scheduler supports IANA timezones.
Setting the timezone to `Africa/Johannesburg` means the cron fires at 06:00
SAST (04:00 UTC during standard time).  Since South Africa does not observe
daylight saving, this is stable year-round.

> AWS doc: [EventBridge Scheduler](https://docs.aws.amazon.com/scheduler/latest/UserGuide/schedule-types.html#cron-based)

---

## 4. Success and Failure Demos

### 4.1 Successful run — follow one policy

Take GRP-2025-0012 (Limpopo Mining Cooperative) through the pipeline:

1. **Input:** The policy row in `policies.csv` has `cover_amount=10000000`,
   `industry_code=B05`, `scheme_type=employer`, `renewal_date=2025-02-07`.

2. **Rate lookup:** `pricing.py` finds the B05/employer rate where
   `2024-01-01 ≤ 2025-02-07 ≤ 2025-06-30` → R2.40, version v2024.1.

3. **Calculation:** `(10,000,000 / 1,000) × 2.40 = R24,000.00`.

4. **Output row** in `output/prices/run_date=2025-01-31/prices.csv`:

```
policy_id,group_name,cover_amount,rate_per_thousand,annual_premium,renewal_date,rate_version,priced_at,status
GRP-2025-0012,Limpopo Mining Cooperative,10000000,2.40,24000.00,2025-02-07,v2024.1,2025-01-31T06:00:00Z,OK
```

5. **Manifest** shows `ok_count: 5, error_count: 0`.
6. **Email:** "Pricing complete — 5 policies priced".

### 4.2 Failure — missing rate

Now remove the H52 employer rate from the rate table (simulating a rate
that expired and was not renewed):

```bash
# Upload a modified rate table missing H52
grep -v "H52" data/rate_table.csv > /tmp/rate_table_missing.csv
aws s3 cp /tmp/rate_table_missing.csv s3://momentum-group-pricing/input/rates/rate_table.csv
```

Rerun the Step Functions execution.

**What happens:**

1. Glue prices 4 of 5 policies successfully.
2. GRP-2025-0091 (Durban Port Workers Fund) hits `RateNotFoundError`.
3. `price_policy` catches the error — no crash.
4. The error result goes to `output/errors/run_date=2025-01-31/errors.json`:

```json
[
  {
    "policy_id": "GRP-2025-0091",
    "group_name": "Durban Port Workers Fund",
    "cover_amount": 15000000,
    "rate_per_thousand": "0",
    "annual_premium": "0",
    "renewal_date": "2025-02-07",
    "rate_version": "MISSING",
    "priced_at": "2025-01-31T06:01:23Z",
    "status": "ERROR",
    "error_message": "No approved rate for industry=H52, scheme=employer on 2025-02-07"
  }
]
```

5. The published `prices.csv` contains only the 4 OK policies — the
   underwriter never sees an incomplete price.
6. Manifest: `ok_count: 4, error_count: 1, error_policy_ids: ["GRP-2025-0091"]`.
7. Step Functions branches to `AlertPricingErrors`.
8. **Email:** "PRICING ERRORS — action required" with the failed policy ID.

### 4.3 Recovery — fix and rerun without duplicates

The team adds the correct H52 rate back to the rate table.  You rerun the
Step Functions execution with the same `run_date=2025-01-31`.

**Why no duplicates:** Output is partitioned by `run_date`.  Rerunning
overwrites the same S3 key (`output/prices/run_date=2025-01-31/prices.csv`),
so the report is replaced, not appended.  S3 versioning preserves the
previous version if needed for audit.

After the rerun, the report has all 5 policies and the email says
"Pricing complete — 5 policies priced".

---

## 5. What You Own in Production

### RACI for the pricing pipeline

| Task                        | ML Engineer (you) | Actuary | Data Engineer | IT / Cloud |
|-----------------------------|:--:|:--:|:--:|:--:|
| Approve rate table changes  |    | **R** |    |    |
| Upload rate table to S3     | C  | **R** | A  |    |
| Maintain pricing.py logic   | **R** | C  |    |    |
| Package and deploy Glue job | **R** |    | C  | I  |
| Maintain S3/IAM/networking  | C  |    |    | **R** |
| Monitor Friday run          | **R** |    |    |    |
| Investigate pricing errors  | **R** | C  |    |    |
| Reconcile against Excel     | **R** | **A** |    |    |
| Sign off on prices          |    | **R** |    |    |
| Maintain Fabric pipeline    | **R** |    | C  | I  |
| Build / update Power BI     | **R** | C  |    |    |

R = Responsible, A = Accountable, C = Consulted, I = Informed.

### 5.1 Reconcile against Excel

Before the first production run, you run both systems in parallel:

```bash
# 1. The actuary runs the Excel workbook and exports the results:
#    File → Save As → excel_output.csv

# 2. You run the reconciliation script:
python scripts/reconcile.py data/policies.csv data/rate_table.csv excel_output.csv
```

Expected output:

```
Policy ID            Python          Excel   Match
------------------------------------------------------------
GRP-2025-0012         24000.00     24000.00    YES
GRP-2025-0045         15500.00     15500.00    YES
GRP-2025-0078          4500.00      4500.00    YES
GRP-2025-0091         43500.00     43500.00    YES
GRP-2025-0103          1650.00      1650.00    YES
------------------------------------------------------------
Total: 5 policies, 0 mismatches

All premiums match. Ready for actuarial sign-off.
```

### 5.2 Actuarial sign-off process

1. Run reconciliation on 2–3 weeks of historical renewals.
2. Present the reconciliation report to the actuary.
3. The actuary signs off that the Python engine reproduces Excel exactly.
4. Document the sign-off in the deployment ticket (Jira/ServiceNow).

### 5.3 Deploying an approved change

When the actuary approves a new rate (e.g. B05 employer goes from R2.40 to
R2.55 on 2025-07-01):

1. Add the new row to `data/rate_table.csv` with the correct effective dates.
2. Write a test for the new rate (see `TestRateChange` in the test suite).
3. Run `pytest tests/ -v` — all tests pass.
4. Upload the new rate table: `aws s3 cp data/rate_table.csv s3://...`
5. Git tag the release: `git tag v2025.1-rates && git push --tags`

### 5.4 Reproduce a premium six months later

Everything needed to reproduce any run is preserved:

| Artefact        | Where                                                   |
|-----------------|---------------------------------------------------------|
| Input policies  | S3 versioned: `input/policies/` (retrieve any version)  |
| Rate table      | S3 versioned: `input/rates/` + git tag                  |
| Code version    | Git tag (e.g. `v2025.1-rates`)                          |
| Output          | S3: `output/prices/run_date=YYYY-MM-DD/`                |
| Run manifest    | S3: `output/manifests/run_date=YYYY-MM-DD/`             |
| Step Functions  | Execution history (retained 90 days by default)         |
| Glue logs       | CloudWatch Logs                                         |

To reproduce:

```bash
# 1. Retrieve the exact inputs
aws s3api get-object --bucket momentum-group-pricing \
  --key input/rates/rate_table.csv \
  --version-id <version-id-from-manifest> \
  /tmp/rate_table_at_run.csv

# 2. Check out the code version
git checkout v2025.1-rates

# 3. Run locally
python -c "
from src.pricing import *
from datetime import date
rates = load_rates_from_csv('/tmp/rate_table_at_run.csv')
rate = lookup_rate(rates, 'B05', 'employer', date(2025, 2, 7))
print(calculate_premium(10_000_000, rate.rate_per_thousand))
"
# Output: 24000.00
```

---

## 6. Real-Time Extension

### When a broker needs an immediate quote

The weekly batch handles scheduled renewals.  But if a broker phones on a
Tuesday asking "What would a R10M mining policy cost?", the underwriter
needs an answer now.

### Architecture

```
 ┌─────────┐    POST /quote     ┌──────────────┐     invoke     ┌─────────────┐
 │  Broker  │──────────────────►│  API Gateway  │──────────────►│   Lambda     │
 │  (app)   │◄──────────────────│  /quote       │◄──────────────│  pricing.py  │
 └─────────┘   JSON response    └──────────────┘    200 + JSON  └──────┬──────┘
                                                                       │ reads
                                                                       ▼
                                                                ┌──────────────┐
                                                                │  S3           │
                                                                │  rate_table   │
                                                                └──────────────┘
```

### The Lambda function

`src/lambda_handler.py` reuses `pricing.py` — the exact same `calculate_premium`
and `lookup_rate` functions.  The rate table is cached in memory for 5 minutes
so repeated calls do not re-read S3.

**Example request:**

```bash
curl -X POST https://abc123.execute-api.af-south-1.amazonaws.com/prod/quote \
  -H "Content-Type: application/json" \
  -d '{
    "policy_id": "QUOTE-20250207-001",
    "group_name": "Ad-hoc Broker Quote",
    "industry_code": "B05",
    "scheme_type": "employer",
    "cover_amount": 10000000,
    "lives_covered": 342,
    "renewal_date": "2025-02-07"
  }'
```

**Response:**

```json
{
  "policy_id": "QUOTE-20250207-001",
  "group_name": "Ad-hoc Broker Quote",
  "cover_amount": 10000000,
  "rate_per_thousand": "2.40",
  "annual_premium": "24000.00",
  "renewal_date": "2025-02-07",
  "rate_version": "v2024.1",
  "priced_at": "2025-02-04T14:23:01Z",
  "status": "OK"
}
```

### When the weekly batch alone is sufficient

The Lambda extension is only needed if:
- Brokers need quotes outside the Friday cycle.
- An internal tool needs real-time pricing (e.g. a quoting portal).
- The business wants to price ad-hoc policy changes mid-week.

If all pricing happens on Friday for next-week renewals, the batch alone
is sufficient and the Lambda adds unnecessary cost and operational surface.

### Setting up the Lambda

1. **Package:** Zip `pricing.py` and `lambda_handler.py` together.
2. **Create function:** AWS Console → Lambda → Create function.
   - Runtime: Python 3.9
   - Handler: `lambda_handler.handler`
   - Environment variables: `BUCKET`, `RATES_KEY`
   - IAM role: needs `s3:GetObject` on the rates key (see `infra/iam_policy.json`).
3. **API Gateway:** Create a REST API with a `POST /quote` resource,
   integrated with the Lambda (proxy integration).
4. **Test** via the console test event or `curl`.

> AWS doc: [Lambda getting started](https://docs.aws.amazon.com/lambda/latest/dg/getting-started.html)
> AWS doc: [API Gateway REST API](https://docs.aws.amazon.com/apigateway/latest/developerguide/apigateway-rest-api.html)

---

## 7. Fabric Reporting Layer

AWS handles the pricing computation; Microsoft Fabric handles reporting.
The actuary and management never log into AWS — they open a Power BI
dashboard that reads from the Fabric Lakehouse.

### 7.1 Why Fabric?

| Concern                | AWS answer          | Fabric answer                      |
|------------------------|---------------------|------------------------------------|
| Compute pricing        | Glue + pricing.py   | —                                  |
| Store raw output       | S3 (versioned)      | Lakehouse Files/ (copy from S3)    |
| Curated analytics store| —                   | Lakehouse Delta Tables/            |
| SQL access             | Athena (extra setup) | SQL analytics endpoint (automatic) |
| Dashboards             | QuickSight           | Power BI (already licensed)        |
| Row-level security     | IAM (complex)       | Power BI RLS (familiar to team)    |

Momentum likely already has Microsoft 365 and Power BI licences.  Fabric
adds the Lakehouse and Direct Lake mode without needing a separate data
warehouse.

### 7.2 Architecture — Fabric detail

```
 ┌──────────────────────┐
 │  S3                   │
 │  output/prices/       │──┐
 │  output/errors/       │──┤
 │  output/manifests/    │──┘
 └──────────────────────┘   │
                            │  S3 connector (Copy Activity)
                            ▼
 ┌─── Fabric: Actuarial-Analytics Workspace ─────────────────────────┐
 │                                                                    │
 │  ┌────────────────┐    ┌──────────────────┐    ┌───────────────┐  │
 │  │ Data Pipeline   │───►│ Lakehouse        │───►│ SQL Analytics │  │
 │  │ S3→Lakehouse    │    │ Files/raw/       │    │ Endpoint      │  │
 │  │ (Fri 07:00)     │    │ Tables/prices    │    │ (auto)        │  │
 │  └────────────────┘    │ Tables/errors    │    └───────┬───────┘  │
 │         │               │ Tables/run_summary│           │          │
 │         ▼               └──────────────────┘           ▼          │
 │  ┌────────────────┐                          ┌───────────────┐    │
 │  │ Spark Notebook  │                          │ Semantic Model│    │
 │  │ transform_      │                          │ Direct Lake   │    │
 │  │ pricing_data    │                          │ DAX measures  │    │
 │  └────────────────┘                          └───────┬───────┘    │
 │                                                       │            │
 │                                              ┌───────▼───────┐    │
 │                                              │ Power BI       │    │
 │                                              │ Dashboard      │    │
 │                                              │ 3 pages        │    │
 │                                              └───────┬───────┘    │
 └──────────────────────────────────────────────────────┼────────────┘
                                                        │
                                          ┌─────────────┼──────────────┐
                                          ▼             ▼              ▼
                                     Actuary     Underwriter     Management
```

### 7.3 Set up the Fabric Lakehouse

**Open:** Fabric portal (app.fabric.microsoft.com) → Workspaces → New workspace

| Setting        | Value                      |
|----------------|----------------------------|
| Name           | `Actuarial-Analytics`      |
| Licence mode   | Fabric capacity (or trial) |

Create a Lakehouse inside the workspace:

| Setting   | Value           |
|-----------|-----------------|
| Name      | `GroupPricing`  |

This gives you:
- **Files/** — unstructured storage (raw Parquet lands here).
- **Tables/** — managed Delta tables (exposed via SQL endpoint).
- **SQL analytics endpoint** — created automatically; query with T-SQL.

> Doc: [Create a Lakehouse](https://learn.microsoft.com/en-us/fabric/data-engineering/create-lakehouse)

### 7.4 Connect S3 to Fabric

**Open:** Actuarial-Analytics workspace → New → Data pipeline → `S3-to-Lakehouse-Pricing-Sync`

Create an **Amazon S3 connection**:

| Setting          | Value                                              |
|------------------|----------------------------------------------------|
| Connection name  | `S3-MomentumGroupPricing`                          |
| Access key ID    | (IAM user with `s3:GetObject` + `s3:ListBucket`)   |
| Secret access key| (stored in Fabric connection vault)                |
| Bucket           | `momentum-group-pricing`                           |

Add three **Copy activities** (see `fabric/pipeline/s3_to_lakehouse.json`):

1. **CopyPricesFromS3** — `output/prices/**/*.csv` → `Files/raw/prices/` (Parquet)
2. **CopyErrorsFromS3** — `output/errors/**/*.json` → `Files/raw/errors/` (Parquet)
3. **CopyManifestsFromS3** — `output/manifests/**/*.json` → `Files/raw/manifests/` (Parquet)

Then add a **Notebook activity** that runs `transform_pricing_data` after all
three copies succeed.

**Schedule:** Friday 07:00 SAST — one hour after the AWS pricing pipeline,
giving Glue time to finish.

**How you know it worked:** After the pipeline runs, open the Lakehouse and
check Tables/.  You should see `prices`, `errors` and `run_summary` tables.
Click the SQL analytics endpoint and run:

```sql
SELECT policy_id, group_name, annual_premium, rate_version, run_date
FROM GroupPricing.prices
WHERE run_date = '2025-01-31'
ORDER BY annual_premium DESC;
```

Expected: 5 rows, GRP-2025-0091 at R43,500 on top, GRP-2025-0012 at R24,000.

> Doc: [S3 connector](https://learn.microsoft.com/en-us/fabric/data-factory/connector-amazon-s3-overview)
> Doc: [Copy activity](https://learn.microsoft.com/en-us/fabric/data-factory/copy-data-activity)

### 7.5 The Spark notebook

`fabric/notebook/transform_pricing_data.py` runs inside Fabric's Spark
environment.  It reads the raw Parquet files, enriches them (adds province,
premium per unit), and writes three Delta tables:

| Delta table     | Contents                                 | Rows per run |
|-----------------|------------------------------------------|-------------|
| `prices`        | One row per priced policy per run        | 5           |
| `errors`        | Pricing failures with error messages     | 0–n         |
| `run_summary`   | One row per pipeline run (health metrics)| 1           |

The SQL analytics endpoint exposes these tables immediately — no extra
configuration needed.

### 7.6 The semantic model and DAX measures

`fabric/semantic-model/model.json` defines the Power BI semantic model in
**Direct Lake** mode.  Direct Lake reads Delta tables directly from the
Lakehouse — no data import, no scheduled refresh.

Key DAX measures:

| Measure                 | DAX                                                       | Purpose                        |
|-------------------------|-----------------------------------------------------------|--------------------------------|
| Total Premium           | `SUM(prices[annual_premium])`                             | Headline card                  |
| Avg Rate per Thousand   | `DIVIDE(SUM([annual_premium]), SUM([cover_amount])/1000)` | Weighted average rate          |
| Cover Concentration %   | `DIVIDE(MAX([cover_amount]), SUM([cover_amount]))`        | Largest policy's share of risk |
| Latest Success Rate     | (see model.json)                                          | Pipeline health card           |
| Avg Success Rate (4 Wk) | `AVERAGEX(TOPN(4, ...), [success_rate])`                  | Rolling health trend           |

### 7.7 The Power BI dashboard

See `fabric/semantic-model/dashboard_layout.md` for the full layout.  Three pages:

**Page 1 — Executive Summary:**
Three cards (Total Premium, Policy Count, Total Cover), bar chart by province,
donut by rate version, detail table, error count card (red when > 0).

**Page 2 — Trends:**
Line charts of Total Premium, Avg Rate and Policy Count over time.
Area chart for Cover Concentration % (risk monitoring).

**Page 3 — Pipeline Health:**
Latest Run Date, Latest Success Rate, 4-week rolling average,
line chart of OK vs error counts, error detail table.

**Row-level security:** Regional underwriters see only their province.
The head actuary and ML engineer see everything.

### 7.8 Build the dashboard in Power BI

1. Open Power BI Desktop (or Power BI in Fabric).
2. **Get Data → OneLake data hub → GroupPricing Lakehouse**.
3. Select `prices`, `errors`, `run_summary`.  Choose **Direct Lake** mode.
4. Create the DAX measures from the semantic model definition.
5. Build the three report pages following the layout in `dashboard_layout.md`.
6. **Publish** to the `Actuarial-Analytics` workspace.
7. Set up **Row-Level Security** in the service:
   - Role: "Province Viewer" with filter `prices[province] = USERPRINCIPALNAME()` mapping.
   - Assign regional underwriters to the role.

**How you know it worked:** Open the published report.  The slicer defaults
to the latest `run_date`.  The Total Premium card reads R88,650.00
(sum of all five sample policies).  Filtering to Limpopo shows R24,000.00.

> Doc: [Direct Lake overview](https://learn.microsoft.com/en-us/power-bi/enterprise/directlake-overview)
> Doc: [Row-level security](https://learn.microsoft.com/en-us/power-bi/enterprise/service-admin-rls)

---

## 8. Interview Answer

> **"Walk me through how you'd move an Excel pricing process onto AWS."**

"I would build a weekly batch pipeline on AWS using four services.  The
pricing logic lives in a single Python module that uses Decimal arithmetic
and effective-dated rate lookups — I write tests that reproduce the Excel
result to the cent before anything goes to the cloud.

The module runs inside an AWS Glue Python Shell job.  It reads policies and
rates from S3, prices each policy, and writes successful prices to one S3
key and errors to another — errors never mix into the published report.

Step Functions orchestrates the job: it starts Glue, reads a manifest to
check whether any policies failed, and sends an SNS email to the
underwriting team with either a success summary or the list of failed
policy IDs.  EventBridge Scheduler triggers this every Friday at six in
the morning Johannesburg time.

For reporting, I connect the S3 output to a Microsoft Fabric Lakehouse.  A
Fabric Data Pipeline copies the priced output into Delta tables an hour after
the AWS run.  Power BI reads those tables in Direct Lake mode — no import
refresh, no extra data warehouse.  The actuaries get a three-page dashboard
showing total premium by province, rate trends over time, and a pipeline
health tile that turns red when any policy fails to price.  Row-level
security limits regional underwriters to their own province.

Before go-live, I run both systems in parallel and reconcile every premium
row-by-row.  The actuary signs off that the Python engine matches Excel
exactly.  After that, S3 versioning plus git tags mean I can reproduce any
premium months later using the saved inputs, rate version and code version.

If the business later needs real-time quotes — say a broker phones mid-week
— I expose the same pricing module behind API Gateway and Lambda.  The
function is identical; only the trigger changes from a schedule to an HTTP
request."

---

## Project Structure

```
momentum-ml-pricing-pipeline/
├── README.md                     # This guide
├── requirements.txt              # Python dependencies
├── architecture/
│   └── diagrams.py               # Generate PNG diagrams (optional)
├── data/
│   ├── policies.csv              # Sample policy file
│   └── rate_table.csv            # Effective-dated rate table
├── excel/
│   └── pricing_formula.md        # Excel workbook reference
├── src/
│   ├── __init__.py
│   ├── pricing.py                # Core pricing logic (shared)
│   ├── glue_job.py               # AWS Glue batch entry point
│   └── lambda_handler.py         # AWS Lambda real-time entry point
├── tests/
│   ├── __init__.py
│   └── test_pricing.py           # 12 tests reproducing Excel
├── infra/
│   ├── step_function.json        # Step Functions ASL definition
│   ├── eventbridge_schedule.json # EventBridge cron schedule
│   └── iam_policy.json           # Least-privilege IAM policies
├── fabric/
│   ├── pipeline/
│   │   └── s3_to_lakehouse.json  # Data Pipeline: S3 → Lakehouse
│   ├── notebook/
│   │   └── transform_pricing_data.py  # Spark notebook for Delta tables
│   └── semantic-model/
│       ├── model.json            # Semantic model + DAX measures
│       └── dashboard_layout.md   # Power BI report layout spec
└── scripts/
    ├── package_glue.sh           # Package Glue job for S3
    └── reconcile.py              # Reconcile Python vs Excel output
```
