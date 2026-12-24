# PS-113 · School Fee Management Engine

Team AI-092, CHRIST (Deemed to be University). This Python program reads CSV masters and a dated event file, computes school fees and prints installment schedules, fee demands, student ledgers and the defaulter list. Each invocation rebuilds the requested snapshot in memory.

[Final design, contribution audit, test evidence, decisions, demo and viva guide](docs/AI-092-PS-113-Final-Report.pdf) · [Business rules](docs/business-rules.md) · [Week 1 design](docs/AI-092-PS-113-Week1-Design.pdf)

## Run from the repository root

Use Python 3.10 or later. The engine uses the standard library. Only the tests require pytest. On Windows PowerShell, use the Python launcher to create an isolated environment.

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install pytest
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m src.cli data/synthetic_demo.json --as-of 2026-08-10 --report demand
```

With Python on PATH, run these examples directly. Each line is an independent command.

```console
python -m src.cli data/synthetic_demo.json --as-of 2026-08-10 --report schedule --student D002
python -m src.cli data/synthetic_demo.json --as-of 2026-04-17 --report ledger --student D003
python -m src.cli data/synthetic_demo.json --as-of 2026-05-25 --report demand --student D006
python -m src.cli data/synthetic_demo.json --as-of 2026-08-10 --report ledger --student D001
python -m src.cli data/synthetic_demo.json --as-of 2026-08-10 --report defaulters
python -m pytest -q
```

The schedule shows recurring installments, including projected future amounts as known at the cutoff. The ledger includes one-time entries, allocations and credits. Demand shows matured open balances. The defaulter list reports the student's total outstanding when any installment is over 60 days late. Use an ISO assessment date and a student ID for the ledger. Other reports accept an optional student filter.

## Input contract

Copy [the synthetic command file](data/synthetic_demo.json) to create a scenario. Paths resolve relative to that file. Set the April start year, CSV paths, a plan for each enrolled ID (ANNUAL, TERM or MONTHLY), and an events array. See the header rows in [students](data/students_synthetic_demo.csv), [fee cards](data/fee_cards.csv) and [transport rates](data/transport_rates.csv). Each student uses an existing grade. Categories can be separated with |. Supply money as ungrouped decimal strings in INR and dates as YYYY-MM-DD.

Every event has a unique id, type and date. File order breaks equal-date ties within each processing stage. Changes after the cutoff are excluded. Supply actual term starts and annual tuition shares from the agreed contract when withdrawing an annual student.

| Type | Additional fields |
| --- | --- |
| payment | student, positive amount, method CASH, CHEQUE or ONLINE |
| bounce | payment referencing an earlier CHEQUE ID. The date is the notification date. |
| addon | student, service TRANSPORT or HOSTEL, action ACTIVATE, CHANGE_ROUTE, CHANGE_ROOM or REMOVE. Include zone or room as applicable, and optional damages on hostel removal. |
| revision | rate as a fraction such as "0.08", target TUITION_ONLY or TUITION_AND_OTHER, boolean board_approved. Applies across the supplied school schedule. Approved increases above 10% appear in the deferred schedule. |
| withdraw | student, notice, ordered terms array, optional damages and annual_shares for annual plans. The event date is the effective withdrawal date. |

The runner expects one academic year's inputs. A withdrawal closes active services. Record damages once. The ledger reports refund eligibility separately from advance credit. Term starts determine notice eligibility. Charges use the service period covered by each installment. See the [current decision log](docs/financial-assumptions.md) for five provisional policies and their effect on reported balances.

Fee and transport CSVs require distinct, nonblank column names after trimming spaces and ignoring case. Each data row must match the header width. Quote amounts containing grouping commas in CSV files. The JSON event file requires ungrouped amounts.

## Verification and project structure

The latest Python 3.11 run passed all 197 tests. The design PDF records the earlier 183-test baseline. Three student CSV checks and eleven rate card checks have since been added. Run `python -m pytest tests/test_final_workflow.py -q` for the 20 workflow cases and `python -m pytest tests/test_rate_csv.py -q` for rate card imports. Test counts describe exercised cases, not measured code coverage.

The demonstration uses synthetic students and events. The repository has twelve grade rates and three transport zones. Their provenance and the official expected ledgers require confirmation. To compare official records, use a private copy of the data, map its headers to the documented fields, replace the paths and events, then run each supplied cutoff and compare IDs, dates, heads, allocations, credit, balances and status to the expected output. Official comparison is pending.

| Owner | Source and responsibility |
| --- | --- |
| Axilia Jennifer B (2462320) | src/payments.py, late_fees.py, cheque_bounce.py, withdrawals.py, reports.py and integration.py. Settlement, replay, reports and integration. |
| Aveepsa Hatua (2462319) | src/models.py, fees.py, installments.py, addons.py, fee_revisions.py and demand_bundle.py. Schedule construction, services and revisions. |
| Ashwin Varghese (2462318) | src/students.py, concessions.py and validation.py. Enrollment, sibling ranking, waiver precedence and CSV validation. |

The final branch connects these modules through `src/cli.py`. The tests directory contains rule, integration and file-driven checks. The docs directory contains the design history, team notes and final report. The examples directory contains earlier module demonstrations.
