# SPDX-License-Identifier: AGPL-3.0-or-later
"""Comprehensive regression & security test suite for One Big Backend fixes & Bridge 2 scaffolds."""

from __future__ import annotations

import ctypes
import importlib.util
import io
import os
import re
import runpy
import sqlite3
import sys
import tempfile
import zipfile
from unittest import mock

import pytest

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)


def _load_app_module(subdir: str, mod_name: str, env_overrides: dict | None = None):
    mod_dir = os.path.join(ROOT_DIR, subdir)
    saved_env = {}
    if env_overrides:
        for k, v in env_overrides.items():
            saved_env[k] = os.environ.get(k)
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    try:
        sys.path = [p for p in sys.path if "obb-" not in p]
        sys.path.insert(0, mod_dir)
        if ROOT_DIR not in sys.path:
            sys.path.insert(1, ROOT_DIR)
        if "db" in sys.modules:
            del sys.modules["db"]
        spec = importlib.util.spec_from_file_location(mod_name, os.path.join(mod_dir, "app.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        mod.app.root_path = mod_dir
        return mod
    finally:
        for k, old in saved_env.items():
            if old is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = old


# ==============================================================================
# 1. DOCKERFILE & PACKAGING
# ==============================================================================

def test_scheduling_dockerfile_copies_bayesian_queue():
    df_path = os.path.join(ROOT_DIR, "obb-scheduling", "Dockerfile")
    text = open(df_path, encoding="utf-8").read()
    assert "COPY bayesian_queue.py ." in text
    assert "obb_security.py" in text
    assert "obb_api.py" in text


# ==============================================================================
# 2. BAYESIAN QUEUE: 14x REDUNDANT MC ELIMINATED + SAKASEGAWA M/G/c W_q
# ==============================================================================

def test_bayesian_queue_single_mc_pass_and_sakasegawa_wq():
    import bayesian_queue as bq

    # Exact Pollaczek-Khinchine reduction at c=1
    cs2 = bq.weibull_squared_cv(0.80)
    assert cs2 > 1.0  # heavy-tailed k < 1 -> C_S^2 > 1
    mean_s = 6.0
    rho = 0.75
    wq_c1 = bq.sakasegawa_wait_minutes(mean_s, rho, 1, cs2)
    pk_exact = mean_s * ((1.0 + cs2) / 2.0) * (rho / (1.0 - rho))
    assert abs(wq_c1 - pk_exact) < 1e-12

    # Multi-channel scaling strictly decreases wait time as c increases for fixed rho
    waits = [bq.sakasegawa_wait_minutes(mean_s, 0.80, c, cs2) for c in range(1, 9)]
    for i in range(len(waits) - 1):
        assert waits[i + 1] < waits[i]

    # Saturated returns inf
    assert bq.sakasegawa_wait_minutes(mean_s, 1.0, 2, cs2) == float("inf")
    assert bq.sakasegawa_wait_minutes(mean_s, 0.5, 0, cs2) == float("inf")

    # Verify evaluate_window_mgc invokes sample_mgc_unit_load_mc ONCE (no 14x loop)
    with mock.patch.object(
        bq, "sample_mgc_unit_load_mc", wraps=bq.sample_mgc_unit_load_mc
    ) as spy:
        rep = bq.evaluate_window_mgc(
            window_label="Friday Rush",
            day=4,
            start_minutes=1200,
            end_minutes=1380,
            scheduled_staff_c=1,
            bill56_min_staff=2,
            observed_hourly_arrivals=[14, 16, 15, 18, 13, 17],
            weibull_k=0.80,
            weibull_scale_mins=5.5,
        )
        assert spy.call_count == 1
        assert rep.status_badge == "BILL56_AND_QUEUE_CRITICAL"
        assert rep.recommended_optimal_c >= 2
        assert rep.weibull_cs2 == pytest.approx(cs2)
        assert rep.expected_wait_mins is None  # rho > 1.0 at c=1
        assert rep.recommended_wait_mins is not None and rep.recommended_wait_mins > 0.0

    # Empty observed arrivals should not crash with ZeroDivisionError
    rep_empty = bq.evaluate_window_mgc("Empty", 0, 540, 600, 2, 1, [], 1.0, 4.0)
    assert rep_empty.arrival_rate_per_hr > 0.0


# ==============================================================================
# 3. SEMANTIC GIT & ONTOLOGY ADAPTERS
# ==============================================================================

def test_semantic_git_single_branch_clobber_batch_checkout_and_xlsx(tmp_path):
    from obbe_semantic_git import (
        FormatSpecificNormalizer,
        OneBigBackEndHub,
        SemanticCellAtom,
        SemanticGitEngine,
    )

    # Cached sha256 on frozen dataclass
    atom = SemanticCellAtom("Sheet1", "SKU-1", "Total", 100.0, "=Qty*Price", "formula")
    h1 = atom.sha256
    h2 = atom.sha256
    assert h1 == h2 and "_sha256_cache" in atom.__dict__

    # Single-branch formula clobber in Case 2 (only theirs changed) & Case 3 (only ours changed)
    base = FormatSpecificNormalizer.from_table_rows(
        "Inv",
        [{"SKU": "A", "Qty": 10, "Total": 50.0}],
        "SKU",
        {("A", "Total"): "=Qty*5"},
    )
    clobbered = FormatSpecificNormalizer.from_table_rows(
        "Inv",
        [{"SKU": "A", "Qty": 10, "Total": 999.0}],
        "SKU",
        {},  # formula dropped!
    )
    res_theirs = SemanticGitEngine.three_way_merge(base, base, clobbered)
    assert res_theirs.status == "CONFLICT_REQUIRES_NODE_0_CONSENT"
    assert len(res_theirs.conflicts) == 1
    assert res_theirs.conflicts[0].conflict_kind == "FORMULA_CLOBBERED_BY_HARDCODE"
    assert res_theirs.merged_state["Inv::A::Total"].formula_ast == "=Qty*5"

    res_ours = SemanticGitEngine.three_way_merge(base, clobbered, base)
    assert res_ours.status == "CONFLICT_REQUIRES_NODE_0_CONSENT"
    assert len(res_ours.conflicts) == 1
    assert res_ours.conflicts[0].conflict_kind == "FORMULA_CLOBBERED_BY_HARDCODE"

    # Batched checkout (no N+1) + WAL + indexes
    db_file = str(tmp_path / "semgit.db")
    hub = OneBigBackEndHub(db_file)
    mode = hub.conn.execute("PRAGMA journal_mode").fetchone()[0].lower()
    assert mode == "wal"
    idxs = {
        r[0]
        for r in hub.conn.execute(
            "SELECT name FROM sqlite_master WHERE type='index' AND name LIKE 'idx_%'"
        ).fetchall()
    }
    assert "idx_commits_tenant_branch" in idxs and "idx_atoms_table_row" in idxs

    big_rows = [{"SKU": f"SKU-{i:03d}", "Qty": i, "Price": 2.5} for i in range(100)]
    big_state = FormatSpecificNormalizer.from_table_rows("Big", big_rows, "SKU")
    chash = hub.commit_state("t1", "main", "tester", "100 rows", big_state)

    select_count = 0

    def _trace(sql: str):
        nonlocal select_count
        if sql.strip().upper().startswith("SELECT"):
            select_count += 1

    hub.conn.set_trace_callback(_trace)
    rebuilt = hub.checkout_state(chash)
    hub.conn.set_trace_callback(None)
    assert len(rebuilt) == len(big_state)
    assert select_count <= 3, f"Expected batched checkout (<=3 SELECTs), got {select_count}"
    hub.conn.close()

    # Multi-sheet + rich-text <si> + inlineStr XLSX parsing
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(
            "xl/workbook.xml",
            """<?xml version="1.0" encoding="UTF-8"?>
            <workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"
                      xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
              <sheets>
                <sheet name="Inventory" sheetId="1" r:id="rId1"/>
                <sheet name="Pricing" sheetId="2" r:id="rId2"/>
              </sheets>
            </workbook>""",
        )
        zf.writestr(
            "xl/_rels/workbook.xml.rels",
            """<?xml version="1.0" encoding="UTF-8"?>
            <Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
              <Relationship Id="rId1" Target="worksheets/sheet1.xml"/>
              <Relationship Id="rId2" Target="worksheets/sheet2.xml"/>
            </Relationships>""",
        )
        # First <si> has TWO <t> rich-text runs; second <si> has one <t>
        zf.writestr(
            "xl/sharedStrings.xml",
            """<?xml version="1.0" encoding="UTF-8"?>
            <sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
              <si><r><t>Organic </t></r><r><t>Flour</t></r></si>
              <si><t>Cultured Butter</t></si>
            </sst>""",
        )
        zf.writestr(
            "xl/worksheets/sheet1.xml",
            """<?xml version="1.0" encoding="UTF-8"?>
            <worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
              <sheetData>
                <row r="1">
                  <c r="A1" t="s"><v>0</v></c>
                  <c r="B1" t="s"><v>1</v></c>
                  <c r="C1" t="inlineStr"><is><t>InlineNote</t></is></c>
                </row>
              </sheetData>
            </worksheet>""",
        )
        zf.writestr(
            "xl/worksheets/sheet2.xml",
            """<?xml version="1.0" encoding="UTF-8"?>
            <worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
              <sheetData>
                <row r="2">
                  <c r="A2"><f>SUM(B2:B5)</f><v>42</v></c>
                </row>
              </sheetData>
            </worksheet>""",
        )
    xlsx_bytes = buf.getvalue()
    inv_atoms = FormatSpecificNormalizer.from_xlsx_bytes(xlsx_bytes, sheet_name="Inventory")
    assert inv_atoms["Inventory::Row_1::Col_A"].raw_value == "Organic Flour"
    assert inv_atoms["Inventory::Row_1::Col_B"].raw_value == "Cultured Butter"
    assert inv_atoms["Inventory::Row_1::Col_C"].raw_value == "InlineNote"

    all_atoms = FormatSpecificNormalizer.from_xlsx_bytes(xlsx_bytes, sheet_name=None)
    assert "Inventory::Row_1::Col_A" in all_atoms
    assert all_atoms["Pricing::Row_2::Col_A"].formula_ast == "=SUM(B2:B5)"

    with pytest.raises(ValueError, match="exceeds safety limit"):
        FormatSpecificNormalizer.from_xlsx_bytes(xlsx_bytes, max_uncompressed_bytes=10)


def test_kuzu_cypher_escaping_parameterization_and_rogue_edge_delete():
    from obbe_ontology_adapters import KuzuCypherUndoAdapter

    clean = KuzuCypherUndoAdapter.from_cypher_triples(
        "G",
        [
            {
                "edge_id": "E1",
                "subject": "Node'A}) MATCH (n) DETACH DELETE n //",
                "predicate": "SAFE_REL",
                "object": "NodeB",
                "property_val": "val'with$obj",
                "constraint_rule": "=CHECK('x')",
            }
        ],
    )
    bad = KuzuCypherUndoAdapter.from_cypher_triples(
        "G",
        [
            {
                "edge_id": "E1",
                "subject": "Node'A}) MATCH (n) DETACH DELETE n //",
                "predicate": "SAFE_REL",
                "object": "NodeB",
                "property_val": "CORRUPTED",
                "constraint_rule": None,
            },
            {
                "edge_id": "ROGUE_EDGE_99",
                "subject": "Attacker",
                "predicate": "INJECTED",
                "object": "Vault",
                "property_val": "1",
                "constraint_rule": None,
            },
        ],
    )
    plan = KuzuCypherUndoAdapter.compile_parameterized_inverse_cypher_rollback(bad, clean)
    assert any("DELETE r;" in q and p["edge_id"] == "ROGUE_EDGE_99" for q, p in plan)
    assert any("$subj" in q and p["val"] == "val'with$obj" for q, p in plan)

    stmts = KuzuCypherUndoAdapter.compile_inverse_cypher_rollback(bad, clean)
    assert any("DELETE r;" in s and "ROGUE_EDGE_99" in s for s in stmts)
    merge_stmt = [s for s in stmts if s.startswith("MERGE")][0]
    # Single quote escaped and $obj inside value NOT expanded
    assert "Node\\'A})" in merge_stmt
    assert "val\\'with$obj" in merge_stmt


# ==============================================================================
# 4. OBB PRIMITIVES: DELTA UNDO, PII VALUE SCANNER, & MORSE HOOK
# ==============================================================================

def test_obb_primitives_delta_undo_pii_value_scan_and_morse_hook():
    from obb_primitives import (
        LadyzhenskayaViscosityArrestError,
        ObbSafetyFloor,
        ObbSevenDimensionalEscrowEngine,
        ObbUndoEngine,
        TRIAD_MORSE_GLINT_REJECTED,
        TRIAD_MORSE_STEP_MANEUVER,
        TriadMorseStateC,
        TwiftMessageBus,
        evaluate_velocity_morse_gate,
    )

    # Exact 64-byte ABI alignment with triad_core.h
    assert ctypes.sizeof(TriadMorseStateC) == 64

    # PII SafetyFloor catches compound keys AND raw values hidden in benign keys
    floor = ObbSafetyFloor()
    assert floor.scan_violations({"user_email": "hidden"})
    assert floor.scan_violations({"driver_phone": "123"})
    assert floor.scan_violations({"memo": "reach me at alice@example.com"})
    assert floor.scan_violations({"notes": "call 204-555-0199 now"})
    assert floor.scan_violations({"comment": "SSN 123-45-6789"})
    assert floor.scan_violations({"comment": "SIN 123-456-789"})
    assert floor.scan_violations({"clean_note": "TWIFT://wpg.rider.viv.01 paid $28.50"}) == []

    # Multi-step delta+checkpoint undo (O(T) storage + proper repeated undo)
    undo = ObbUndoEngine({"count": 0, "log": []}, checkpoint_interval=16)
    for i in range(1, 50):
        st = undo.current_state
        st["count"] = i
        st["log"].append(f"ev-{i}")
        undo.commit(f"STEP_{i}", st)
    assert len(undo._checkpoints) == 4  # indices 0, 16, 32, 48
    assert undo._deltas[5]["set"]["log"]["__delta__"] == "list_append"
    assert len(undo._deltas[5]["set"]["log"]["items"]) == 1

    # Repeated undo() steps backward cleanly instead of looping on -2
    s_prev1 = undo.undo()
    assert s_prev1.state_copy["count"] == 48
    s_prev2 = undo.undo()
    assert s_prev2.state_copy["count"] == 47
    assert undo.ledger.verify_chain() is True

    # Dispute hold & tax_sweep_pct bounds enforcement in TwiftMessageBus
    bus = TwiftMessageBus()
    bus.register_identity("TWIFT://r1", "Rider", "RIDER_REQUESTER", "ANCHOR-1", "c/r1", True, 5)
    bus.register_identity("TWIFT://w1", "Worker", "CONTRACT_WORKER", "ANCHOR-2", "c/w1", True, 5)
    bus.escrow_engine.undo_engine._current_state["books"]["TWIFT://r1"] = 500.0
    bus.escrow_engine.undo_engine._current_state["twift_bonds"]["TWIFT://r1"]["LIQUID_TREASURY"] = 100.0
    terms = {"rate": "50.00"}
    bus.initiate_booking("B-DISP", "TWIFT://r1", "TWIFT://w1", 50.0, 5.0, "test", "v1", terms)
    bus.attest_fulfillment("B-DISP", "TWIFT://r1", "Damaged item", disputed=True)
    with pytest.raises(RuntimeError, match="DISPUTE_DECIDABLE_HOLD"):
        bus.settle_booking("B-DISP", "TWIFT://r1", "v1", terms)

    # Bridge 2: EarthSnail / Triad-Core Morse hook in apply_ladyzhenskaya_viscosity
    glint_series = [0.1, 0.1, 0.12, 0.09, 4.5, 0.11]
    glint_res = evaluate_velocity_morse_gate(glint_series)
    assert glint_res["gate_status"] == TRIAD_MORSE_GLINT_REJECTED
    assert glint_res["glints_rejected"] >= 1
    nu_safe = ObbSevenDimensionalEscrowEngine.apply_ladyzhenskaya_viscosity(
        velocity_series=glint_series
    )
    assert nu_safe < 2.0  # 1-sample glint did NOT false-arrest!

    step_series = [0.1, 0.1, 0.1, 0.1, 4.2, 4.5]
    step_res = evaluate_velocity_morse_gate(step_series)
    assert step_res["gate_status"] == TRIAD_MORSE_STEP_MANEUVER
    assert step_res["steps_detected"] >= 1
    with pytest.raises(LadyzhenskayaViscosityArrestError):
        ObbSevenDimensionalEscrowEngine.apply_ladyzhenskaya_viscosity(
            velocity_series=step_series
        )


# ==============================================================================
# 5. FORTCHUCK BRIDGE 2 PROJECTION & OBB-SCHEDULING ATOMIC UNDO + CSRF + API
# ==============================================================================

def test_fortchuck_linear_box_exact_fallback():
    from obb_api import fortchuck_project_linear_box

    z = [35.0, 25.0, 42.0, 18.0]
    lo = [20.0, 10.0, 30.0, 10.0]
    hi = [40.0, 40.0, 40.0, 35.0]
    wages = [22.0, 18.0, 25.0, 16.0]
    budget = 2200.0
    w, nu, backend = fortchuck_project_linear_box(z, lo, hi, wages, budget)
    assert backend in ("fortchuck_python", "fortchuck_ctypes", "pure_python_exact")
    for wi, li, ui in zip(w, lo, hi):
        assert li - 1e-12 <= wi <= ui + 1e-12
    assert abs(sum(ai * wi for ai, wi in zip(wages, w)) - budget) < 1e-10

    with pytest.raises(ValueError, match="Infeasible"):
        fortchuck_project_linear_box(z, lo, hi, wages, 999999.0)


def test_scheduling_atomic_undo_preserves_swaps_swap_commit_csrf_and_api(tmp_path):
    db_file = str(tmp_path / "sched.db")
    sched_dir = os.path.join(ROOT_DIR, "obb-scheduling")
    os.environ["OBB_DB"] = db_file
    os.environ.pop("OBB_SECRET", None)
    sys.path = [p for p in sys.path if "obb-" not in p]
    sys.path.insert(0, sched_dir)
    if "db" in sys.modules:
        del sys.modules["db"]
    runpy.run_path(os.path.join(sched_dir, "seed.py"), run_name="__main__")
    mod = _load_app_module("obb-scheduling", "sched_hardening_test", {"OBB_DB": db_file})

    # Secret key is ephemeral random (never public hardcoded dev key)
    assert mod.app.secret_key != "obb-prototype-dev-key"
    assert len(mod.app.secret_key) >= 32

    # SQLite WAL + indexes verified
    with mod.app.app_context():
        assert mod.d.q1("PRAGMA journal_mode")[0].lower() == "wal"
        idxs = {
            r[0]
            for r in mod.d.q(
                "SELECT name FROM sqlite_master WHERE type='index' AND name LIKE 'idx_%'"
            )
        }
        assert "idx_shifts_shop_week_day" in idxs and "idx_swaps_shift" in idxs

    # Test CSRF protection enabled
    mod.app.config["TESTING"] = False
    mod.app.config["CSRF_ENABLED"] = True
    c = mod.app.test_client()

    # POST without CSRF token -> 403
    r_no_csrf = c.post("/login", data={"username": "marleen", "password": "demo-pass"})
    assert r_no_csrf.status_code == 403

    # GET login page injects hidden _csrf_token
    r_login_page = c.get("/login")
    m = re.search(r'name="_csrf_token"\s+value="([^"]+)"', r_login_page.get_data(as_text=True))
    assert m is not None
    tok = m.group(1)

    # POST with wrong token -> 403
    assert c.post("/login", data={"username": "marleen", "password": "demo-pass", "_csrf_token": "bad"}).status_code == 403

    # POST with valid token -> 302 login success
    r_ok = c.post("/login", data={"username": "marleen", "password": "demo-pass", "_csrf_token": tok})
    assert r_ok.status_code == 302

    # Switch to TESTING for functional workflow checks
    mod.app.config["CSRF_ENABLED"] = False
    mod.app.config["TESTING"] = True

    # Verify /api/v1/health, /api/v1/coop/summary, /api/v1/shop/1/forecast
    r_h = c.get("/api/v1/health")
    assert r_h.status_code == 200 and r_h.get_json()["sqlite_journal_mode"] == "wal"
    r_coop = c.get("/api/v1/coop/summary")
    assert r_coop.status_code == 200 and len(r_coop.get_json()["shops"]) == 4
    r_fc = c.get("/api/v1/shop/1/forecast")
    assert r_fc.status_code == 200 and len(r_fc.get_json()["windows"]) >= 1
    assert "weibull_cs2" in r_fc.get_json()["windows"][0]
    assert c.get("/api/v1/shop/2/forecast").status_code == 403

    # Verify clear_week -> undo preserves exact shift IDs AND swap_requests (no CASCADE loss!)
    with mod.app.app_context():
        orig_swaps = mod.d.q("SELECT id, shift_id, status FROM swap_requests WHERE shop_id=1 ORDER BY id")
        orig_shift_ids = [r["id"] for r in mod.d.q("SELECT id FROM shifts WHERE shop_id=1 AND week=0 ORDER BY id")]
        assert len(orig_swaps) >= 1

    c.post("/shop/1/schedule/clear", data={"week": "0"})
    c.post("/shop/1/schedule/undo", data={"week": "0"})
    with mod.app.app_context():
        restored_shift_ids = [r["id"] for r in mod.d.q("SELECT id FROM shifts WHERE shop_id=1 AND week=0 ORDER BY id")]
        restored_swaps = mod.d.q("SELECT id, shift_id, status FROM swap_requests WHERE shop_id=1 ORDER BY id")
        assert restored_shift_ids == orig_shift_ids
        assert [dict(r) for r in restored_swaps] == [dict(r) for r in orig_swaps]

        # Verify approve_swap logs to schedule_commits and is undoable
        pending = mod.d.q1("SELECT * FROM swap_requests WHERE shop_id=1 AND status='pending' LIMIT 1")
        assert pending is not None
        orig_emp = mod.d.q1("SELECT employee_id FROM shifts WHERE id=?", (pending["shift_id"],))["employee_id"]

    c.post(f"/shop/1/swaps/{pending['id']}/approve")
    with mod.app.app_context():
        swap_commit = mod.d.q1(
            "SELECT * FROM schedule_commits WHERE shop_id=1 AND action_kind='swap_approve' ORDER BY id DESC LIMIT 1"
        )
        assert swap_commit is not None
        new_emp = mod.d.q1("SELECT employee_id FROM shifts WHERE id=?", (pending["shift_id"],))["employee_id"]
        assert new_emp == pending["to_employee_id"]

    c.post("/shop/1/schedule/undo", data={"week": "0"})
    with mod.app.app_context():
        reverted_emp = mod.d.q1("SELECT employee_id FROM shifts WHERE id=?", (pending["shift_id"],))["employee_id"]
        assert reverted_emp == orig_emp


# ==============================================================================
# 6. GRANTS IDOR + WAL + API, LIBRARY/UNDO/SAFETY/HUB XSS + ATOMIC + API
# ==============================================================================

def test_grants_idor_wal_and_api(tmp_path):
    db_file = str(tmp_path / "grants.db")
    mod = _load_app_module("obb-grants", "grants_hardening_test", {"OBB_DB": db_file})
    mod.app.config["TESTING"] = True
    c = mod.app.test_client()

    with mod.app.app_context():
        assert mod.d.q1("PRAGMA journal_mode")[0].lower() == "wal"
        ta = mod.d.run("INSERT INTO tenants (name, kind) VALUES (?,?)", ("T-A", "shop"))
        tb = mod.d.run("INSERT INTO tenants (name, kind) VALUES (?,?)", ("T-B", "shop"))
        opp_b = mod.d.run(
            "INSERT INTO opportunities (tenant_id, title, status) VALUES (?,?,?)",
            (tb, "Secret B Opp", "researching"),
        )
        app_b = mod.d.run(
            "INSERT INTO applications (tenant_id, title, status) VALUES (?,?,?)",
            (tb, "Secret B App", "drafting"),
        )
        sec_b = mod.d.run(
            "INSERT INTO app_sections (application_id, position, heading, body) VALUES (?,?,?,?)",
            (app_b, 0, "Summary", "Keep safe"),
        )

    # IDOR 1: Tenant A cannot attach/mutate Tenant B's opportunity
    r1 = c.post(f"/t/{ta}/apps/new", data={"title": "Hijack", "opportunity_id": str(opp_b)})
    assert r1.status_code == 403
    with mod.app.app_context():
        assert mod.d.q1("SELECT status FROM opportunities WHERE id=?", (opp_b,))["status"] == "researching"

    # IDOR 2: Tenant A cannot delete Tenant B's section
    r2 = c.post(f"/t/{ta}/apps/{app_b}/section/{sec_b}/delete")
    assert r2.status_code == 403
    with mod.app.app_context():
        assert mod.d.q1("SELECT id FROM app_sections WHERE id=?", (sec_b,)) is not None

    # API v1 health & coop summary
    assert c.get("/api/v1/health").get_json()["sqlite_journal_mode"] == "wal"
    assert c.get("/api/v1/coop/summary").status_code == 200


def test_library_undo_safety_hub_xss_atomic_and_api(tmp_path):
    # 1. obb-library XSS + atomic rollback + WAL + /api/v1
    lib_mod = _load_app_module(
        "obb-library", "lib_hardening_test", {"OBB_LIBRARY_DB": str(tmp_path / "lib.db")}
    )
    lib_mod.app.config["TESTING"] = True
    lc = lib_mod.app.test_client()
    xss_payload = '"><script>alert(1)</script>'
    r_q = lc.get(f"/lib/1?q={xss_payload}")
    assert b"<script>alert(1)</script>" not in r_q.data
    assert b"&lt;script&gt;alert(1)&lt;/script&gt;" in r_q.data

    lc.post("/lib/1/books/add", data={"call_number": "X-1", "title": "<img src=x onerror=alert(1)>", "author": "<b>Bob</b>"})
    r_emb = lc.get("/lib/1/embed")
    assert b"<img src=x onerror=alert(1)>" not in r_emb.data
    assert b"&lt;img src=x onerror=alert(1)&gt;" in r_emb.data

    # Atomic rollback check: malformed snapshot triggers rollback, preserving books!
    with lib_mod.app.app_context():
        before_cnt = lib_mod.q1("SELECT COUNT(*) c FROM books WHERE library_id=1")["c"]
        with pytest.raises(Exception):
            lib_mod._restore_library(1, {"books": [{"id": 999}], "loans": []})
        after_cnt = lib_mod.q1("SELECT COUNT(*) c FROM books WHERE library_id=1")["c"]
        assert after_cnt == before_cnt
        assert lib_mod.q1("PRAGMA journal_mode")[0].lower() == "wal"

    assert lc.get("/api/v1/health").get_json()["sqlite_journal_mode"] == "wal"
    assert lc.get("/api/v1/libraries/1/books").status_code == 200

    # 2. obb-undo XSS + WAL + /api/v1
    undo_mod = _load_app_module(
        "obb-undo", "undo_hardening_test", {"OBB_UNDO_DB": str(tmp_path / "undo.db")}
    )
    undo_mod.app.config["TESTING"] = True
    uc = undo_mod.app.test_client()
    with undo_mod.app.app_context():
        assert undo_mod.q1("PRAGMA journal_mode")[0].lower() == "wal"
        undo_mod.run("UPDATE datasets SET name=? WHERE id=1", ("<script>xss()</script>",))
    r_u = uc.get("/ds/1")
    assert b"<script>xss()</script>" not in r_u.data
    assert b"&lt;script&gt;xss()&lt;/script&gt;" in r_u.data
    assert uc.get("/api/v1/health").get_json()["sqlite_journal_mode"] == "wal"
    assert uc.get("/api/v1/datasets").status_code == 200

    # 3. obb-safety-floor XSS + author guardrail + WAL + /api/v1
    safe_mod = _load_app_module(
        "obb-safety-floor", "safety_hardening_test", {"OBB_SAFETY_DB": str(tmp_path / "safe.db")}
    )
    safe_mod.app.config["TESTING"] = True
    sc = safe_mod.app.test_client()
    r_auth_block = sc.post(
        "/board/1/lesson/1/edit",
        data={
            "author": "https://evil.example/tracker",
            "classroom_scenario": "Clean scenario",
            "parent_dinner_script": "Clean script",
        },
        follow_redirects=True,
    )
    assert b"Blocked by Cybersafety Guardrail" in r_auth_block.data

    r_ta = sc.post(
        "/board/1/lesson/1/edit",
        data={
            "author": "Trustee",
            "classroom_scenario": "Safe </textarea><b>bold</b>",
            "parent_dinner_script": "Safe script",
        },
        follow_redirects=True,
    )
    assert b"</textarea><b>bold</b>" not in r_ta.data
    assert b"&lt;/textarea&gt;&lt;b&gt;bold&lt;/b&gt;" in r_ta.data
    assert sc.get("/api/v1/health").get_json()["sqlite_journal_mode"] == "wal"
    assert sc.get("/api/v1/boards").status_code == 200

    # 4. obb_hub /escrow XSS + /blast proxy guard + /api/v1
    import obb_hub

    obb_hub.app.config["TESTING"] = True
    hc = obb_hub.app.test_client()
    assert hc.get("/api/v1/health").status_code == 200
    assert hc.get("/api/v1/modules").status_code == 200
    assert hc.get("/api/v1/twift/camt053").get_json()["iso_schema"] == "twift.camt.053.001.10"
    assert hc.get("/blast", headers={"X-Forwarded-For": "203.0.113.9"}).status_code == 403
    assert obb_hub.app.secret_key != "obb-prototype-dev-key"
