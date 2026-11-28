# Power BI Dashboard Layout

Report name: **Group Pricing Weekly Report**
Connected to: `Group Pricing Analytics` semantic model (Direct Lake)

---

## Page 1 — Executive Summary

| Position      | Visual              | Fields / Measure                                        |
|---------------|---------------------|---------------------------------------------------------|
| Top-left      | Card                | `Total Premium` (R #,##0.00)                            |
| Top-centre    | Card                | `Policy Count`                                          |
| Top-right     | Card                | `Total Cover` (R #,##0)                                 |
| Middle-left   | Clustered bar chart | Axis: `province`, Value: `Total Premium`                |
| Middle-right  | Donut chart         | Legend: `rate_version`, Value: `Policy Count`            |
| Bottom-left   | Table               | `policy_id`, `group_name`, `annual_premium`, `rate_version` |
| Bottom-right  | Card (conditional)  | `Error Count` — red if > 0                              |

Slicer (top bar): `run_date` dropdown — defaults to the latest run.

---

## Page 2 — Trends

| Position      | Visual              | Fields / Measure                                        |
|---------------|---------------------|---------------------------------------------------------|
| Top           | Line chart          | Axis: `run_date`, Value: `Total Premium`                |
| Middle        | Line chart          | Axis: `run_date`, Value: `Avg Rate per Thousand`        |
| Bottom-left   | Line chart          | Axis: `run_date`, Value: `Policy Count`                 |
| Bottom-right  | Area chart          | Axis: `run_date`, Value: `Cover Concentration %`        |

---

## Page 3 — Pipeline Health

| Position      | Visual              | Fields / Measure                                        |
|---------------|---------------------|---------------------------------------------------------|
| Top-left      | Card                | `Latest Run Date`                                       |
| Top-centre    | Card                | `Latest Success Rate` — green ≥ 100%, amber < 100%      |
| Top-right     | Card                | `Avg Success Rate (4 Weeks)`                            |
| Middle        | Line chart          | Axis: `run_date`, Values: `ok_count`, `error_count`     |
| Bottom        | Table               | From `errors` table: `run_date`, `policy_id`, `error_message` |

---

## Row-Level Security

| Role            | Filter                                | Members                     |
|-----------------|---------------------------------------|-----------------------------|
| All Provinces   | (none)                                | Head Actuary, ML Engineer   |
| Province Viewer | `prices[province] = USERPRINCIPALNAME()` mapping | Regional underwriters    |

---

## Refresh Schedule

The semantic model uses **Direct Lake** mode — no import refresh needed.
Data is current as soon as the Fabric pipeline writes the Delta tables.
The pipeline runs every Friday at 07:00 SAST.
