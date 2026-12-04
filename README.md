# shipping-zone-analyzer

[![ci](https://github.com/andrew-myers-collab/shipping-zone-analyzer/actions/workflows/ci.yml/badge.svg)](https://github.com/andrew-myers-collab/shipping-zone-analyzer/actions/workflows/ci.yml)

Carrier invoices show zone, weight, and surcharges for each parcel, and errors or waste hide in thousands of lines. This tool recomputes zone, billed weight, and surcharges from a rules file. It flags the lines that disagree and reports spend by zone, service mix, and surcharge type. It compares data with your rules. It does not tell you what a carrier owes.

## Quick start

Python 3.12 or later. No packages to install.

```
python tools/gen_samples.py
python -m shipping_zone_analyzer audit samples/shipments.csv --rates samples/rates.json --centroids samples/centroids.csv
python -m shipping_zone_analyzer report samples/shipments.csv --rates samples/rates.json --centroids samples/centroids.csv
python -m shipping_zone_analyzer zone H00 D04 --rates samples/rates.json --centroids samples/centroids.csv
```

One-command demo (generate, audit, report, check exit codes): `python tools/run_demo.py`

Tests: `python -m unittest discover -s tests`

Commands:

- `audit SHIPMENTS.csv [--findings OUT.csv]`: counts and dollar impact per rule, the first 3 tracking numbers per rule, then `N findings`. Exit 0 if none, 1 if any, 2 on a usage, file, or schema error.
- `report SHIPMENTS.csv [--csv-dir DIR]`: zone, service, and surcharge tables. `--csv-dir` writes `zones.csv`, `services.csv`, `surcharges.csv`. `services.csv` also holds the zone-by-service matrix after a blank line. Exit 0.
- `zone ORIGIN DEST`: miles and zone for one hub pair. Exit 2 for an unknown code.

`--rates` and `--centroids` are required for every command.

## File formats

`shipments.csv` has these columns, in any order:

`tracking,ship_date,service,origin,dest,weight_lb,length_in,width_in,height_in,residential,billed_weight_lb,billed_zone,base_usd,fuel_usd,residential_usd,das_usd,addl_handling_usd,other_usd,total_usd,transit_days`

`service` is `GROUND`, `EXPRESS2`, or `OVERNIGHT`. `residential` is `Y` or `N`. `ship_date` is `YYYY-MM-DD`. A missing column stops the run with `SCHEMA001 column NAME`. A field that does not parse stops it with `SCHEMA002 row N field NAME`. Row 1 is the first data row. An `origin` or `dest` code that is not in the centroids file is also `SCHEMA002`.

`centroids.csv` has `code,lat,lon` in decimal degrees. The codes are synthetic hub codes, not postal codes.

`rates.json` holds every assumption (next section).

## Assumptions

All values live in `rates.json`. They are synthetic assumptions. They are not any carrier's terms.

| Key | Sample value | Meaning |
|---|---|---|
| `bands_miles` | 150, 300, 600, 1000, 1400, 1800, 2400 | Upper edge of each zone band. Over the last edge is the next zone. |
| `first_zone` | 2 | Zone for distances up to the first edge. Zones run 2 to 9. |
| `dim_divisor` | 139 | Cubic inches per billed pound. |
| `fuel_pct` | 0.12 | Fuel rate on base plus other charges. |
| `residential_usd` | 4.50 | Residential fee. |
| `das_usd` | 3.25 | Delivery area fee, for `das_dest` hubs. |
| `addl_handling_usd` | 18.00 | Fee when weight or longest side passes a limit. |
| `addl_weight_lb` | 50 | Weight limit. Over it, the fee applies. |
| `addl_longest_in` | 48 | Longest side limit. Over it, the fee applies. |
| `das_dest` | D05, D08 | Hubs that carry the DAS fee. |
| `ground_days` | zone 2 to 9: 1, 2, 3, 4, 5, 5, 6, 7 | Ground transit days by zone. |
| `service_days` | EXPRESS2 2, OVERNIGHT 1 | Promised days by service. |

## Rules

| ID | Fires when | Impact |
|---|---|---|
| ZONE001 | Billed zone differs from the computed zone. | 0 |
| WT001 | Billed weight is below the expected weight. | 0 |
| WT002 | Billed weight is above the expected weight. | 0 |
| SUR001 | A surcharge was billed with no trigger. | Amount billed |
| SUR002 | A trigger is present and the charge is 0. | Expected fee, negative |
| SUR003 | Billed fuel differs from fuel on the billed charges by more than 0.02. | Billed minus computed |
| SUR004 | Total differs from the sum of its parts by more than 0.01. | Total minus sum |
| DUP001 | The tracking number appeared earlier in the file. | Total of the later row |
| SVC001 | A faster service was used where ground is as fast. | 0 |
| SVC002 | Transit days exceed the days promised. | 0 |

Expected billed weight is the larger of actual weight rounded up and dimensional weight rounded up. One row can hit several rules. Duplicate rows are left out of `report`.

## Sample output

`audit` on the sample (exit code 1):

```
ZONE001  4   impact $0.00
WT001    3   impact $0.00
WT002    3   impact $0.00
SUR001   5   impact $22.50
SUR002   5   impact -$22.50
SUR003   3   impact $4.50
SUR004   2   impact $1.50
DUP001   2   impact $102.03
SVC001   6   impact $0.00
SVC002   4   impact $0.00

First 3 tracking numbers per rule
ZONE001  T0000158, T0000362, T0000453
...
37 findings
```

`report`, zone table:

```
zone  shipments  share_pct  avg_billed_lb  avg_total_usd  usd_per_billed_lb  zone_mismatches
2            59        9.9          45.97          47.48               1.03                0
3            69       11.5          50.61          65.46               1.29                1
4            68       11.4          46.26          62.52               1.35                1
5            75       12.5          48.73          74.40               1.53                0
6            85       14.2          47.00          69.85               1.49                2
7            72       12.0          54.32          69.28               1.28                0
8            89       14.9          41.19          71.08               1.73                0
9            81       13.6          47.80          71.61               1.50                0
```

## Design notes

- Money uses `decimal.Decimal` with `ROUND_HALF_UP` to 2 places. No float touches a dollar amount.
- Zones come from great-circle (haversine) miles between hub centroids, with Earth radius 3958.8 miles. Float is used only for distance.
- Whole-pound weights use integer math, so 12.0 lb stays 12 and 12.1 lb becomes 13.
- SUR003 compares billed fuel with fuel computed from the billed charges. A missing surcharge raises SUR002 only.
- Percent shares are rounded to 0.1 and adjusted so each column adds to exactly 100.0.
- Standard library only. The sample files come from `tools/gen_samples.py` (seed 2026) and are the same on every run. `samples/expected.json` holds the planted counts and impacts, and a test checks `audit` against it.

## Limits

- No real rate card, zone chart, or carrier terms. The bands and fees are assumptions.
- No address data. Hubs are synthetic codes with a latitude and longitude.
- No rate shopping, address validation, API, PDF invoice reading, or charts.
- One rules file per run. Rates do not change by date or service.

All data is synthetic.

## License

MIT. See [LICENSE](LICENSE).
