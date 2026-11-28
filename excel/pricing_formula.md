# Excel Pricing Workbook Reference

## Sheet: "Renewals"

| Column | Header           | Example (Row 2)              |
|--------|------------------|------------------------------|
| A      | Policy ID        | GRP-2025-0012                |
| B      | Group Name       | Limpopo Mining Cooperative   |
| C      | Cover Amount (R) | 10 000 000                   |
| D      | Industry Code    | B05                          |
| E      | Scheme Type      | employer                     |
| F      | Renewal Date     | 2025-02-07                   |
| G      | Rate (R/1000)    | `=VLOOKUP(D2&E2, Rates!A:D, 4, FALSE)` |
| H      | Annual Premium   | `=ROUND((C2/1000)*G2, 2)`   |

## Sheet: "Rates"

| Column | Header          | Example            |
|--------|-----------------|--------------------|
| A      | Lookup Key      | `=B2&C2` (e.g. "B05employer") |
| B      | Industry Code   | B05                |
| C      | Scheme Type     | employer           |
| D      | Rate per R1,000 | 2.40               |
| E      | Effective From  | 2024-01-01         |
| F      | Effective To    | 2025-06-30         |
| G      | Version         | v2024.1            |

## Limitations of the Excel approach

1. **No effective-date filtering** — the VLOOKUP picks the first match.
   The actuary manually filters the Rates sheet before each run.
2. **No audit trail** — overwriting the file loses the previous week's prices.
3. **No validation** — a missing rate produces `#N/A`; the actuary spots it
   by scanning the column.
4. **No scheduling** — someone must remember to run it every Friday.
5. **No separation of logic and data** — a formula change requires editing
   every row.
