import json
from decimal import Decimal
from pathlib import Path
import pandas as pd
import pytest

from app import default_state, simulate_month, add_run, snapshot_for_export, validate_snapshot, load_snapshot_json
from stage2 import (campaign_cost, create_campaign, compare_variants, launch_campaign,
                    import_recommendation_json, approve_recommendation, build_reconciled_reports,
                    make_decision, approve_decision, decision_memo)

FIXTURE = Path(__file__).resolve().parents[1] / "sample_data" / "monthly_fixture.csv"

def fixture_state():
    state = default_state()
    cash, stock = Decimal("5000"), 100
    for _, row in pd.read_csv(FIXTURE).iterrows():
        result = simulate_month(requested=int(row.requested), capacity=int(row.capacity_override),
            opening_stock_units=stock, restock_units=0, price=120, component_unit_cost=30,
            variable_per_unit=65, fixed_cost=600, ad_cost=int(row.ad_cost), opening_cash=cash,
            day=f"{row.month}-01", run_id=f"stage2-fixture-{row.month}")
        add_run(state, result)
        cash, stock = result["ending_cash"], result["ending_stock_units"]
    return state

def test_report_center_reconciles_three_month_fixture():
    s = fixture_state()
    r = build_reconciled_reports(s)
    assert r["cash_flow"]["closing_cash"] == Decimal("10070.00")
    assert r["inventory_capacity"]["ending_stock"] == 18
    assert r["inventory_capacity"]["inventory_value"] == Decimal("540.00")
    assert r["income_statement"]["operating_profit"] == Decimal("2610.00")
    assert r["income_statement"]["net_profit"] == Decimal("2610.00")
    assert r["balance_sheet"]["reconciles"] is True
    assert r["inventory_capacity"]["stock_reconciles"] is True
    assert r["inventory_capacity"]["units_reconcile"] is True

def test_campaign_formula_and_no_automatic_demand_lift_or_expense():
    s = default_state()
    c = create_campaign(s, name="A/B message test", offering_id="robot-kit", variant="A",
        design_hours=2, hourly_rate=25, assets=10, print_quantity=100, print_unit_cost="0.20",
        distribution=5, placement=15, prospects=50, purchases=5)
    assert campaign_cost(c) == Decimal("100.00")
    assert c["approval_status"] == "pending"
    assert c["conversion_rate"] == 0.1
    assert len(s["ledger"]) == 0
    c["approval_status"] = "approved"
    assert len(s["ledger"]) == 0
    assert s["controls"]["D0"] == 40
    launch_campaign(s, c["campaign_id"], day="2027-01-01")
    assert len(s["ledger"]) == 1
    with pytest.raises(ValueError, match="already launched"):
        launch_campaign(s, c["campaign_id"], day="2027-01-01")
    assert compare_variants([c])["A"]["purchases"] == 5

def valid_recommendation(s):
    return {"team_id":"ROB-POWER","pathway_id":"ROB-2","role":"analyst",
        "snapshot_id":s["snapshot_id"],"state_version":s["state_version"],
        "question":"Should price be adjusted?","evidence":["fictional baseline"],"method":"scenario analysis",
        "results":{"suggested_price":"125"},"alternatives":["keep","test"],"uncertainty":"medium",
        "proposed_changes":{"controls":{"base_price":"125.00"}},"checks_needed":["review demand assumptions"],
        "approval_status":"pending"}

def test_recommendation_rejects_wrong_team_and_stale_version_then_holds_valid_pending():
    s = default_state()
    rec = valid_recommendation(s)
    rec["team_id"] = "OTHER"
    with pytest.raises(ValueError, match="Team mismatch"): import_recommendation_json(json.dumps(rec), s)
    rec = valid_recommendation(s)
    rec["state_version"] = 0
    with pytest.raises(ValueError, match="Stale state_version"): import_recommendation_json(json.dumps(rec), s)
    rec = valid_recommendation(s)
    pending = import_recommendation_json(json.dumps(rec), s)
    assert pending["approval_status"] == "pending"
    assert s["controls"]["base_price"] == "120.00"
    ledger_before = list(s["ledger"])
    approve_recommendation(s, pending["recommendation_id"])
    assert s["state_version"] == 2
    assert s["controls"]["base_price"] == "125.00"
    assert s["ledger"] == ledger_before

def test_decision_memo_captures_before_after_and_increments_version_once():
    s = default_state()
    result = simulate_month(requested=2, capacity=2, opening_stock_units=5, restock_units=0,
                            price=120, run_id="decision-run")
    add_run(s, result)
    ledger_before = list(s["ledger"])
    d = make_decision(s, alternatives=["hold","change"], report_ids=["report-123"],
        student_prediction="Sales remain capacity-limited.", calculation="2 × $120 = $240",
        visual_id="profit-curve-1", chosen_action="Hold price", owner="student", checker="peer",
        expected_outcome="Stable margin")
    approved = approve_decision(s, d["decision_id"])
    assert approved["approval"] == "approved"
    assert approved["before_state"]["state_version"] == 1
    assert approved["after_state"]["state_version"] == 2
    assert s["state_version"] == 2
    assert s["ledger"] == ledger_before
    memo = decision_memo(approved)
    assert "report-123" in memo and "Hold price" in memo

def test_report_metadata_is_versioned_and_equation_bearing():
    s = fixture_state()
    report = build_reconciled_reports(s)["income_statement"]
    assert report["metadata"]["snapshot_id"] == s["snapshot_id"]
    assert report["metadata"]["state_version"] == s["state_version"]
    assert report["metadata"]["report_id"]
    assert "Revenue" in report["equation"]


def test_add_on_offerings_have_separate_cost_capacity_and_duplicate_revenue_guard():
    from stage2 import default_offering_rules, record_offering_sale
    rules = default_offering_rules()
    assert rules["sensor-upgrade"]["unit"] == "upgrade"
    assert rules["repair-service"]["unit"] == "repair"
    assert rules["sensor-upgrade"]["unit_variable_cost"] is None
    s = default_state()
    sale = record_offering_sale(s, run_id="sensor-run-1", offering_id="sensor-upgrade",
        requested=10, unit_price=25, unit_variable_cost=8, capacity_units=4,
        day="2027-01-01", stock_units=3)
    assert sale["sold"] == 3
    assert sale["revenue"] == Decimal("75.00")
    assert sale["variable_expense"] == Decimal("24.00")
    with pytest.raises(ValueError, match="duplicate revenue"):
        record_offering_sale(s, run_id="sensor-run-1", offering_id="sensor-upgrade",
            requested=10, unit_price=25, unit_variable_cost=8, capacity_units=4,
            day="2027-01-01", stock_units=3)


def test_accepted_simulation_captures_before_after_without_recursive_history():
    s = default_state()
    r = simulate_month(requested=3, capacity=3, opening_stock_units=10, restock_units=0,
        price=120, opening_cash=5000, run_id="snapshotted-run")
    add_run(s, r)
    assert len(s["simulation_approvals"]) == 1
    entry = s["simulation_approvals"][0]
    assert entry["before_state"]["capacity"]["opening_stock_units"] == 100
    assert entry["after_state"]["capacity"]["opening_stock_units"] == 7
    assert entry["after_state"]["controls"]["opening_cash"] == "4655.00"
    assert "simulation_approvals" not in entry["after_state"]


def test_recommendation_can_propose_campaign_but_never_launches_it():
    s = default_state()
    rec = valid_recommendation(s)
    rec["proposed_changes"] = {"campaigns":[{
        "name":"Suggested launch test","offering_id":"robot-kit","variant":"B",
        "design_hours":"1","hourly_rate":"20","assets":"5","print_quantity":0,
        "print_unit_cost":"0","distribution":"0","placement":"0"
    }]}
    pending = import_recommendation_json(json.dumps(rec), s)
    approve_recommendation(s, pending["recommendation_id"])
    assert len(s["campaigns"]) == 1
    assert s["campaigns"][0]["approval_status"] == "pending"
    assert s["campaigns"][0]["launched"] is False
    assert len(s["ledger"]) == 0


def test_stage2_versioned_snapshot_save_load_round_trip():
    s = default_state()
    d = make_decision(s, alternatives=["keep","change"], report_ids=[], student_prediction="No change",
        calculation="baseline", visual_id="", chosen_action="Keep", owner="student", checker="peer",
        expected_outcome="Maintain baseline")
    approve_decision(s, d["decision_id"])
    payload = json.dumps(snapshot_for_export(s))
    imported = load_snapshot_json(payload, default_state(), replace_ledger=True)
    validate_snapshot(imported)
    assert imported["state_version"] == 2
    assert imported["decisions"][0]["approval"] == "approved"
