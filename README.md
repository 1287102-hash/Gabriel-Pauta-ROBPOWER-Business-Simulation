# Career Venture Lab — ROB-POWER (Stages 1–2)

A fictional, deterministic Streamlit learning app for the Robotics Kit and Repair Studio, Precalculus pathway ROB-2.

## Stage 1 preserved

- Venture inputs, startup balances, staffing-derived capacity, inventory, defect rate, and editable cost rows.
- Foundation, Applied, and gated Advanced Precalculus Math Skills panel.
- Deterministic monthly simulation and dated append-only ledger.
- Separate profit, cash, and inventory calculations.
- JSON snapshot export/import, CSV ledger export, duplicate-run protection, and Stage 1 regression tests.
- All financial calculations use `Decimal` and two-decimal USD quantization.

## Stage 2 implemented

### Report Center
- Income Statement separates components COGS, noncomponent variable expense, fixed expense, own marketing, operating profit, and net profit.
- Cash Flow Statement follows the specified opening-to-closing cash equation.
- Balance Sheet reconciles cash, inventory, equipment, owner equity, retained earnings, and loan principal.
- Inventory and capacity reconciliation checks stock movement and attempted/failed/sold units.
- Forecast-vs-actual period view, actual-vs-projected scenario comparison, and printable HTML / JSON / CSV report exports.
- Each report includes report_id, snapshot_id, state_version, equations, units, domain, time horizon, and assumptions.
- PASS/CHECK labels communicate status without relying on color.

### Costed Marketing Studio
- Three ROB-2 offerings are configured: Introductory robot kit, Sensor upgrade, and Repair service. The kit retains the exact Stage 1 model. Sensor upgrades and repairs have separate unit, price, variable-cost, capacity, and optional stock inputs; their sales are posted through distinct offering IDs and duplicate run/offering revenue is rejected. Add-on costs and prices are blank/inactive until entered, rather than invented.
- Exact cost: `design_hours × hourly_rate + assets + print_quantity × print_unit_cost + distribution + placement`.
- A/B variants and measured conversion tracking (`prospect purchasing a kit`).
- Saving creates a pending campaign. Approval does not post cash or change demand. A separate explicit Launch action posts one marketing ledger expense. Duplicate launch is rejected.
- Marketing spend never automatically lifts demand. Any demand lift must be separately represented as a scenario or measured experiment; campaign spend itself is not a demand multiplier.

### Recommendations inbox
- Imports structured JSON, checks team ROB-POWER, pathway ROB-2, snapshot ID, and current state_version.
- Valid imports remain pending. The student must click Approve & Apply or Reject.
- Approved proposals can change only whitelisted controls/capacity inputs or add campaigns as pending. Approval increments state_version and records before/after state. The ledger is not overwritten or duplicated; proposed campaigns are never launched automatically.
- No live AI is connected or claimed.

### Decisions
- Structured decision records include alternatives, linked report IDs, prediction, calculation, visual ID, chosen action, owner/checker, expected outcome, and reflection fields.
- Explicit approval increments state_version once and captures before/after snapshots.
- Decision Memo Markdown export includes linked report IDs.

## Stages not yet implemented
- **Stage 3 — Assessments and Cross-Course Connections: Not Yet Implemented.** No teacher assessment keys are exposed.
- **Stage 4 — Optional Storefront: Not Yet Implemented.** No real payments or commerce.

## Startup balances
Owner contribution: $12,000. Equipment assets: $4,000 (tools $2,500; test equipment $1,500). Opening inventory: $3,000 (100 component sets × $30). Post-startup spendable cash: $5,000. Pre-opening expense and opening retained earnings: $0.

## Run locally

Python 3.10+ is recommended.

```bash
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS/Linux:
source .venv/bin/activate

pip install -r requirements.txt
streamlit run app.py
```

## Automated verification

```bash
pytest -q
```

The suite includes Stage 1 regression coverage and Stage 2 tests for:
1. Three-month report reconciliation: closing cash $10,070.00; 18 kits in stock valued at $540.00; total profit $2,610.00.
2. Marketing cost formula, no automatic demand lift, no expense while pending/approved, explicit launch and duplicate-launch protection.
3. Recommendation rejection for wrong team/stale state; valid import stays pending until explicit approval.
4. Decision before/after snapshots, one state-version increment, and no duplicate ledger transactions.
5. Accepted simulation-step snapshots, separate add-on offering rules, and campaign proposals that remain pending.

Fixture: `sample_data/monthly_fixture.csv`. Fixture capacity overrides are used only by tests and do not affect normal simulation mode.

## Accounting conventions and report interpretation

- Components are expensed when consumed; cash leaves when restock purchases are made.
- Noncomponent variable costs are paid for every attempted build.
- Failed builds consume attempted-unit costs but earn no sales revenue.
- Opening inventory and equipment are assets, not startup expenses.
- Operating profit = revenue − attempted-unit variable expense − fixed expense − marketing.
- Net profit subtracts recorded interest; no tax assumption is introduced.
- Ending cash follows the specified cash equation and can differ from profit.
- The fixture's opening cash and inventory are $5,000 and 100 component sets respectively. Its closing balance sheet reconciles: $10,070 cash + $540 inventory + $4,000 equipment = $12,000 owner equity + $2,610 retained earnings.

## Save / Load / Export

Snapshot JSON retains Stage 1 fields and includes Stage 2 campaigns, recommendations, decisions, approval history, simulation before/after snapshots, offering rules, and run details. Existing nonempty ledgers still require explicit replacement confirmation. Reports can be downloaded as printable HTML, JSON, and CSV; decision memos as Markdown. These exports are for educational review and are not audited financial statements.

## Render setup (manual)

1. Push the project folder to a GitHub repository.
2. In Render, create a Web Service and connect the repository.
3. Build command: `pip install -r requirements.txt`
4. Start command: `streamlit run app.py --server.port $PORT --server.address 0.0.0.0`
5. Deploy manually when ready. This project does not deploy or publish automatically.

## Manual acceptance checklist

- [ ] App starts with `streamlit run app.py`.
- [ ] Opening assets reconcile: $4,000 equipment + $3,000 inventory + $5,000 cash = $12,000 owner equity.
- [ ] Normal capacity remains `floor(staff_hours / hours_per_unit)`.
- [ ] Stage 1 cost function and Precalculus panel are unchanged.
- [ ] JSON snapshot export/load works and never silently overwrites an existing ledger.
- [ ] Report Center displays all five reports with report metadata and exports.
- [ ] Marketing campaigns are pending on save; approval alone posts no expense; explicit launch posts exactly one.
- [ ] Marketing spend does not change D₀ or demand without a separately modeled experiment.
- [ ] Wrong-team, wrong-pathway, wrong-snapshot, and stale recommendations are rejected.
- [ ] Recommendations remain pending until student approval/rejection.
- [ ] Decision approval captures before/after snapshots and does not duplicate ledger entries.
- [ ] Stage 3 and Stage 4 display Not Yet Implemented.
