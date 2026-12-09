"""One Big Backend — Module 5: The Universal Undo Button (Freemium Web SaaS, Port 5060).

Turns the Universal Semantic Git Engine (obbe_semantic_git.py) into a live,
self-serve Freemium web application for Product Hunt and local small businesses:
- Tier 0 (Community Free Forever — $0/mo): 3 tracked sheets/tables, 30-day Git
  Time-Machine, 1-Click Undo, Formula-Clobber detection, zero hostage data.
- Tier 1 (Co-op Pro & Merge-Guard — $29/mo or Local Barter): Unlimited sheets,
  multi-manager 3-Way Auto-Merge (Sarah + Mike editing the same sheet), instant
  Formula-Clobber SMS/Email alerts, 1-year history.
- Tier 2 (Multi-Site Co-op Patron — $149/mo): Unlimited sites, compliance exports,
  and co-op patronage dividends that subsidize the Community Free Tier.
"""
import hashlib
import html as _html
import json
import os
import sqlite3
import sys
from datetime import datetime
from flask import Flask, g, jsonify, render_template_string, request, redirect, url_for, flash

# Import the core semantic git engine from parent directory
ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from obbe_semantic_git import (
    SemanticCellAtom,
    FormatSpecificNormalizer,
    SemanticGitEngine,
)
from obbe_ontology_adapters import (
    CANADIAN_ONTOLOGY_DIRECTORY,
    KuzuCypherUndoAdapter,
    OboOwlCurieShieldAdapter,
)
from obb_security import (
    resolve_secret_key,
    configure_session_cookies,
    configure_sqlite_wal,
    install_csrf_protection,
)
from obb_api import create_api_v1_blueprint

app = Flask(__name__)
app.secret_key = resolve_secret_key("obb-undo")
app.config["DB_PATH"] = os.environ.get(
    "OBB_UNDO_DB", os.path.join(os.path.dirname(__file__), "obb_undo.db")
)
configure_session_cookies(app)
install_csrf_protection(app)


@app.after_request
def _apply_undo_security_headers(response):
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'none'; frame-ancestors 'none'",
    )
    return response


def _esc(val) -> str:
    return _html.escape("" if val is None else str(val), quote=True)

FREEMIUM_TIERS = {
    "free": {
        "name": "Community Free Forever",
        "price_label": "$0 / month forever",
        "max_datasets": 3,
        "multi_player_merge": False,
        "badge": "FREE FOREVER",
    },
    "pro": {
        "name": "Co-op Pro (Multi-Manager Merge Guard)",
        "price_label": "$29 / month (or Local Co-op Barter)",
        "max_datasets": 999,
        "multi_player_merge": True,
        "badge": "CO-OP PRO",
    },
    "patron": {
        "name": "Multi-Site Co-op Patron",
        "price_label": "$149 / month (Subsidizes Community Commons)",
        "max_datasets": 9999,
        "multi_player_merge": True,
        "badge": "CO-OP PATRON",
    },
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS workspaces (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL,
  owner_note TEXT NOT NULL DEFAULT '',
  tier TEXT NOT NULL DEFAULT 'free',        -- 'free', 'pro', 'patron'
  formulas_saved INTEGER NOT NULL DEFAULT 0,
  undos_performed INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS datasets (
  id INTEGER PRIMARY KEY,
  workspace_id INTEGER NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
  name TEXT NOT NULL,
  format_kind TEXT NOT NULL DEFAULT 'spreadsheet', -- 'spreadsheet', 'json'
  primary_key_col TEXT NOT NULL DEFAULT 'SKU',
  head_commit_hash TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS undo_commits (
  id INTEGER PRIMARY KEY,
  commit_hash TEXT NOT NULL,
  dataset_id INTEGER NOT NULL REFERENCES datasets(id) ON DELETE CASCADE,
  author TEXT NOT NULL,
  message TEXT NOT NULL,
  merkle_root TEXT NOT NULL,
  atoms_json TEXT NOT NULL,                 -- serialized SemanticCellAtom dict
  formulas_clobbered INTEGER NOT NULL DEFAULT 0,
  created TEXT NOT NULL,
  reverted INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_datasets_workspace ON datasets(workspace_id, id);
CREATE INDEX IF NOT EXISTS idx_undo_commits_ds_id ON undo_commits(dataset_id, id DESC);
CREATE INDEX IF NOT EXISTS idx_undo_commits_hash ON undo_commits(commit_hash);
"""


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(app.config["DB_PATH"], timeout=30)
        g.db.row_factory = sqlite3.Row
        configure_sqlite_wal(g.db)
    return g.db


@app.teardown_appcontext
def close_db(_e=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    with app.app_context():
        db = sqlite3.connect(app.config["DB_PATH"], timeout=30)
        configure_sqlite_wal(db)
        db.executescript(SCHEMA)
        db.commit()
        db.close()


init_db()


def q(sql, args=()):
    return get_db().execute(sql, args).fetchall()


def q1(sql, args=()):
    return get_db().execute(sql, args).fetchone()


def run(sql, args=()):
    db = get_db()
    cur = db.execute(sql, args)
    db.commit()
    return cur.lastrowid


def _serialize_state(state):
    return json.dumps(
        {
            coord: {
                "table_name": a.table_name,
                "row_key": a.row_key,
                "col_key": a.col_key,
                "raw_value": a.raw_value,
                "formula_ast": a.formula_ast,
                "data_type": a.data_type,
            }
            for coord, a in sorted(state.items())
        },
        sort_keys=True,
    )


def _deserialize_state(atoms_json):
    raw = json.loads(atoms_json)
    return {
        coord: SemanticCellAtom(**vals)
        for coord, vals in raw.items()
    }


def _commit_dataset_state(dataset_id, author, message, state, formulas_clobbered=0):
    merkle_root = SemanticGitEngine.compute_tree_merkle_root(state)
    atoms_json = _serialize_state(state)
    now_iso = datetime.now().isoformat(timespec="seconds")
    raw = f"{dataset_id}|{author}|{message}|{merkle_root}|{now_iso}"
    chash = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]
    run(
        """INSERT INTO undo_commits
           (commit_hash, dataset_id, author, message, merkle_root, atoms_json, formulas_clobbered, created)
           VALUES (?,?,?,?,?,?,?,?)""",
        (chash, dataset_id, author, message, merkle_root, atoms_json, formulas_clobbered, now_iso),
    )
    run("UPDATE datasets SET head_commit_hash=? WHERE id=?", (chash, dataset_id))
    return chash


def seed_default_workspaces():
    with app.app_context():
        if q1("SELECT COUNT(*) c FROM workspaces")["c"] > 0:
            return
        # Workspace 1: Community Free Tier (Solo Winnipeg Bakery / Tailor)
        w_free = run(
            "INSERT INTO workspaces (name, owner_note, tier, formulas_saved, undos_performed) VALUES (?,?,?,?,?)",
            ("Portage Ave Tailor & Dry Goods", "Solo shop on Community Free Forever tier", "free", 3, 1),
        )
        ds1 = run(
            "INSERT INTO datasets (workspace_id, name, format_kind, primary_key_col) VALUES (?,?,?,?)",
            (w_free, "Weekly_Inventory_and_Pricing.xlsx", "spreadsheet", "SKU"),
        )
        base_rows = [
            {"SKU": "WOOL-BOLT-01", "Item": "Merino Suiting Bolt", "Qty": "12", "UnitCost": "85.00", "TotalValue": "1020.00"},
            {"SKU": "LINEN-04", "Item": "Irish Linen (Natural)", "Qty": "8", "UnitCost": "62.00", "TotalValue": "496.00"},
            {"SKU": "THREAD-GOLD", "Item": "Heavy Basting Spool", "Qty": "30", "UnitCost": "4.50", "TotalValue": "135.00"},
        ]
        formulas = {
            ("WOOL-BOLT-01", "TotalValue"): "=Qty*UnitCost",
            ("LINEN-04", "TotalValue"): "=Qty*UnitCost",
            ("THREAD-GOLD", "TotalValue"): "=Qty*UnitCost",
        }
        s_base = FormatSpecificNormalizer.from_table_rows("Sheet1", base_rows, "SKU", formulas)
        _commit_dataset_state(ds1, "Owner (Morning Open)", "Initial inventory with active =Qty*UnitCost formulas", s_base)

        # Commit 2: Accidental formula clobber + bad edit so user can immediately test 1-click Undo!
        bad_rows = [
            {"SKU": "WOOL-BOLT-01", "Item": "Merino Suiting Bolt", "Qty": "10", "UnitCost": "85.00", "TotalValue": "850.00"},
            {"SKU": "LINEN-04", "Item": "Irish Linen (Natural)", "Qty": "8", "UnitCost": "62.00", "TotalValue": "9999.00"},
        ]
        bad_formulas = {
            ("WOOL-BOLT-01", "TotalValue"): "=Qty*UnitCost",
            # LINEN-04 formula was clobbered by hardcoded 9999.00, and THREAD-GOLD row was deleted!
        }
        s_bad = FormatSpecificNormalizer.from_table_rows("Sheet1", bad_rows, "SKU", bad_formulas)
        _commit_dataset_state(
            ds1,
            "Late-Night Edit",
            "Updated Wool qty, accidentally deleted Thread row & overwrote Linen formula with 9999.00!",
            s_bad,
            formulas_clobbered=1,
        )

        # Workspace 2: Co-op Pro Tier (Multi-Manager Merge Guard)
        w_pro = run(
            "INSERT INTO workspaces (name, owner_note, tier, formulas_saved, undos_performed) VALUES (?,?,?,?,?)",
            ("Ness Ave Independent Co-op Retailers", "Multi-manager 3-Way Merge Guard + Barter Tier", "pro", 14, 5),
        )
        ds2 = run(
            "INSERT INTO datasets (workspace_id, name, format_kind, primary_key_col) VALUES (?,?,?,?)",
            (w_pro, "Shared_Coop_SKU_Master.csv", "spreadsheet", "SKU"),
        )
        coop_rows = [
            {"SKU": "FLOUR-50LB", "Item": "Organic Bread Flour", "Stock": "40", "UnitCost": "28.50", "TotalValue": "1140.00"},
            {"SKU": "BUTTER-10LB", "Item": "Cultured Butter", "Stock": "15", "UnitCost": "42.00", "TotalValue": "630.00"},
        ]
        coop_f = {
            ("FLOUR-50LB", "TotalValue"): "=Stock*UnitCost",
            ("BUTTER-10LB", "TotalValue"): "=Stock*UnitCost",
        }
        s_coop = FormatSpecificNormalizer.from_table_rows("Inventory", coop_rows, "SKU", coop_f)
        _commit_dataset_state(ds2, "Co-op Sync", "Opening shared SKU sheet", s_coop)


def ensure_ontology_workspaces_seeded():
    """Seeds the Weed Store Ontology & Palantir AIP / Winnipeg Ontology Lab demos idempotently."""
    with app.app_context():
        existing = {r["name"] for r in q("SELECT name FROM workspaces")}

        # Workspace 3: Weed Store Ontology (LGCA / CTLS Compliance & Shift Graph)
        weed_ws_name = "Osborne & Corydon Cannabis Co-op (Weed Store Ontology)"
        if weed_ws_name not in existing:
            w_weed = run(
                "INSERT INTO workspaces (name, owner_note, tier, formulas_saved, undos_performed) VALUES (?,?,?,?,?)",
                (
                    weed_ws_name,
                    "LGCA Excise, Vault Lot & Bill 56 Shift Ontology — Everyone gets an ontology",
                    "pro",
                    9,
                    4,
                ),
            )
            ds_weed = run(
                "INSERT INTO datasets (workspace_id, name, format_kind, primary_key_col) VALUES (?,?,?,?)",
                (w_weed, "LGCA_Vault_and_Excise_Ontology.ont", "ontology", "Ontology_Node"),
            )
            weed_clean_rows = [
                {
                    "Ontology_Node": "OBJ:LOT-MB-420",
                    "ObjectType": "Cannabis_Flower_Lot",
                    "LinkType": "STORED_IN -> Vault_A",
                    "LiveState": "840g_Sealed",
                    "OntologyInvariant": "840g ( matches Vault - POS )",
                },
                {
                    "Ontology_Node": "OBJ:ROSIN-HASH-09",
                    "ObjectType": "Pressed_Rosin_Batch",
                    "LinkType": "STAMPED_BY -> Excise_MB_991",
                    "LiveState": "125g_Cured",
                    "OntologyInvariant": "LGCA_COMPLIANT",
                },
                {
                    "Ontology_Node": "OBJ:SHIFT-FRI-RUSH",
                    "ObjectType": "Budtender_Shift_Node",
                    "LinkType": "STAFFED_BY -> Anisha + 2",
                    "LiveState": "3_Staff_On_Floor",
                    "OntologyInvariant": "BILL56_SAFE (P_sat < 0.01)",
                },
            ]
            weed_clean_formulas = {
                ("OBJ:LOT-MB-420", "OntologyInvariant"): "=Vault_Grams - POS_Sold_Grams",
                ("OBJ:ROSIN-HASH-09", "OntologyInvariant"): "=IF(Variance==0, 'LGCA_COMPLIANT', 'AUDIT_HOLD')",
                ("OBJ:SHIFT-FRI-RUSH", "OntologyInvariant"): "=Weibull_M_G_c_MinStaff(k=0.8) >= 3",
            }
            s_weed_clean = FormatSpecificNormalizer.from_table_rows(
                "WeedOntology", weed_clean_rows, "Ontology_Node", weed_clean_formulas
            )
            _commit_dataset_state(
                ds_weed,
                "Morning Vault Open (Node 1 Verified)",
                "Initialized LGCA Cannabis Lot + Bill 56 Shift Ontology Graph with active invariants",
                s_weed_clean,
            )

            weed_bad_rows = [
                {
                    "Ontology_Node": "OBJ:LOT-MB-420",
                    "ObjectType": "Cannabis_Flower_Lot",
                    "LinkType": "STORED_IN -> Vault_A",
                    "LiveState": "420g_Unverified",
                    "OntologyInvariant": "420g looks fine bro",
                },
                {
                    "Ontology_Node": "OBJ:ROSIN-HASH-09",
                    "ObjectType": "Pressed_Rosin_Batch",
                    "LinkType": "STAMPED_BY -> Excise_MB_991",
                    "LiveState": "125g_Cured",
                    "OntologyInvariant": "SKIP_CTLS_CHECK",
                },
            ]
            s_weed_bad = FormatSpecificNormalizer.from_table_rows(
                "WeedOntology", weed_bad_rows, "Ontology_Node", {}
            )
            _commit_dataset_state(
                ds_weed,
                "11:45 PM POS Sync / Tired Closer",
                "Overwrote LOT-MB-420 Excise invariant with '420g looks fine bro' & deleted Friday Rush shift node!",
                s_weed_bad,
                formulas_clobbered=2,
            )

        # Workspace 4: Palantir AIP / Foundry & Winnipeg Ontology Partner
        pal_ws_name = "Palantir AIP / Foundry & Winnipeg Ontology Lab"
        if pal_ws_name not in existing:
            w_pal = run(
                "INSERT INTO workspaces (name, owner_note, tier, formulas_saved, undos_performed) VALUES (?,?,?,?,?)",
                (
                    pal_ws_name,
                    "Kinetic Action Rollback & Link-Invariant Shield for Enterprise Ontologies",
                    "patron",
                    42,
                    12,
                ),
            )
            ds_pal = run(
                "INSERT INTO datasets (workspace_id, name, format_kind, primary_key_col) VALUES (?,?,?,?)",
                (w_pal, "Foundry_AIP_SupplyChain_Ontology_Graph.ont", "ontology", "Ontology_Node"),
            )
            pal_clean_rows = [
                {
                    "Ontology_Node": "OBJ:DEPOT-WPG-01",
                    "ObjectType": "Prairie_Logistics_Hub",
                    "LinkType": "FEEDS -> Northern_Corridor",
                    "LiveState": "1400_Pallets_Active",
                    "OntologyInvariant": "36h_Buffered_Lead_Time",
                },
                {
                    "Ontology_Node": "OBJ:WPG-ONTOLOGY-GUILD",
                    "ObjectType": "Winnipeg_Ontology_Partner",
                    "LinkType": "ANCHORED_AT -> Parish_Commons",
                    "LiveState": "Sovereign_Sync_OK",
                    "OntologyInvariant": "SACRAMENTAL_AUDIT_INTACT",
                },
                {
                    "Ontology_Node": "ACT:AIP-KINETIC-07",
                    "ObjectType": "AIP_Agent_ActionType",
                    "LinkType": "MUTATES -> OBJ:DEPOT-WPG-01",
                    "LiveState": "Gated_By_Modal_Box",
                    "OntologyInvariant": "MODAL_BOX_ATTESTED",
                },
            ]
            pal_clean_formulas = {
                ("OBJ:DEPOT-WPG-01", "OntologyInvariant"): "=MIN_LEAD_TIME(CN_Rail, Hwy_75) * Weibull_Buffer(1.35)",
                ("OBJ:WPG-ONTOLOGY-GUILD", "OntologyInvariant"): "=PRESERVE_SACRAMENTAL_AUDIT_TRAIL(Node_0_Dignity)",
                ("ACT:AIP-KINETIC-07", "OntologyInvariant"): "=REQUIRE_MODAL_BOX_ATTESTATION(Human_Signoff)",
            }
            s_pal_clean = FormatSpecificNormalizer.from_table_rows(
                "FoundryOntology", pal_clean_rows, "Ontology_Node", pal_clean_formulas
            )
            _commit_dataset_state(
                ds_pal,
                "Forward Deployed Architect",
                "Committed sovereign Object-Link-Action Ontology with Modal Box (□) invariants",
                s_pal_clean,
            )

            pal_bad_rows = [
                {
                    "Ontology_Node": "OBJ:DEPOT-WPG-01",
                    "ObjectType": "Prairie_Logistics_Hub",
                    "LinkType": "BROKEN_LINK -> NULL",
                    "LiveState": "REROUTED_BY_LLM",
                    "OntologyInvariant": "48_HRS_HALLUCINATED_STATIC_OVERRIDE",
                },
                {
                    "Ontology_Node": "OBJ:WPG-ONTOLOGY-GUILD",
                    "ObjectType": "Winnipeg_Ontology_Partner",
                    "LinkType": "ANCHORED_AT -> Parish_Commons",
                    "LiveState": "Sovereign_Sync_OK",
                    "OntologyInvariant": "SACRAMENTAL_AUDIT_INTACT",
                },
                {
                    "Ontology_Node": "ACT:AIP-KINETIC-07",
                    "ObjectType": "AIP_Agent_ActionType",
                    "LinkType": "MUTATES -> OBJ:DEPOT-WPG-01",
                    "LiveState": "UNSUPERVISED_AUTO_WRITE",
                    "OntologyInvariant": "BYPASSED_HUMAN_GATE",
                },
            ]
            pal_bad_formulas = {
                ("OBJ:WPG-ONTOLOGY-GUILD", "OntologyInvariant"): "=PRESERVE_SACRAMENTAL_AUDIT_TRAIL(Node_0_Dignity)",
            }
            s_pal_bad = FormatSpecificNormalizer.from_table_rows(
                "FoundryOntology", pal_bad_rows, "Ontology_Node", pal_bad_formulas
            )
            _commit_dataset_state(
                ds_pal,
                "AIP_LLM_Agent_v4 (Kinetic Writeback)",
                "Executed Kinetic Action #881: clobbered DEPOT-WPG-01 Weibull lead-time rule with static override & bypassed Modal Box!",
                s_pal_bad,
                formulas_clobbered=2,
            )

        # Workspace 5: Winnipeg NML (GenEpiO / FoodOn / IRIDA) & Toronto PhenoTips (HPO) Bio-Ontology Shield
        nml_ws_name = "Winnipeg NML (GenEpiO / FoodOn) & PhenoTips (HPO) Bio-Ontology"
        if nml_ws_name not in existing:
            w_nml = run(
                "INSERT INTO workspaces (name, owner_note, tier, formulas_saved, undos_performed) VALUES (?,?,?,?,?)",
                (
                    nml_ws_name,
                    "1015 Arlington St (Winnipeg) & SickKids Toronto — OBO CURIE & SHACL Invariant Shield",
                    "patron",
                    31,
                    8,
                ),
            )
            ds_nml = run(
                "INSERT INTO datasets (workspace_id, name, format_kind, primary_key_col) VALUES (?,?,?,?)",
                (w_nml, "OBO_CURIE_and_SHACL_Outbreak_Graph.ont", "ontology", "Sample_Node"),
            )
            nml_clean_rows = [
                {
                    "Sample_Node": "IRIDA:MB-OUTBREAK-01",
                    "Ontology_Vocab": "FoodOn (Farm-to-Fork)",
                    "CURIE_Term": "FOODON:03301704",
                    "Label": "Romaine Lettuce (Hydroponic Lot)",
                    "SHACL_Invariant": "VALID_CURIE (FOODON:03301704)",
                },
                {
                    "Sample_Node": "IRIDA:MB-OUTBREAK-02",
                    "Ontology_Vocab": "GenEpiO (Genomic Epi)",
                    "CURIE_Term": "GENEPIO:0001153",
                    "Label": "Clinical Stool Isolate (Winnipeg NML)",
                    "SHACL_Invariant": "VALID_CURIE (GENEPIO:0001153)",
                },
                {
                    "Sample_Node": "PHENOTIPS:CASE-882",
                    "Ontology_Vocab": "HPO (Human Phenotype)",
                    "CURIE_Term": "HP:0001250",
                    "Label": "Generalized Tonic-Clonic Seizure",
                    "SHACL_Invariant": "VALID_CURIE (HP:0001250)",
                },
            ]
            nml_clean_formulas = {
                ("IRIDA:MB-OUTBREAK-01", "SHACL_Invariant"): "=SHACL_CURIE_MATCH(CURIE_Term, '^FOODON:\\d{8}$')",
                ("IRIDA:MB-OUTBREAK-02", "SHACL_Invariant"): "=SHACL_CURIE_MATCH(CURIE_Term, '^GENEPIO:\\d{7}$')",
                ("PHENOTIPS:CASE-882", "SHACL_Invariant"): "=SHACL_CURIE_MATCH(CURIE_Term, '^HP:\\d{7}$')",
            }
            s_nml_clean = FormatSpecificNormalizer.from_table_rows(
                "BioOntology", nml_clean_rows, "Sample_Node", nml_clean_formulas
            )
            _commit_dataset_state(
                ds_nml,
                "NML & PhenoTips Curation Pipeline",
                "Validated OBO Foundry CURIEs (FOODON, GENEPIO, HPO) with active SHACL regex invariants",
                s_nml_clean,
            )

            nml_bad_rows = [
                {
                    "Sample_Node": "IRIDA:MB-OUTBREAK-01",
                    "Ontology_Vocab": "FoodOn (Farm-to-Fork)",
                    "CURIE_Term": "bagged salad greens idk",
                    "Label": "Romaine Lettuce (Hydroponic Lot)",
                    "SHACL_Invariant": "bagged salad greens idk [CURIE CLOBBERED]",
                },
                {
                    "Sample_Node": "IRIDA:MB-OUTBREAK-02",
                    "Ontology_Vocab": "GenEpiO (Genomic Epi)",
                    "CURIE_Term": "GENEPIO:0001153",
                    "Label": "Clinical Stool Isolate (Winnipeg NML)",
                    "SHACL_Invariant": "VALID_CURIE (GENEPIO:0001153)",
                },
                {
                    "Sample_Node": "PHENOTIPS:CASE-882",
                    "Ontology_Vocab": "HPO (Human Phenotype)",
                    "CURIE_Term": "patient was shaky",
                    "Label": "Generalized Tonic-Clonic Seizure",
                    "SHACL_Invariant": "patient was shaky [HPO CURIE CLOBBERED]",
                },
            ]
            nml_bad_formulas = {
                ("IRIDA:MB-OUTBREAK-02", "SHACL_Invariant"): "=SHACL_CURIE_MATCH(CURIE_Term, '^GENEPIO:\\d{7}$')",
            }
            s_nml_bad = FormatSpecificNormalizer.from_table_rows(
                "BioOntology", nml_bad_rows, "Sample_Node", nml_bad_formulas
            )
            _commit_dataset_state(
                ds_nml,
                "External CSV Upload / LLM Normalizer",
                "Overwrote FOODON:03301704 with 'bagged salad greens idk' & HP:0001250 with 'patient was shaky'!",
                s_nml_bad,
                formulas_clobbered=2,
            )

        # Workspace 6: Waterloo KùzuDB / Sidian & Ottawa Kinaxis Property Graph
        kuzu_ws_name = "Waterloo KùzuDB / Sidian & Ottawa Kinaxis Property Graph"
        if kuzu_ws_name not in existing:
            w_kuzu = run(
                "INSERT INTO workspaces (name, owner_note, tier, formulas_saved, undos_performed) VALUES (?,?,?,?,?)",
                (
                    kuzu_ws_name,
                    "Embedded Cypher Property Graph & Maestro Supply-Chain Digital Twin Undo",
                    "patron",
                    27,
                    9,
                ),
            )
            ds_kuzu = run(
                "INSERT INTO datasets (workspace_id, name, format_kind, primary_key_col) VALUES (?,?,?,?)",
                (w_kuzu, "Kuzu_Cypher_and_Maestro_Graph.cypher", "ontology", "Edge_ID"),
            )
            s_kuzu_clean = KuzuCypherUndoAdapter.from_cypher_triples(
                "KuzuGraph",
                [
                    {
                        "edge_id": "EDGE:KUZU-BIM-01",
                        "subject": "Sidian_Beam_A1",
                        "predicate": "SUPPORTS_LOAD",
                        "object": "Truss_Node_04",
                        "property_val": "MaxShear_450kN",
                        "invariant_display": "450kN (Verified Eurocode/CSA)",
                        "constraint_rule": "=CSA_S16_Shear_Limit(Beam_A1, SafetyFactor=1.5)",
                    },
                    {
                        "edge_id": "EDGE:KINAXIS-WPG-02",
                        "subject": "EMILI_Prairie_Elevator",
                        "predicate": "SHIPS_GRAIN_TO",
                        "object": "Thunder_Bay_Terminal",
                        "property_val": "Weibull_Lead_72h",
                        "invariant_display": "72h (Weibull k=0.78 Buffer)",
                        "constraint_rule": "=Weibull_M_G_c_LeadTime(k=0.78, scale=48h)",
                    },
                ],
            )
            _commit_dataset_state(
                ds_kuzu,
                "KùzuDB / Maestro Graph Architect",
                "Committed verified Cypher property graph edges with CSA engineering & Weibull lead-time invariants",
                s_kuzu_clean,
            )

            s_kuzu_bad = KuzuCypherUndoAdapter.from_cypher_triples(
                "KuzuGraph",
                [
                    {
                        "edge_id": "EDGE:KUZU-BIM-01",
                        "subject": "Sidian_Beam_A1",
                        "predicate": "SUPPORTS_LOAD",
                        "object": "Truss_Node_04",
                        "property_val": "9999kN_LLM_GUESS",
                        "invariant_display": "9999kN_LLM_GUESS [TOLERANCE CLOBBERED]",
                        "constraint_rule": None,
                    },
                    {
                        "edge_id": "EDGE:KINAXIS-WPG-02",
                        "subject": "EMILI_Prairie_Elevator",
                        "predicate": "SHIPS_GRAIN_TO",
                        "object": "Thunder_Bay_Terminal",
                        "property_val": "Average_24h_Naive",
                        "invariant_display": "Average_24h_Naive [M/M/c FALLACY CLOBBER]",
                        "constraint_rule": None,
                    },
                ],
            )
            _commit_dataset_state(
                ds_kuzu,
                "GraphRAG_Ingestion_Agent",
                "Mutated KùzuDB Cypher edges: clobbered CSA shear limit & replaced Weibull grain lead-time with naive average!",
                s_kuzu_bad,
                formulas_clobbered=2,
            )


seed_default_workspaces()
ensure_ontology_workspaces_seeded()


BASE_HTML = """
<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>The Universal Undo Button · One Big Backend</title>
<style>
  :root { --bg:#faf8f5; --ink:#1d232a; --muted:#5a6570; --line:#dcd7cd; --accent:#1b4332; --pro:#0f4c81; --warn:#b45309; --bad:#9b2226; }
  body { font-family: system-ui, -apple-system, sans-serif; background:var(--bg); color:var(--ink); margin:0; line-height:1.45; }
  .topbar { background:var(--accent); color:#fff; padding:.85rem 1.5rem; display:flex; justify-content:space-between; align-items:center; }
  .topbar a { color:#fff; text-decoration:none; font-weight:700; margin-right:1.2rem; }
  .wrap { max-width:1080px; margin:1.5rem auto; padding:0 1rem; }
  .flash { background:#d8f3dc; border:1px solid #2d6a4f; color:#1b4332; padding:.7rem 1rem; border-radius:8px; margin-bottom:1rem; font-weight:600; }
  .cards { display:grid; grid-template-columns:repeat(auto-fit, minmax(290px, 1fr)); gap:1rem; margin:1.2rem 0; }
  .card { background:#fff; border:1px solid var(--line); border-radius:10px; padding:1.1rem; }
  .badge { display:inline-block; padding:.2rem .55rem; border-radius:5px; font-size:.75rem; font-weight:700; background:#e9ecef; }
  .badge.free { background:#d8f3dc; color:#1b4332; }
  .badge.pro { background:#cfe2ff; color:#084298; }
  .badge.bad { background:#f8d7da; color:#842029; }
  table { width:100%; border-collapse:collapse; background:#fff; margin:1rem 0 1.6rem; }
  th, td { border:1px solid var(--line); padding:.55rem .75rem; text-align:left; font-size:.92rem; }
  th { background:#f2efe9; }
  .btn { background:var(--accent); color:#fff; border:none; padding:.5rem .95rem; border-radius:6px; cursor:pointer; font-weight:600; font-size:.9rem; text-decoration:none; display:inline-block; }
  .btn.warn { background:var(--warn); }
  .btn.danger { background:var(--bad); }
  .btn.pro { background:var(--pro); }
  code { background:#f1eee7; padding:.1rem .35rem; border-radius:4px; font-size:.86rem; }
</style>
</head>
<body>
<header class="topbar">
  <div>
    <a href="/">↶ The Universal Undo Button</a>
    <a href="/canadian-ontologies">🇨🇦 Canadian Ontology Suite</a>
    <a href="/pricing">Freemium &amp; Co-op Tiers</a>
  </div>
  <div style="font-size:.88rem">One Big Backend · GNU AGPLv3 · Zero Hostage Data</div>
</header>
<main class="wrap">
  {% with msgs = get_flashed_messages() %}
    {% if msgs %}<div class="flash">{% for m in msgs %}<div>{{ m }}</div>{% endfor %}</div>{% endif %}
  {% endwith %}
  {{ content|safe }}
</main>
</body>
</html>
"""


@app.route("/")
def index():
    workspaces = q("SELECT * FROM workspaces ORDER BY id")
    ws_cards = []
    for w in workspaces:
        tier_info = FREEMIUM_TIERS.get(w["tier"], FREEMIUM_TIERS["free"])
        datasets = q("SELECT * FROM datasets WHERE workspace_id=? ORDER BY id", (w["id"],))
        ds_links = "".join(
            f"<li><a href='/ds/{int(d['id'])}'><strong>{_esc(d['name'])}</strong></a> (HEAD <code>{_esc(d['head_commit_hash'][:7])}</code>)</li>"
            for d in datasets
        )
        tier_cls = _esc(w["tier"]) if w["tier"] in ("free", "pro", "patron") else "free"
        ws_cards.append(
            f"<div class='card'>"
            f"<span class='badge {tier_cls}'>{_esc(tier_info['badge'])}</span>"
            f"<h3 style='margin:.5rem 0 .2rem'>{_esc(w['name'])}</h3>"
            f"<p style='color:var(--muted);font-size:.88rem;margin:0 0 .8rem'>{_esc(w['owner_note'])} · {_esc(tier_info['price_label'])}</p>"
            f"<ul style='padding-left:1.2rem'>{ds_links}</ul>"
            f"<p style='font-size:.85rem;margin-top:.8rem'>🛡️ <strong>{int(w['formulas_saved'])}</strong> formulas guarded · ↶ <strong>{int(w['undos_performed'])}</strong> undos performed</p>"
            f"</div>"
        )
    content = f"""
    <h1>The Universal Undo Button — For Spreadsheets &amp; Ontologies</h1>
    <p style="font-size:1.08rem;color:var(--muted)">
      <strong>Everyone gets an ontology. Everyone gets an undo button for their ontology.</strong><br>
      Dropbox and Google Drive save dead binary blobs, and enterprise AI agents mutate live Object/Link graphs without an atomic rollback.
      <strong>One Big Backend</strong> gives your spreadsheets, weed store LGCA compliance graphs, parish libraries, and Palantir AIP digital twins a true <strong>SHA-256 Git time-machine</strong> and an <strong>Ontology Invariant / Formula-Clobber shield</strong>.
    </p>
    <div class="cards">{''.join(ws_cards)}</div>
    """
    return render_template_string(BASE_HTML, content=content)


@app.route("/pricing")
def pricing():
    content = """
    <h1>Ethical Freemium: Help Everyone First, Monetize Multiplayer Scale</h1>
    <p style="color:var(--muted)">Protected by Sweetbrier Node 0: We never hold your data hostage. Even on the $0 tier, you get full 1-click export and undo.</p>
    <div class="cards">
      <div class="card">
        <span class="badge free">TIER 0 · COMMUNITY FREE FOREVER</span>
        <h2>$0 / mo</h2>
        <p>For solo tailors, parish volunteers, community kitchens, and independent makers.</p>
        <ul>
          <li>Up to <strong>3 tracked spreadsheets / tables</strong></li>
          <li><strong>1-Click Time-Travel Undo</strong> (30-day commit history)</li>
          <li><strong>Formula-Clobber Alert Banner</strong> (catches when <code>=Qty*UnitCost</code> is overwritten by a number)</li>
          <li>98% storage compression via SHA-256 Cell Atoms</li>
        </ul>
      </div>
      <div class="card">
        <span class="badge pro">TIER 1 · CO-OP PRO &amp; MERGE GUARD</span>
        <h2>$29 / mo <small style="font-size:.8rem">(or Local Barter)</small></h2>
        <p>For busy shops where 2+ managers or staff edit inventory, schedules, and prices at the same time.</p>
        <ul>
          <li><strong>Unlimited tracked sheets, CSVs &amp; JSON feeds</strong></li>
          <li><strong>3-Way Structural Auto-Merge</strong> (Sarah updates Flour stock while Mike updates Butter price — auto-merged cleanly!)</li>
          <li><strong>Instant SMS/Email Formula-Clobber Interception</strong></li>
          <li>1-Year audit history &amp; viral Impact Receipt generator</li>
        </ul>
      </div>
      <div class="card">
        <span class="badge pro">TIER 2 · CREDIT UNION &amp; MULTI-SITE PATRON</span>
        <h2>$149 / mo</h2>
        <p>For credit unions, multi-parish dioceses, unions (CUPE), and multi-location co-ops.</p>
        <ul>
          <li><strong>10 to 60+ locations</strong> under one shared co-op backend</li>
          <li>Cross-branch compliance &amp; audit log exports</li>
          <li><strong>B Corp Co-op Patronage</strong>: Surplus directly subsidizes Tier 0 for Winnipeg small shops!</li>
        </ul>
      </div>
    </div>
    """
    return render_template_string(BASE_HTML, content=content)


@app.route("/canadian-ontologies")
def canadian_ontologies():
    # Generate live Inverse-Cypher Rollback preview from Dataset 6 (or fallback in-memory)
    ds_kuzu = q1("SELECT * FROM datasets WHERE name LIKE 'Kuzu_Cypher%'")
    cypher_preview_html = ""
    if ds_kuzu:
        commits = q("SELECT * FROM undo_commits WHERE dataset_id=? ORDER BY id DESC", (ds_kuzu["id"],))
        if len(commits) >= 2:
            bad_state = _deserialize_state(commits[0]["atoms_json"])
            clean_state = _deserialize_state(commits[1]["atoms_json"])
            stmts = KuzuCypherUndoAdapter.compile_inverse_cypher_rollback(bad_state, clean_state)
            cypher_preview_html = "<pre style='background:#1d232a;color:#d8f3dc;padding:.9rem;border-radius:8px;overflow-x:auto;font-size:.84rem'>" + _esc("\n".join(stmts)) + "</pre>"

    # Live OBO CURIE validation preview
    ok1, msg1 = OboOwlCurieShieldAdapter.validate_curie_or_shacl("FOODON:03301704", "=SHACL_CURIE_MATCH(CURIE_Term, '^FOODON:\\d{8}$')")
    ok2, msg2 = OboOwlCurieShieldAdapter.validate_curie_or_shacl("bagged salad greens idk", None)

    rows_html = []
    for entry in CANADIAN_ONTOLOGY_DIRECTORY:
        rows_html.append(
            f"<tr>"
            f"<td><strong>{_esc(entry['hub'])}</strong></td>"
            f"<td><strong>{_esc(entry['company'])}</strong><br><small style='color:var(--muted)'>{_esc(entry['focus'])}</small></td>"
            f"<td>{_esc(entry['blind_spot'])}</td>"
            f"<td><span class='badge pro'>{_esc(entry['our_prebuilt_tool'])}</span></td>"
            f"</tr>"
        )

    content = f"""
    <h1>🇨🇦 Canadian Ontology Suite: Pre-Built Undo &amp; Invariant Tools</h1>
    <p style="font-size:1.05rem;color:var(--muted)">
      <em>"We build their missing tools before they realize they need to build them."</em><br>
      Canadian ontology, knowledge-graph, and biomedical curation platforms spend 99% of their budget on
      ingestion and querying—and 0% on <strong>Content-Addressed SHA-256 Undo, 3-Way Semantic Graph Merge,
      OBO CURIE/SHACL Clobber Interception, and Heavy-Tailed Weibull Digital-Twin Verification</strong>.
    </p>

    <div style="display:flex;gap:.8rem;flex-wrap:wrap;margin:1rem 0 1.4rem">
      <a class="btn" href="/ds/5">🧬 Open Winnipeg NML (GenEpiO/FoodOn) &amp; PhenoTips (HPO) Undo Demo →</a>
      <a class="btn pro" href="/ds/6">🦆 Open Waterloo KùzuDB / Sidian &amp; Ottawa Kinaxis Undo Demo →</a>
      <a class="btn warn" href="/ds/3">🌿 Open Manitoba Weed Store (LGCA) Ontology Undo →</a>
      <a class="btn danger" href="/ds/4">🛰️ Open Palantir AIP / Winnipeg Ontology Partner Undo →</a>
    </div>

    <h2>1. Live Pre-Built Tool A: <code>KuzuCypherUndoAdapter</code> (Inverse-Cypher Rollback Compiler)</h2>
    <p style="color:var(--muted)">
      When a GraphRAG or BIM extraction agent mutates edges in <strong>KùzuDB (Waterloo)</strong> or <strong>Sidian</strong>,
      One Big Backend diffs the SHA-256 <code>SemanticCellAtom</code> Merkle trees and compiles the exact atomic inverse Cypher rollback transaction:
    </p>
    {cypher_preview_html}

    <h2>2. Live Pre-Built Tool B: <code>OboOwlCurieShieldAdapter</code> (Winnipeg NML &amp; Toronto PhenoTips)</h2>
    <div class="cards">
      <div class="card">
        <span class="badge free">PASS · VALID OBO CURIE &amp; SHACL AST</span>
        <p style="margin:.5rem 0"><code>FOODON:03301704</code> (Romaine Lettuce — Winnipeg NML IRIDA Outbreak Trace)</p>
        <p style="font-size:.86rem;color:var(--muted)">Status: <code>{_esc(msg1)}</code></p>
      </div>
      <div class="card">
        <span class="badge bad">INTERCEPTED · CURIE CLOBBERED BY CSV / LLM</span>
        <p style="margin:.5rem 0"><code>"bagged salad greens idk"</code> (Overwrote <code>FOODON:03301704</code>)</p>
        <p style="font-size:.86rem;color:#842029">Status: <code>{_esc(msg2)}</code></p>
      </div>
    </div>

    <h2>3. The Canadian Ontology &amp; Knowledge Graph Landscape Matrix</h2>
    <table>
      <tr>
        <th>Canadian Hub</th>
        <th>Company / Consortium &amp; Core Stack</th>
        <th>Their Architectural Blind Spot</th>
        <th>Pre-Built OBBE Tool Ready Today</th>
      </tr>
      {''.join(rows_html)}
    </table>
    """
    return render_template_string(BASE_HTML, content=content)


@app.route("/ds/<int:ds_id>")
def dataset_view(ds_id):
    ds = q1("SELECT * FROM datasets WHERE id=?", (ds_id,))
    if not ds:
        return "Dataset not found", 404
    ws = q1("SELECT * FROM workspaces WHERE id=?", (ds["workspace_id"],))
    commits = q("SELECT * FROM undo_commits WHERE dataset_id=? ORDER BY id DESC", (ds_id,))
    head_commit = next((c for c in commits if not c["reverted"]), commits[0] if commits else None)
    state = _deserialize_state(head_commit["atoms_json"]) if head_commit else {}

    # Group atoms into rows for clean table display
    rows_by_pk = {}
    cols = set()
    for coord, atom in state.items():
        rows_by_pk.setdefault(atom.row_key, {})[atom.col_key] = atom
        cols.add(atom.col_key)
    sorted_cols = sorted(cols)

    header_cells = f"<th>{_esc(ds['primary_key_col'])}</th>" + "".join(f"<th>{_esc(c)}</th>" for c in sorted_cols)
    body_rows = []
    for rk, col_map in sorted(rows_by_pk.items()):
        cells = [f"<td><strong>{_esc(rk)}</strong></td>"]
        for c in sorted_cols:
            a = col_map.get(c)
            if not a:
                cells.append("<td>—</td>")
            elif a.formula_ast:
                cells.append(f"<td>{_esc(a.raw_value)} <span class='badge free' title='Formula intact'>{_esc(a.formula_ast)}</span></td>")
            else:
                cells.append(f"<td>{_esc(a.raw_value)}</td>")
        body_rows.append("<tr>" + "".join(cells) + "</tr>")

    commit_rows = []
    for idx, c in enumerate(commits):
        clobber_tag = (
            f" <span class='badge bad'>⚠ {int(c['formulas_clobbered'])} FORMULA CLOBBERED</span>"
            if c["formulas_clobbered"] > 0
            else ""
        )
        if c["reverted"]:
            action_html = "<span class='badge'>Undone / Reverted</span>"
        elif idx == 0 and len(commits) > 1:
            action_html = (
                f"<form method='post' action='/ds/{ds_id}/undo' style='display:inline'>"
                f"<input type='hidden' name='target_commit_id' value='{int(commits[1]['id'])}'>"
                f"<input type='hidden' name='bad_commit_id' value='{int(c['id'])}'>"
                f"<button class='btn warn' type='submit'>↶ Undo this commit (Restore {_esc(commits[1]['commit_hash'][:7])})</button>"
                f"</form>"
            )
        else:
            action_html = (
                f"<form method='post' action='/ds/{ds_id}/checkout/{int(c['id'])}' style='display:inline'>"
                f"<button class='btn' style='padding:.3rem .65rem;font-size:.8rem' type='submit'>Restore to here</button>"
                f"</form>"
            )
        commit_rows.append(
            f"<tr>"
            f"<td><code>{_esc(c['commit_hash'][:7])}</code></td>"
            f"<td>{_esc(c['created'])}</td>"
            f"<td><strong>{_esc(c['author'])}</strong></td>"
            f"<td>{_esc(c['message'])}{clobber_tag}</td>"
            f"<td>{action_html}</td>"
            f"</tr>"
        )

    ws_tier_cls = _esc(ws["tier"]) if ws["tier"] in ("free", "pro", "patron") else "free"
    content = f"""
    <p><a href="/">← All Workspaces</a> · Workspace: <strong>{_esc(ws['name'])}</strong> (<span class="badge {ws_tier_cls}">{_esc(ws['tier'].upper())}</span>)</p>
    <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:.8rem">
      <div>
        <h1 style="margin:0">{_esc(ds['name'])}</h1>
        <p style="color:var(--muted);margin:.3rem 0 0">HEAD Commit: <code>{_esc(head_commit['commit_hash']) if head_commit else 'none'}</code> · Merkle Root: <code>{_esc(head_commit['merkle_root'][:16]) if head_commit else ''}...</code></p>
      </div>
      <form method="post" action="/ds/{ds_id}/simulate_clobber" style="margin:0">
        <button class="btn danger" type="submit">💥 Simulate AI / Late-Night Ontology Clobber</button>
      </form>
    </div>

    <h2>Current Live Sheet / Ontology State ({len(rows_by_pk)} nodes/rows)</h2>
    <table>
      <tr>{header_cells}</tr>
      {''.join(body_rows)}
    </table>

    <h2>Git Commit Time-Machine &amp; 1-Click Atomic Undo</h2>
    <table>
      <tr><th>Commit</th><th>Timestamp</th><th>Author</th><th>What Changed</th><th>Time-Travel Action</th></tr>
      {''.join(commit_rows)}
    </table>
    """
    return render_template_string(BASE_HTML, content=content)


@app.route("/ds/<int:ds_id>/simulate_clobber", methods=["POST"])
def simulate_clobber(ds_id):
    ds = q1("SELECT * FROM datasets WHERE id=?", (ds_id,))
    if not ds:
        return "Dataset not found", 404
    commits = q("SELECT * FROM undo_commits WHERE dataset_id=? ORDER BY id DESC", (ds_id,))
    head_commit = next((c for c in commits if not c["reverted"]), commits[0] if commits else None)
    state = _deserialize_state(head_commit["atoms_json"]) if head_commit else {}

    clobbered_count = 0
    mutated_state = {}
    for coord, atom in state.items():
        if atom.formula_ast and clobbered_count == 0:
            clobbered_count += 1
            mutated_state[coord] = SemanticCellAtom(
                table_name=atom.table_name,
                row_key=atom.row_key,
                col_key=atom.col_key,
                raw_value="420_HALLUCINATED_STATIC_OVERRIDE",
                formula_ast=None,
                data_type="string",
            )
        else:
            mutated_state[coord] = atom

    if clobbered_count == 0 and mutated_state:
        first_coord = sorted(mutated_state.keys())[0]
        first_atom = mutated_state[first_coord]
        clobbered_count = 1
        mutated_state[first_coord] = SemanticCellAtom(
            table_name=first_atom.table_name,
            row_key=first_atom.row_key,
            col_key=first_atom.col_key,
            raw_value="CLOBBERED_BY_UNSUPERVISED_AGENT",
            formula_ast=None,
            data_type="string",
        )

    new_hash = _commit_dataset_state(
        ds_id,
        "Unsupervised_AIP_Agent / 11:45pm_Closer",
        f"Simulated kinetic writeback: overwrote structural invariant with literal override on {ds['name']}!",
        mutated_state,
        formulas_clobbered=clobbered_count,
    )
    flash(
        f"⚠ Simulated Ontology Clobber ({new_hash[:7]}): {clobbered_count} invariant/formula overwritten! Click '↶ Undo this commit' below to restore atomically."
    )
    return redirect(url_for("dataset_view", ds_id=ds_id))


@app.route("/ds/<int:ds_id>/undo", methods=["POST"])
def undo_latest(ds_id):
    ds = q1("SELECT * FROM datasets WHERE id=?", (ds_id,))
    target_id = int(request.form["target_commit_id"])
    bad_id = int(request.form["bad_commit_id"])
    target_c = q1("SELECT * FROM undo_commits WHERE id=? AND dataset_id=?", (target_id, ds_id))
    bad_c = q1("SELECT * FROM undo_commits WHERE id=? AND dataset_id=?", (bad_id, ds_id))
    if not target_c or not bad_c:
        flash("Commit not found.")
        return redirect(url_for("dataset_view", ds_id=ds_id))

    restored_state = _deserialize_state(target_c["atoms_json"])
    run("UPDATE undo_commits SET reverted=1 WHERE id=?", (bad_id,))
    new_hash = _commit_dataset_state(
        ds_id,
        "Universal Undo Button",
        f"Reverted '{bad_c['message']}' -> Restored state {target_c['commit_hash'][:7]}",
        restored_state,
    )
    run(
        "UPDATE workspaces SET undos_performed = undos_performed + 1, formulas_saved = formulas_saved + ? WHERE id=?",
        (bad_c["formulas_clobbered"], ds["workspace_id"]),
    )
    flash(
        f"↶ BOOM! Undid commit {bad_c['commit_hash'][:7]} — restored deleted rows and recovered {bad_c['formulas_clobbered']} clobbered formula(s)! (New HEAD: {new_hash[:7]})"
    )
    return redirect(url_for("dataset_view", ds_id=ds_id))


@app.route("/ds/<int:ds_id>/checkout/<int:commit_id>", methods=["POST"])
def checkout_commit(ds_id, commit_id):
    ds = q1("SELECT * FROM datasets WHERE id=?", (ds_id,))
    target_c = q1("SELECT * FROM undo_commits WHERE id=? AND dataset_id=?", (commit_id, ds_id))
    if not target_c:
        flash("Commit not found.")
        return redirect(url_for("dataset_view", ds_id=ds_id))
    restored_state = _deserialize_state(target_c["atoms_json"])
    new_hash = _commit_dataset_state(
        ds_id,
        "Time-Travel Restore",
        f"Restored sheet to commit {target_c['commit_hash'][:7]}",
        restored_state,
    )
    run("UPDATE workspaces SET undos_performed = undos_performed + 1 WHERE id=?", (ds["workspace_id"],))
    flash(f"Restored sheet to commit {target_c['commit_hash'][:7]} (New HEAD: {new_hash[:7]}).")
    return redirect(url_for("dataset_view", ds_id=ds_id))


# ---------- Bridge 2: JSON /api/v1 blueprint ----------
def _undo_health_probe():
    mode = q1("PRAGMA journal_mode")[0]
    n_ds = q1("SELECT COUNT(*) AS c FROM datasets")["c"]
    return {"sqlite_journal_mode": str(mode).lower(), "datasets_count": n_ds}


api_v1_bp = create_api_v1_blueprint(
    "obb-undo",
    version="3.1.0",
    health_probe=_undo_health_probe,
    extra_info={"endpoints": ["/api/v1/health", "/api/v1/info", "/api/v1/datasets"]},
)


@api_v1_bp.route("/datasets", methods=["GET"])
def api_v1_datasets():
    rows = q(
        """SELECT d.id, d.name, d.format_kind, d.head_commit_hash, w.name AS workspace_name, w.tier
           FROM datasets d JOIN workspaces w ON w.id = d.workspace_id ORDER BY d.id"""
    )
    return jsonify({"service": "obb-undo", "datasets": [dict(r) for r in rows]}), 200


app.register_blueprint(api_v1_bp)
