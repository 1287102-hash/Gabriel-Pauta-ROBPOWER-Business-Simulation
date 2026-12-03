from __future__ import annotations
import copy, json, uuid
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

D = lambda x: Decimal(str(x))
CENT = Decimal("0.01")
def cash(x: Any) -> Decimal:
    return D(x).quantize(CENT, rounding=ROUND_HALF_UP)
def _snapshot(state):
    return copy.deepcopy(state)

def campaign_cost(campaign: dict) -> Decimal:
    fields = ["design_hours", "hourly_rate", "assets", "print_quantity", "print_unit_cost", "distribution", "placement"]
    if any(k not in campaign for k in fields):
        raise ValueError("Campaign cost fields are incomplete.")
    vals = {k: D(campaign[k]) for k in fields}
    if any(v < 0 for v in vals.values()):
        raise ValueError("Campaign cost inputs cannot be negative.")
    return cash(vals["design_hours"] * vals["hourly_rate"] + vals["assets"] +
                vals["print_quantity"] * vals["print_unit_cost"] +
                vals["distribution"] + vals["placement"])

def create_campaign(state: dict, *, name: str, offering_id: str, variant: str,
                    design_hours: Any, hourly_rate: Any, assets: Any,
                    print_quantity: int, print_unit_cost: Any,
                    distribution: Any, placement: Any, prospects: int = 0,
                    purchases: int = 0, notes: str = "") -> dict:
    if offering_id not in {x["offering_id"] for x in state["offerings"]}:
        raise ValueError("Campaign must reference a configured offering.")
    if variant not in ("A", "B"):
        raise ValueError("Variant must be A or B.")
    if prospects < 0 or purchases < 0 or purchases > prospects:
        raise ValueError("Purchases must be between zero and prospect count.")
    c = {"campaign_id": str(uuid.uuid4()), "name": name.strip(), "offering_id": offering_id,
         "variant": variant, "design_hours": str(D(design_hours)), "hourly_rate": str(D(hourly_rate)),
         "assets": str(D(assets)), "print_quantity": int(print_quantity),
         "print_unit_cost": str(D(print_unit_cost)), "distribution": str(D(distribution)),
         "placement": str(D(placement)), "prospects": int(prospects), "purchases": int(purchases),
         "conversion_definition": "prospect purchasing a kit",
         "conversion_rate": (purchases / prospects if prospects else None),
         "approval_status": "pending", "launched": False, "campaign_cost": str(campaign_cost({
             "design_hours": design_hours, "hourly_rate": hourly_rate, "assets": assets,
             "print_quantity": print_quantity, "print_unit_cost": print_unit_cost,
             "distribution": distribution, "placement": placement})), "notes": notes}
    if not c["name"]:
        raise ValueError("Campaign name is required.")
    state.setdefault("campaigns", []).append(c)
    return c

def compare_variants(campaigns: list[dict]) -> dict:
    out = {}
    for variant in ("A", "B"):
        rows = [c for c in campaigns if c.get("variant") == variant]
        prospects = sum(int(c.get("prospects", 0)) for c in rows)
        purchases = sum(int(c.get("purchases", 0)) for c in rows)
        out[variant] = {"campaigns": len(rows), "prospects": prospects, "purchases": purchases,
                        "conversion_rate": purchases / prospects if prospects else None,
                        "cost": cash(sum((D(c["campaign_cost"]) for c in rows), D(0)))}
    return out

def launch_campaign(state: dict, campaign_id: str, *, day: str | None = None) -> None:
    c = next((x for x in state.get("campaigns", []) if x["campaign_id"] == campaign_id), None)
    if c is None: raise ValueError("Campaign not found.")
    if c["approval_status"] != "approved": raise ValueError("Campaign must be explicitly approved before launch.")
    if c.get("launched"): raise ValueError("Campaign already launched; duplicate expense prevented.")
    from app import make_transaction
    day = day or state["simulation_date"]
    tx = make_transaction(day, "expense", "marketing_campaign", D(c["campaign_cost"]),
                          offering_id=c["offering_id"], state_version=state["state_version"])
    tx["campaign_id"] = campaign_id
    tx["post_run_adjustment"] = True
    state["ledger"].append(tx)
    # Launch is the explicit cash event; approval alone never posts an expense.
    latest_cash = (D(state["run_details"][-1]["ending_cash"]) if state.get("run_details")
                   else D(state["controls"].get("opening_cash", "5000.00")))
    state["controls"]["opening_cash"] = str(cash(latest_cash - D(c["campaign_cost"])))
    c["launched"] = True
    c["launched_date"] = day

def validate_recommendation(rec: dict, state: dict) -> None:
    required = ["role", "snapshot_id", "state_version", "question", "evidence", "method",
                "results", "alternatives", "uncertainty", "proposed_changes", "checks_needed", "approval_status"]
    missing = [k for k in required if k not in rec]
    if missing: raise ValueError("Recommendation missing required fields: " + ", ".join(missing))
    if rec.get("team_id", state["team_id"]) != "ROB-POWER":
        raise ValueError("Team mismatch: recommendation team_id must be ROB-POWER.")
    if rec.get("pathway_id", state["pathway_id"]) != "ROB-2":
        raise ValueError("Pathway mismatch: recommendation pathway_id must be ROB-2.")
    if rec["snapshot_id"] != state["snapshot_id"]:
        raise ValueError("Snapshot mismatch: recommendation belongs to a different snapshot.")
    if not isinstance(rec["state_version"], int) or rec["state_version"] != state["state_version"]:
        raise ValueError(f"Stale state_version: current snapshot is v{state['state_version']}; received v{rec['state_version']}.")
    if not isinstance(rec["evidence"], list) or not isinstance(rec["alternatives"], list) or not isinstance(rec["checks_needed"], list):
        raise ValueError("evidence, alternatives, and checks_needed must be arrays.")
    if not isinstance(rec["results"], dict) or not isinstance(rec["proposed_changes"], dict):
        raise ValueError("results and proposed_changes must be objects.")
    if rec.get("approval_status") not in ("pending", "approved", "rejected"):
        raise ValueError("approval_status must be pending, approved, or rejected.")

def import_recommendation_json(raw: str, state: dict) -> dict:
    try: rec = json.loads(raw)
    except json.JSONDecodeError as e: raise ValueError(f"Invalid JSON: {e.msg}") from e
    if not isinstance(rec, dict): raise ValueError("Recommendation JSON must be an object.")
    validate_recommendation(rec, state)
    rec = copy.deepcopy(rec)
    rec["recommendation_id"] = rec.get("recommendation_id") or str(uuid.uuid4())
    rec["approval_status"] = "pending"
    state.setdefault("recommendations", []).append(rec)
    return rec

def _apply_allowed_changes(state: dict, changes: dict) -> None:
    allowed_controls = {"base_price", "D0"}
    allowed_capacity = {"staff_hours", "hours_per_unit", "opening_stock_units", "restock_units", "component_unit_cost", "defect_rate"}
    for key, value in changes.get("controls", {}).items():
        if key not in allowed_controls: raise ValueError(f"Recommendation cannot change control '{key}'.")
        if key == "base_price" and D(value) <= 0: raise ValueError("base_price must be positive.")
        if key == "D0" and int(value) < 0: raise ValueError("D0 cannot be negative.")
        state["controls"][key] = str(value) if key == "base_price" else int(value)
    for key, value in changes.get("capacity", {}).items():
        if key not in allowed_capacity: raise ValueError(f"Recommendation cannot change capacity field '{key}'.")
        if D(value) < 0: raise ValueError(f"{key} cannot be negative.")
        state["capacity"][key] = value
    proposed_campaigns = changes.get("campaigns", [])
    if not isinstance(proposed_campaigns, list):
        raise ValueError("proposed_changes.campaigns must be an array.")
    existing_ids = {c["campaign_id"] for c in state.get("campaigns", [])}
    for proposed in proposed_campaigns:
        if not isinstance(proposed, dict): raise ValueError("Each proposed campaign must be an object.")
        candidate = copy.deepcopy(proposed)
        candidate.setdefault("campaign_id", str(uuid.uuid4()))
        if candidate["campaign_id"] in existing_ids: raise ValueError("Duplicate proposed campaign_id.")
        if candidate.get("offering_id") not in {x["offering_id"] for x in state["offerings"]}:
            raise ValueError("Proposed campaign references an unknown offering.")
        candidate["campaign_cost"] = str(campaign_cost(candidate))
        candidate["approval_status"] = "pending"
        candidate["launched"] = False
        state.setdefault("campaigns", []).append(candidate)
        existing_ids.add(candidate["campaign_id"])

def approve_recommendation(state: dict, recommendation_id: str) -> dict:
    rec = next((r for r in state.get("recommendations", []) if r["recommendation_id"] == recommendation_id), None)
    if rec is None: raise ValueError("Recommendation not found.")
    if rec["approval_status"] != "pending": raise ValueError("Recommendation is no longer pending.")
    if rec["state_version"] != state["state_version"]: raise ValueError("Recommendation became stale before approval.")
    before = _snapshot(state)
    _apply_allowed_changes(state, rec["proposed_changes"])
    rec["approval_status"] = "approved"
    state["state_version"] += 1
    state["approval_history"] = state.get("approval_history", [])
    state["approval_history"].append({"recommendation_id": recommendation_id,
        "before_state": before, "after_state": _snapshot(state)})
    return state["approval_history"][-1]

def reject_recommendation(state: dict, recommendation_id: str) -> None:
    rec = next((r for r in state.get("recommendations", []) if r["recommendation_id"] == recommendation_id), None)
    if rec is None: raise ValueError("Recommendation not found.")
    if rec["approval_status"] != "pending": raise ValueError("Recommendation is no longer pending.")
    rec["approval_status"] = "rejected"


def default_offering_rules() -> dict:
    """Distinct, editable operating rules; no invented prices or costs for add-on services."""
    return {
        "robot-kit": {"active": True, "unit": "kit", "unit_variable_cost": "65.00",
                      "hours_per_unit": "3.00", "capacity_units": None, "stock_units": None,
                      "pricing_note": "Uses the unchanged Stage 1 kit model."},
        "sensor-upgrade": {"active": False, "unit": "upgrade", "unit_variable_cost": None,
                           "hours_per_unit": None, "capacity_units": None, "stock_units": None,
                           "pricing_note": "Enter approved cost, time, capacity, and price before selling."},
        "repair-service": {"active": False, "unit": "repair", "unit_variable_cost": None,
                           "hours_per_unit": None, "capacity_units": None, "stock_units": None,
                           "pricing_note": "Enter approved labor/material cost, time, capacity, and price before selling."}
    }

def record_offering_sale(state: dict, *, run_id: str, offering_id: str, requested: int,
                         unit_price: Any, unit_variable_cost: Any, capacity_units: int,
                         day: str, stock_units: int | None = None) -> dict:
    """Post one additional-offering sale using its own cost/capacity; idempotent per run/offering."""
    if offering_id == "robot-kit":
        raise ValueError("Robot kit sales must use the preserved Stage 1 simulation.")
    if offering_id not in {x["offering_id"] for x in state["offerings"]}:
        raise ValueError("Unknown offering_id.")
    if requested < 0 or capacity_units < 0 or (stock_units is not None and stock_units < 0):
        raise ValueError("Requested units, capacity, and stock must be nonnegative.")
    if D(unit_price) <= 0 or D(unit_variable_cost) < 0:
        raise ValueError("Additional offering requires a positive price and nonnegative variable cost.")
    duplicate = [x for x in state["ledger"] if x.get("run_id") == run_id and x.get("offering_id") == offering_id]
    if duplicate:
        raise ValueError("This offering already has a posted sale for that run_id; duplicate revenue prevented.")
    sold = min(int(requested), int(capacity_units))
    if stock_units is not None:
        sold = min(sold, int(stock_units))
    revenue = cash(D(unit_price) * sold)
    expense = cash(D(unit_variable_cost) * sold)
    from app import make_transaction
    tx_revenue = make_transaction(day, "revenue", f"offering_sales:{offering_id}", revenue,
                                  sold, D(unit_price), offering_id=offering_id,
                                  state_version=state["state_version"])
    tx_expense = make_transaction(day, "expense", f"offering_variable_cost:{offering_id}", expense,
                                  sold, D(unit_variable_cost), offering_id=offering_id,
                                  state_version=state["state_version"])
    for tx in (tx_revenue, tx_expense):
        tx["run_id"] = run_id
    for tx in (tx_revenue, tx_expense):
        tx["post_run_adjustment"] = True
    state["ledger"].extend([tx_revenue, tx_expense])
    base_cash = (D(state["run_details"][-1]["ending_cash"]) if state.get("run_details")
                 else D(state["controls"].get("opening_cash", "5000.00")))
    state["controls"]["opening_cash"] = str(cash(base_cash + revenue - expense))
    return {"run_id": run_id, "offering_id": offering_id, "requested": int(requested),
            "sold": sold, "revenue": revenue, "variable_expense": expense,
            "remaining_stock": None if stock_units is None else int(stock_units)-sold}

def report_metadata(state: dict, report_type: str, *, horizon: str, assumptions: list | None = None) -> dict:
    state_assumptions = [f"{x.get('name', 'Assumption')}: {x.get('value', '')}" for x in state.get("assumptions", [])]
    return {"report_id": str(uuid.uuid4()), "report_type": report_type, "snapshot_id": state["snapshot_id"],
            "state_version": state["state_version"], "equations": [], "units": "USD unless otherwise stated",
            "domain": "Dated accepted ledger transactions; USD; whole units", "time_horizon": horizon,
            "assumptions": (assumptions or []) + state_assumptions + ["No tax assumption; net profit subtracts recorded interest."]}

def build_reconciled_reports(state: dict, run_results: list[dict] | None = None) -> dict:
    ledger = state.get("ledger", [])
    amounts = lambda category: cash(sum((D(x["amount"]) for x in ledger if x["category"] == category), D(0)))
    revenue = cash(sum((D(x["amount"]) for x in ledger if x["event_type"] == "revenue"), D(0)))
    components = amounts("components_consumed")
    noncomponent = cash(amounts("noncomponent_variable") + sum(
        (D(x["amount"]) for x in ledger if str(x["category"]).startswith("offering_variable_cost:")), D(0)))
    fixed = amounts("fixed_costs")
    marketing = cash(sum((D(x["amount"]) for x in ledger if x["category"] in ("marketing", "marketing_campaign")), D(0)))
    interest = cash(sum((D(x["amount"]) for x in ledger if x["event_type"] == "interest"), D(0)))
    principal = cash(sum((D(x["amount"]) for x in ledger if x["event_type"] == "principal"), D(0)))
    capex = cash(sum((D(x["amount"]) for x in ledger if x["event_type"] == "capex"), D(0)))
    owner_cash = cash(sum((D(x["amount"]) for x in ledger if x["event_type"] == "owner_contribution"), D(0)))
    loan_cash = cash(sum((D(x["amount"]) for x in ledger if x["event_type"] == "loan_proceeds"), D(0)))
    # Run-level data preserves the exact Stage 1 attempted/failed/sold/inventory math.
    runs = run_results if run_results is not None else state.get("run_details", [])
    if runs:
        attempted = sum(int(r["attempted"]) for r in runs)
        failed = sum(int(r["failed"]) for r in runs)
        sold = sum(int(r["sold"]) for r in runs)
        opening_stock = int(runs[0]["opening_stock_units"])
        restock = sum(int(r["restock_units"]) for r in runs)
        restock_cash = cash(sum((D(r.get("restock_cash_outflow", D(r["restock_units"]) * D(state["capacity"]["component_unit_cost"]))) for r in runs), D(0)))
        ending_stock = int(runs[-1]["ending_stock_units"])
        opening_cash = cash(runs[0].get("opening_cash", 5000))
        post_run_adjustments = cash(sum((
            D(x["amount"]) if x["event_type"] == "revenue" else -D(x["amount"])
            for x in ledger if x.get("post_run_adjustment")), D(0)))
        closing_cash = cash(D(runs[-1]["ending_cash"]) + post_run_adjustments)
        inventory_value = cash(runs[-1]["ending_inventory_value"])
    else:
        attempted = failed = sold = opening_stock = restock = ending_stock = 0
        restock_cash = cash(0)
        opening_cash = cash(state.get("opening_balances", {}).get("spendable_cash", 5000))
        closing_cash = cash(state.get("controls", {}).get("opening_cash", opening_cash))
        inventory_value = cash(ending_stock * D(state["capacity"]["component_unit_cost"]))
    variable = cash(components + noncomponent)
    operating_profit = cash(revenue - variable - fixed - marketing)
    net_profit = cash(operating_profit - interest)
    opening_equity = cash(D(state.get("opening_balances", {}).get("owner_equity", 12000)) + owner_cash)
    equipment = cash(D(state.get("opening_balances", {}).get("equipment_assets", 4000)) + capex)
    loan_balance = cash(max(D(0), loan_cash - principal))
    retained = cash(net_profit)
    assets = cash(closing_cash + inventory_value + equipment)
    equity_liabilities = cash(opening_equity + retained + loan_balance)
    period_rows = []
    for run in runs:
        period_rows.append({"date": run["day"], "attempted": run["attempted"], "failed": run["failed"],
            "sold": run["sold"], "revenue": str(cash(run["revenue"])), "profit": str(cash(run["operating_profit"])),
            "closing_cash": str(cash(run["ending_cash"])), "ending_stock": run["ending_stock_units"]})
    reports = {
        "income_statement": {"metadata": report_metadata(state, "Income Statement", horizon="All accepted ledger dates"),
            "revenue": revenue, "components_cogs": components, "noncomponent_variable": noncomponent,
            "variable_expense": variable, "fixed_expense": fixed, "own_marketing_expense": marketing,
            "operating_profit": operating_profit, "interest_expense": interest, "net_profit": net_profit,
            "equation": "Revenue − Components COGS − Noncomponent Variable − Fixed − Marketing − Interest = Net Profit"},
        "cash_flow": {"metadata": report_metadata(state, "Cash Flow Statement", horizon="All accepted ledger dates"),
            "opening_cash": opening_cash, "revenue": revenue, "restock_cash_outflow": restock_cash,
            "noncomponent_variable_cash_outflow": noncomponent, "fixed_cash_outflow": fixed, "marketing": marketing,
            "interest": interest, "principal": principal, "capex": capex, "new_owner_cash": owner_cash,
            "loan_cash": loan_cash, "closing_cash": closing_cash,
            "equation": "Opening Cash + Revenue − Restock − Noncomponent Variable − Fixed − Marketing − Interest − Principal − Capex + Owner Cash + Loan Cash = Closing Cash"},
        "balance_sheet": {"metadata": report_metadata(state, "Balance Sheet", horizon="As of final accepted ledger date"),
            "cash": closing_cash, "inventory_value": inventory_value, "equipment_assets": equipment,
            "assets_total": assets, "owner_equity": opening_equity, "retained_earnings": retained,
            "loan_principal": loan_balance, "equity_liabilities_total": equity_liabilities,
            "reconciles": assets == equity_liabilities,
            "equation": "Cash + Inventory Value + Equipment Assets = Owner Equity + Retained Earnings + Loan Principal"},
        "inventory_capacity": {"metadata": report_metadata(state, "Inventory & Capacity Reconciliation", horizon="All accepted simulation periods"),
            "opening_stock": opening_stock, "restock": restock, "attempted": attempted, "failed": failed,
            "sold": sold, "ending_stock": ending_stock, "inventory_value": inventory_value,
            "stock_reconciles": opening_stock + restock - attempted == ending_stock,
            "units_reconcile": attempted - failed == sold,
            "equation": "Opening Stock + Restock − Attempted = Ending Stock; Attempted − Failed = Sold"},
        "forecast_vs_actual": {"metadata": report_metadata(state, "Forecast vs Actual", horizon="Accepted simulation periods"),
            "periods": period_rows},
    }
    reports["forecast_vs_actual"]["equation"] = "Actual values are accepted dated runs; projected values remain separate until approved as actual."
    for report in reports.values():
        report["metadata"]["equations"] = [report.get("equation", "See report-specific reconciliation definition.")]
    return reports

def scenario_comparison(actual: dict, projected: dict) -> dict:
    keys = ["revenue", "variable_expense", "fixed_expense", "own_marketing_expense", "operating_profit", "net_profit"]
    return {k: {"actual": str(actual["income_statement"][k]), "projected": str(projected["income_statement"][k]),
                "variance": str(cash(projected["income_statement"][k] - actual["income_statement"][k]))}
            for k in keys}

def make_decision(state: dict, *, alternatives: list, report_ids: list, student_prediction: str,
                  calculation: str, visual_id: str, chosen_action: str, owner: str, checker: str,
                  expected_outcome: str, reflection: str = "") -> dict:
    if not alternatives or not chosen_action.strip(): raise ValueError("Decision requires alternatives and a chosen action.")
    d = {"decision_id": str(uuid.uuid4()), "snapshot_id": state["snapshot_id"], "alternatives": alternatives,
         "report_ids": report_ids, "student_prediction": student_prediction, "calculation": calculation,
         "visual_id": visual_id, "chosen_action": chosen_action, "owner": owner, "checker": checker,
         "approval": "pending", "expected_outcome": expected_outcome, "actual_outcome": "", "reflection": ""}
    state.setdefault("decisions", []).append(d)
    return d

def approve_decision(state: dict, decision_id: str, *, apply_changes: dict | None = None) -> dict:
    d = next((x for x in state.get("decisions", []) if x["decision_id"] == decision_id), None)
    if d is None: raise ValueError("Decision not found.")
    if d["approval"] != "pending": raise ValueError("Decision is no longer pending.")
    before = _snapshot(state)
    if apply_changes: _apply_allowed_changes(state, apply_changes)
    state["state_version"] += 1
    d["approval"] = "approved"
    d["before_state"] = before
    d["after_state"] = _snapshot(state)
    return d

def decision_memo(decision: dict) -> str:
    return "# Decision Memo\n\n" + "\n".join([
        f"- Decision ID: {decision['decision_id']}", f"- Snapshot ID: {decision['snapshot_id']}",
        f"- Linked reports: {', '.join(decision.get('report_ids', [])) or 'None'}",
        f"- Alternatives: {json.dumps(decision.get('alternatives', []), ensure_ascii=False)}",
        f"- Student prediction: {decision.get('student_prediction','')}",
        f"- Calculation: {decision.get('calculation','')}", f"- Visual: {decision.get('visual_id','')}",
        f"- Chosen action: {decision.get('chosen_action','')}", f"- Owner / checker: {decision.get('owner','')} / {decision.get('checker','')}",
        f"- Approval: {decision.get('approval','')}", f"- Expected outcome: {decision.get('expected_outcome','')}",
        f"- Actual outcome: {decision.get('actual_outcome','')}", f"- Reflection: {decision.get('reflection','')}"
    ]) + "\n"
