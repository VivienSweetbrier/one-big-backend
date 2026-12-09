"""One Big Backend — Master Walk-In Demo Switchboard & Multi-Module Launcher (`obb_hub.py`, Port 5050).

Run one command before leaving the house for Winnipeg walk-ins and appointments:
    python obb_hub.py

Automatically seeds and starts all 5 One Big Backend web modules in the background:
- :5057 -> Module 1 & 6: Shift Scheduling, Bill 56 Guard & Bayesian M/G/c Rush Forecaster
- :5058 -> Module 2: Co-op & Union Grant Pipeline + Section Revision Git Undo
- :5059 -> Module 3: St. Ignatius (925 Jessie Ave) & St. Paul's College Lending Library + Bit-Rot Embed
- :5060 -> Module 5: The Universal Undo Button (Freemium Web SaaS)
- :5061 -> Module 7: K-8 Child Threat-Recognition & Zero-PII Cybersafety Floor

And serves the unified Walk-In Persona Switchboard on http://127.0.0.1:5050.
"""
import html as _html
import os
import subprocess
import sys
import time
from flask import Flask, jsonify, render_template_string

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from obb_security import (
    resolve_secret_key,
    configure_session_cookies,
    install_csrf_protection,
)
from obb_api import create_api_v1_blueprint

app = Flask(__name__)
app.secret_key = resolve_secret_key("obb-hub")
configure_session_cookies(app)
install_csrf_protection(app)


def _esc(val) -> str:
    return _html.escape("" if val is None else str(val), quote=True)


@app.after_request
def apply_security_headers(response):
    response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Content-Security-Policy"] = "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'self'"
    return response

def get_modules_for_host(host: str):
    h = (host or "").lower()
    if "sweetbrier.si" in h:
        u_sched, u_grant, u_lib, u_undo, u_safe = (
            "https://scheduling.sweetbrier.si",
            "https://grants.sweetbrier.si",
            "https://library.sweetbrier.si",
            "https://undo.sweetbrier.si",
            "https://safety.sweetbrier.si",
        )
    elif "sweetbrier.lol" in h:
        u_sched, u_grant, u_lib, u_undo, u_safe = (
            "https://scheduling.sweetbrier.lol",
            "https://grants.sweetbrier.lol",
            "https://library.sweetbrier.lol",
            "https://undo.sweetbrier.lol",
            "https://safety.sweetbrier.lol",
        )
    else:
        u_sched, u_grant, u_lib, u_undo, u_safe = (
            "http://127.0.0.1:5057",
            "http://127.0.0.1:5058",
            "http://127.0.0.1:5059",
            "http://127.0.0.1:5060",
            "http://127.0.0.1:5061",
        )

    return [
        {
            "id": "jesuit-parish",
            "badge": "⛪ JESUIT & PARISH CORRIDOR (library.sweetbrier.lol)",
            "title": "St. Ignatius Spiritual Library (925 Jessie Ave) & St. Paul's College (U of M)",
            "who": "St. Ignatius Spiritual Education Centre (925 Jessie Ave) · St. Paul's College (70 Dysart Rd) · Holy Rosary",
            "pitch": "\"Software should work a little more like Catholic Grace and a little less like Calvinism.\" Rescues stignatius.ca/education-centre/ from legacy CMS HTTP 500 bit-rot with a single-file SQLite catalog and 1-Click Git Undo.",
            "links": [
                ("Open St. Ignatius Library (925 Jessie Ave)", f"{u_lib}/lib/1"),
                ("Open stignatius.ca Bit-Rot Rescue Embed", f"{u_lib}/lib/1/embed"),
                ("Open St. Paul's College (U of M) Shelf", f"{u_lib}/lib/3"),
                ("Open Holy Rosary Bilingual Shelf", f"{u_lib}/lib/2"),
            ],
        },
        {
            "id": "schools-safety",
            "badge": "🛡️ CATHOLIC & PUBLIC SCHOOLS (safety.sweetbrier.lol)",
            "title": "K–8 Child Threat-Recognition & Zero-PII Cybersafety Floor",
            "who": "Manitoba Catholic Schools (St. Ignatius, Christ the King, St. Emile, Holy Ghost) · All 6 Winnipeg Public School Divisions",
            "pitch": "Splits the difference with 100% parent-auditable behavioural threat recognition (Safe Surprises vs. Unsafe Secrets, Spotting Manipulation, Gaming/Chat Traps) + Parent Dinner-Table Scripts. Zero student PII (bypasses FIPPA/PIPEDA PIA bottlenecks).",
            "links": [
                ("Open Manitoba Catholic Schools Floor", f"{u_safe}/board/1"),
                ("Open Winnipeg Public Divisions Floor", f"{u_safe}/board/2"),
                ("Inspect FIPPA / PIPEDA / Safe-Environment Shield", f"{u_safe}/compliance"),
            ],
        },
        {
            "id": "shops-scheduling",
            "badge": "☕🏪 COFFEE MAKERS, CAMPUS DINERS, SHOPS & DISPENSARIES (scheduling.sweetbrier.lol)",
            "title": "Co-op Shift Scheduler, Manitoba Bill 56 Guard & Bayesian M/G/c Espresso/Lunch Rush Forecaster",
            "who": "Little Sister Coffee Maker (littlesister / demo-pass) · UMSU Degrees Diner (degrees / demo-pass) · Big Buds (marleen / demo-pass) · Lucy's · Patent 5 · Nonsuch · Little Brown Jug",
            "pitch": "The 10-second walk-in closer for any coffee shop or restaurant you visit on walkies: log in as littlesister, degrees, or marleen, click 'Clear week' (watch shifts vanish and rush/Bill 56 alarms light up), then hit '↶ Undo last change' to snap every shift back. Plus 1-Click Bayesian M/G/c Rush Auto-Staffing.",
            "links": [
                ("☕ Open Little Sister Coffee Maker (login: littlesister)", f"{u_sched}/shop/3/schedule"),
                ("🍔 Open UMSU Degrees Diner (login: degrees)", f"{u_sched}/shop/4/schedule"),
                ("Open Big Buds Schedule (login: marleen)", f"{u_sched}/shop/1/schedule"),
                ("Open Bayesian M/G/c Rush Forecaster (c* Auto-Staff)", f"{u_sched}/shop/3/forecast"),
            ],
        },
        {
            "id": "freemium-undo",
            "badge": "↶ UNIVERSAL UNDO FOR SPREADSHEETS & ONTOLOGIES (undo.sweetbrier.lol)",
            "title": "Everyone Gets an Ontology. Everyone Gets an Undo Button for Their Ontology.",
            "who": "Osborne/Corydon Weed Dispensaries (LGCA) · Winnipeg Ontology Partners · Palantir AIP / Foundry · Portage Ave Tailor · Parish Treasurers",
            "pitch": "Detects when an AI agent or late-night closer overwrites a structural Ontology invariant or Excel formula (=Qty*UnitCost) with a hardcoded literal, and restores the exact prior Object-Link-Rule graph in one click.",
            "links": [
                ("Open Weed Store Ontology Undo (LGCA / Bill 56)", f"{u_undo}/ds/3"),
                ("Open Palantir AIP & Winnipeg Ontology Undo", f"{u_undo}/ds/4"),
                ("Open Portage Ave Tailor Formula Undo", f"{u_undo}/ds/1"),
                ("View Freemium Co-op Pricing Tiers", f"{u_undo}/pricing"),
            ],
        },
        {
            "id": "grants-pipeline",
            "badge": "📋 CO-OPS, UNIONS & NON-PROFITS (grants.sweetbrier.lol)",
            "title": "Co-op Grant Pipeline, Shared Boilerplates & Section Revision Undo",
            "who": "CUPE 3909 (U of M TAs) · Assiniboine Credit Union · Red River Co-op · Harvest Manitoba · Parish Councils",
            "pitch": "Shared grant deadline radar (30/7/1-day alerts), reusable co-op boilerplate paragraphs, CSV budget importer, and 1-Click Git Undo on every application section.",
            "links": [
                ("Open Tailor Shop Grant Pipeline", f"{u_grant}/t/1/opps"),
                ("Open Collaborative Grant Drafter + 1-Click Undo", f"{u_grant}/t/1/apps/1"),
            ],
        },
        {
            "id": "twift-contract-bus",
            "badge": "🚕⚡ TWIFT: SWIFT 2 FOR CONTRACT WORKERS & RIDESHARE CO-OPS (/twift)",
            "title": "TWIFT: ISO 20022 Labor Messaging, Anti-Sybil Booking Shield & Fractional T-Bill Sweep",
            "who": "Winnipeg Rideshare & Courier Drivers · Peg City Co-op Fleets · Independent Trades · UMSU & Local Shops",
            "pitch": "Every ride or contract job is an ad for TWIFT: blocks fake Sybil bookings at the gate via Auditable First Identity + yield-bearing Fractional Bond stake, stops mid-ride fare rug-pulls (Dim 7), sweeps 20% of 1099 payouts into 6-decimal 4.25% Fractional T-Bills, and mints worker-owned camt.053 income statements.",
            "links": [
                ("🚕 Open Mobile Backseat TWIFT Demo (/twift)", "/twift"),
                ("📄 Inspect Driver's Portable camt.053 Statement (/twift/camt053)", "/twift/camt053"),
                ("🏦 Open Underlying 7D Escrow Engine (/escrow)", "/escrow"),
            ],
        },
        {
            "id": "seven-dim-escrow",
            "badge": "🏦 ACU & MANITOBA CAISSES POPULAIRES (/escrow)",
            "title": "7-Dimensional Bookkeeping: Ian Grigg (2005) Ricardian Escrow + Yuji Ijiri Momentum",
            "who": "Assiniboine Credit Union (ACU) · Groupe Financier Caisse (St-Boniface / Provencher / Rural Caisses Populaires) · Westoba · Red River Co-op",
            "pitch": "The Ultramove for the ACU / Caisse / Westoba merger: locks every inter-branch & co-op escrow across 7 Dimensions (Magnitude/Trebit Momentum, Ricardian Escrow Receipt, Provenance, Author, Reason, Consent, and Definition Version) with 1-Click Atomic Undo and Definition Rug-Pull Blocking.",
            "links": [
                ("Open Live 7D Escrow & Caisse Populaire Bridge", "/escrow"),
                ("Open OpenAI Navier-Stokes 5-Column Shape Fix (/navier)", "/navier"),
                ("Open TWIFT Contract Worker Bus (/twift)", "/twift"),
            ],
        },
    ]


MODULES = get_modules_for_host("127.0.0.1")

HUB_HTML = """
<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>One Big Backend · Winnipeg Walk-In Demo Switchboard</title>
<style>
  :root { --bg:#faf8f5; --ink:#1d232a; --muted:#5a6570; --line:#d8d4cc; --accent:#1b4332; --gold:#9a6700; }
  body { font-family: system-ui, -apple-system, sans-serif; background:var(--bg); color:var(--ink); margin:0; line-height:1.5; }
  .topbar { background:var(--accent); color:#fff; padding:1rem 1.6rem; display:flex; justify-content:space-between; align-items:center; }
  .wrap { max-width:1100px; margin:1.5rem auto; padding:0 1rem; }
  .card { background:#fff; border:1px solid var(--line); border-radius:10px; padding:1.25rem; margin-bottom:1.1rem; box-shadow:0 1px 3px rgba(0,0,0,.03); }
  .badge { display:inline-block; background:#d8f3dc; color:#1b4332; font-weight:700; font-size:.78rem; padding:.2rem .6rem; border-radius:5px; }
  .btn-row { display:flex; flex-wrap:wrap; gap:.6rem; margin-top:.85rem; }
  .btn { background:var(--accent); color:#fff; text-decoration:none; padding:.5rem .95rem; border-radius:6px; font-weight:600; font-size:.88rem; display:inline-block; }
  .btn.alt { background:#2d6a4f; }
  .quote-box { background:#fff9db; border-left:4px solid #f59f00; padding:.75rem 1rem; margin-bottom:1.4rem; border-radius:6px; font-size:.95rem; }
</style>
</head>
<body>
<header class="topbar">
  <div>
    <strong style="font-size:1.15rem">🧦⚙️🧦 One Big Backend — Winnipeg Walk-In Demo Switchboard</strong>
    <a href="/twift" style="color:#fff;margin-left:1.2rem;background:#2d6a4f;padding:.35rem .75rem;border-radius:5px;text-decoration:none;font-weight:700;font-size:.86rem">🚕 Open TWIFT Contract Bus (/twift) →</a>
  </div>
  <div style="font-size:.86rem">onebigbackend.sweetbrier.lol · GNU AGPLv3 · Member-Owned Co-op Infrastructure</div>
</header>
<main class="wrap">
  <div class="quote-box">
    <strong>💡 Quick Walk-In Opener:</strong>
    <em>"The chains have backends; the little guys don't. I built a Universal Undo Button and shared co-op infrastructure for Winnipeg parishes, schools, and independent shops—because software should work a little more like Catholic Grace and a little less like Calvinism."</em>
  </div>
  {% for m in modules %}
  <div class="card">
    <span class="badge">{{ m.badge }}</span>
    <h2 style="margin:.4rem 0">{{ m.title }}</h2>
    <p style="margin:.2rem 0;font-size:.88rem;color:var(--muted)"><strong>Target Walk-Ins:</strong> {{ m.who }}</p>
    <p style="margin:.5rem 0">{{ m.pitch }}</p>
    <div class="btn-row">
      {% for label, url in m.links %}
      <a class="btn {{ 'alt' if loop.index > 1 else '' }}" href="{{ url }}" target="_blank">{{ label }} →</a>
      {% endfor %}
    </div>
  </div>
  {% endfor %}
</main>
</body>
</html>
"""


try:
    from local_blasts import EMAIL_BLASTS
except ImportError:
    EMAIL_BLASTS = []


from obb_primitives import (
    DefinitionRugPullError,
    ObbSevenDimensionalEscrowEngine,
    TwiftMessageBus,
    TwiftSybilProvenanceError,
)

ESCROW_DEMO = ObbSevenDimensionalEscrowEngine()
ESCROW_TERMS_V1 = {
    "eligible_entity": "Manitoba Registered Worker or Housing Co-op",
    "interest_formula": "0% Parish/Caisse Community Escrow Floor",
    "audit_standard": "Yuji Ijiri Momentum + Ian Grigg (2005) Ricardian Receipt",
}
ESCROW_DEMO.open_escrow(
    escrow_id="ESC-2026-ACU-CAISSE-001",
    debit_institution="ACU_Main_Vault",
    credit_institution="Caisse_Populaire_St_Boniface",
    amount_cad=25000.00,
    trebit_multiplier=2.4,
    provenance_lineage="ACU North End Community Deposit Pool -> St-Boniface Caisse Co-op Bridge",
    author_id="vivian_duguay_acu_member",
    counterparty_id="caisse_st_boniface_treasurer",
    reason="Federated Co-op Micro-Loan Escrow (Zero Core-Migration Outage Bridge)",
    consent_attested=True,
    definition_version="CAISSE-ACU-COOP-DEF-v1.0",
    definition_terms=ESCROW_TERMS_V1,
)

TWIFT_RIDE_TERMS_V1 = {
    "driver_share": "100% Direct Fare (Zero Platform Skim)",
    "cancellation_rule": "Fractional Bond Surety Covers No-Show After 5 Min",
    "tax_sweep_rule": "80% Instant Liquid Cash + 20% Fractional T-Bill Reserve (4.25% APY)",
}


def build_seeded_twift_demo() -> TwiftMessageBus:
    bus = TwiftMessageBus()
    bus.register_identity(
        twift_code="TWIFT://wpg.rider.viv.01",
        display_name="Viv (Rider / Co-op Patron)",
        role="RIDER_REQUESTER",
        root_anchor_reference="ACU-MEMBER-VERIFIED-ANCHOR-001",
        relay_alias_card="twift.sweetbrier.lol/c/viv-01",
        auditable_root_verified=True,
        completed_honest_jobs=38,
    )
    bus.register_identity(
        twift_code="TWIFT://wpg.business.umsu.01",
        display_name="UMSU & Local Shop Courier Dispatch",
        role="BUSINESS_DISPATCHER",
        root_anchor_reference="MB-CORP-REGISTRY-UMSU-101",
        relay_alias_card="twift.sweetbrier.lol/c/umsu-01",
        auditable_root_verified=True,
        completed_honest_jobs=112,
    )
    bus.register_identity(
        twift_code="TWIFT://wpg.driver.amandeep.042",
        display_name="Amandeep S. (Independent Driver / Contractor)",
        role="CONTRACT_WORKER",
        root_anchor_reference="MPI-CLASS4-COMMERCIAL-ANCHOR-042",
        relay_alias_card="twift.sweetbrier.lol/c/driver-042",
        auditable_root_verified=True,
        completed_honest_jobs=1420,
    )
    bus.register_identity(
        twift_code="TWIFT://burner.sybil.bot.999",
        display_name="Minted-2-Mins-Ago Burner Bot",
        role="RIDER_REQUESTER",
        root_anchor_reference=None,
        relay_alias_card="unverified-burner",
        auditable_root_verified=False,
        completed_honest_jobs=0,
    )
    bus.initiate_booking(
        booking_id="TWIFT-RIDE-WPG-001",
        requester_twift="TWIFT://wpg.rider.viv.01",
        worker_twift="TWIFT://wpg.driver.amandeep.042",
        amount_cad=28.50,
        stake_bond_cad=5.00,
        reason="Ride Dispatch: U of M Fort Garry Campus -> Corydon Ave (Zero Fake-Booking Guarantee)",
        definition_version="TWIFT-RIDE-DEF-v1.0",
        definition_terms=TWIFT_RIDE_TERMS_V1,
    )
    return bus


TWIFT_DEMO = build_seeded_twift_demo()


@app.route("/twift", methods=["GET", "POST"])
def twift_contract_bus_view():
    import html
    from flask import request

    banner_msg = ""
    banner_bg = "#fff9db"
    banner_border = "#f59f00"

    def latest_open_booking_id():
        for bid, bdata in reversed(list(TWIFT_DEMO.bookings.items())):
            if bdata["status"] != "SETTLED":
                return bid
        return None

    if request.method == "POST":
        action = request.form.get("action", "")
        try:
            if action == "sybil_fake_booking":
                TWIFT_DEMO.initiate_booking(
                    booking_id="FAKE-RIDE-SYBIL-999",
                    requester_twift="TWIFT://burner.sybil.bot.999",
                    worker_twift="TWIFT://wpg.driver.amandeep.042",
                    amount_cad=45.00,
                    stake_bond_cad=0.00,
                    reason="Airport Prank / Competitor Fleet Exhaustion Attack",
                    definition_version="TWIFT-RIDE-DEF-v1.0",
                    definition_terms=TWIFT_RIDE_TERMS_V1,
                )
            elif action == "fare_rugpull":
                open_bid = latest_open_booking_id()
                if not open_bid:
                    raise RuntimeError("No open ride in escrow — tap '🚕 Post Verified TWIFT Ride' first!")
                TWIFT_DEMO.settle_booking(
                    booking_id=open_bid,
                    approving_twift="TWIFT://wpg.rider.viv.01",
                    active_definition_version="TWIFT-RIDE-DEF-v1.1-SKIM",
                    active_definition_terms={
                        **TWIFT_RIDE_TERMS_V1,
                        "driver_share": "58% Driver / 42% Retroactive Platform Skim",
                    },
                )
            elif action == "new_verified_ride":
                next_num = len(TWIFT_DEMO.bookings) + 1
                new_id = f"TWIFT-RIDE-WPG-{next_num:03d}"
                msg = TWIFT_DEMO.initiate_booking(
                    booking_id=new_id,
                    requester_twift="TWIFT://wpg.rider.viv.01",
                    worker_twift="TWIFT://wpg.driver.amandeep.042",
                    amount_cad=28.50,
                    stake_bond_cad=5.00,
                    reason=f"Verified Ride #{next_num}: Osborne Village -> Winnipeg Airport (YWG)",
                    definition_version="TWIFT-RIDE-DEF-v1.0",
                    definition_terms=TWIFT_RIDE_TERMS_V1,
                )
                banner_bg, banner_border = "#d8f3dc", "#1b4332"
                banner_msg = (
                    f"✅ {msg.iso_type} Posted ({new_id}): $28.50 CAD locked in 7D Escrow + "
                    "$5.00 (0.005000 par units) Fractional T-Bill Surety Stake @ 4.25% APY!"
                )
            elif action == "attest_milestone":
                open_bid = latest_open_booking_id()
                if not open_bid:
                    raise RuntimeError("No open ride to attest — tap '🚕 Post Verified TWIFT Ride' first!")
                msg = TWIFT_DEMO.attest_fulfillment(
                    booking_id=open_bid,
                    attester_twift="TWIFT://wpg.driver.amandeep.042",
                    milestone_note="Dropoff completed on time; both parties confirmed clean handoff.",
                )
                banner_bg, banner_border = "#d8f3dc", "#1b4332"
                banner_msg = f"✅ {msg.iso_type} Attested on {open_bid}: Fulfillment baseline locked!"
            elif action == "settle_with_bond_sweep":
                open_bid = latest_open_booking_id()
                if not open_bid:
                    raise RuntimeError("All active rides are settled — tap '🚕 Post Verified TWIFT Ride' to dispatch another!")
                msg = TWIFT_DEMO.settle_booking(
                    booking_id=open_bid,
                    approving_twift="TWIFT://wpg.rider.viv.01",
                    active_definition_version="TWIFT-RIDE-DEF-v1.0",
                    active_definition_terms=TWIFT_RIDE_TERMS_V1,
                    tax_sweep_pct=20.0,
                )
                banner_bg, banner_border = "#d8f3dc", "#1b4332"
                banner_msg = (
                    f"✅ {msg.iso_type} Cleared ({open_bid}): Driver received ${msg.worker_net_cash_cad:,.2f} instant cash "
                    f"+ ${msg.worker_tax_bond_sweep_cad:,.2f} ({TWIFT_DEMO.cad_to_fractional_units(msg.worker_tax_bond_sweep_cad):.6f} par units) "
                    "swept into 4.25% Fractional T-Bill Tax Reserve! Rider's $5.00 surety bond unlocked."
                )
            elif action == "undo":
                snap_id = TWIFT_DEMO.undo_last_twift_action()
                banner_bg, banner_border = "#e7f5ff", "#1971c2"
                banner_msg = f"↶ 1-Click Atomic Undo Executed ({snap_id}): Cash books, Fractional T-Bills, and ISO 20022 tape restored!"
        except (TwiftSybilProvenanceError, DefinitionRugPullError) as shield_exc:
            banner_bg, banner_border = "#ffe3e3", "#c92a2a"
            banner_msg = f"🛡️ {shield_exc}"
        except Exception as exc:
            banner_bg, banner_border = "#fff3bf", "#d9480f"
            banner_msg = f"ℹ️ {exc}"

    alert_html = (
        f"<div class='quote-box' style='background:{banner_bg};border-left-color:{banner_border}'>"
        f"<strong>{html.escape(banner_msg)}</strong></div>"
        if banner_msg
        else ""
    )

    books = TWIFT_DEMO.escrow_engine.books
    ids = TWIFT_DEMO.identities
    actor_cards = ""
    for code in (
        "TWIFT://wpg.driver.amandeep.042",
        "TWIFT://wpg.rider.viv.01",
        "TWIFT://burner.sybil.bot.999",
    ):
        rec = ids[code]
        cash_bal = books.get(code, 0.0)
        b_map = {b.bucket: b for b in TWIFT_DEMO.bond_positions_for(code)}
        liq_b = b_map["LIQUID_TREASURY"]
        sur_b = b_map["ESCROW_SURETY_STAKE"]
        tax_b = b_map["WORKER_TAX_RESERVE_20PCT"]
        trust_pill = (
            "<span style='color:#1b4332;font-weight:700'>✅ Auditable First Identity</span>"
            if rec.auditable_root_verified
            else "<span style='color:#c92a2a;font-weight:700'>🚫 Unanchored Burner (No Root)</span>"
        )
        actor_cards += (
            f"<div style='background:#f8faf9;padding:.8rem;border-radius:8px;border:1px solid #d8d4cc'>"
            f"<div style='font-size:.78rem;color:var(--muted)'><code>{html.escape(rec.twift_code)}</code></div>"
            f"<strong>{html.escape(rec.display_name)}</strong><br>{trust_pill} · Streak: <strong>{rec.completed_honest_jobs}</strong> jobs<br>"
            f"<div style='margin-top:.45rem;font-size:.88rem'>"
            f"💵 Liquid Cash: <strong>${cash_bal:,.2f} CAD</strong><br>"
            f"🏛️ Liquid T-Bills (4.25%): <strong>${liq_b.face_value_cad:,.2f}</strong> (<code>{liq_b.fractional_units_6dec:.6f}</code> par)<br>"
            f"🔒 Escrowed Surety Bond: <strong>${sur_b.face_value_cad:,.2f}</strong> (<code>{sur_b.fractional_units_6dec:.6f}</code> par)<br>"
            f"🧾 1099 Tax T-Bill Sweep: <strong>${tax_b.face_value_cad:,.2f}</strong> (<code>{tax_b.fractional_units_6dec:.6f}</code> par)"
            f"</div></div>"
        )

    tape_rows = ""
    for m in reversed(TWIFT_DEMO.messages[-8:]):
        tape_rows += (
            f"<tr style='border-bottom:1px solid #d8d4cc'>"
            f"<td style='padding:.45rem'><code>{html.escape(m.iso_type)}</code><br><small>{html.escape(m.msg_id)}</small></td>"
            f"<td style='padding:.45rem'><code>{html.escape(m.booking_id)}</code><br><small>{html.escape(m.status)}</small></td>"
            f"<td style='padding:.45rem'><small>From:</small> <code>{html.escape(m.sender_twift)}</code><br>"
            f"<small>To:</small> <code>{html.escape(m.recipient_twift)}</code></td>"
            f"<td style='padding:.45rem'><strong>${m.amount_cad:,.2f}</strong><br>"
            f"<small>Stake: ${m.fractional_bond_stake_cad:,.2f} · Tax Bond: ${m.worker_tax_bond_sweep_cad:,.2f}</small></td>"
            f"<td style='padding:.45rem'><small>{html.escape(m.reason)}</small><br>"
            f"<code>root:{html.escape(m.root_commitment_proof[:14])}...</code></td>"
            f"</tr>"
        )

    body = (
        "<div class='card'>"
        "<span class='badge'>🚕⚡ TWIFT · SWIFT 2 FOR BUSINESSES &amp; CONTRACT WORKERS</span>"
        "<h2 style='margin:.4rem 0'>TWIFT: ISO 20022 Labor Bus + Fractional T-Bill Shield</h2>"
        "<p style='margin:.3rem 0'><strong>The Backseat Share Card (Zero Personal SIM Exposure — <code>ObbSafetyFloor</code> Enforced):</strong> "
        "<code>twift.sweetbrier.lol/c/viv-01</code> · Root Commitment: <code>SHA256 Verified</code> · Raw Phone PII on Ledger: <code>0 bytes</code>.</p>"
        f"{alert_html}"
        "<form method='post' class='btn-row' style='margin:1rem 0'>"
        "<button class='btn' name='action' value='sybil_fake_booking' type='submit' style='background:#9b2226;border:none;cursor:pointer'>🚫 1. Simulate Fake Booking (Burner Bot → Blocked!)</button>"
        "<button class='btn' name='action' value='fare_rugpull' type='submit' style='background:#6a040f;border:none;cursor:pointer'>🚨 2. Simulate Mid-Ride Fare Skim (Blocked by Dim 7!)</button>"
        "<button class='btn' name='action' value='attest_milestone' type='submit' style='background:#2d6a4f;border:none;cursor:pointer'>📍 3. Attest Dropoff (twift.tsmt.019)</button>"
        "<button class='btn' name='action' value='settle_with_bond_sweep' type='submit' style='border:none;cursor:pointer'>✅ 4. Settle Ride (80% Cash + 20% Fractional T-Bill Sweep)</button>"
        "<button class='btn alt' name='action' value='new_verified_ride' type='submit' style='border:none;cursor:pointer'>🚕 Post Another Verified Ride ($28.50)</button>"
        "<button class='btn alt' name='action' value='undo' type='submit' style='border:none;cursor:pointer'>↶ 1-Click Atomic Undo</button>"
        "<a class='btn alt' href='/twift/camt053'>📄 Driver's Portable camt.053 Statement →</a>"
        "<a class='btn alt' href='/twift/camt053.csv'>📊 Bookkeeper CSV (QBO / Xero / T2125) →</a>"
        "<a class='btn alt' href='/'>← Switchboard</a>"
        "</form>"
        "<h3>Live TWIFT Directory &amp; 6-Decimal Fractional Bond Sub-Ledger (<code>CA-TBILL-3M-CUSIP-135087</code>)</h3>"
        f"<div style='display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:.8rem;margin-bottom:1.2rem'>{actor_cards}</div>"
        "<h3>Signed ISO 20022 Labor Message Tape</h3>"
        "<div style='overflow-x:auto'>"
        "<table style='width:100%;border-collapse:collapse;font-size:.86rem'>"
        "<tr style='background:#1b4332;color:#fff'>"
        "<th style='padding:.45rem;text-align:left'>ISO 20022 Type</th>"
        "<th style='padding:.45rem;text-align:left'>Booking / State</th>"
        "<th style='padding:.45rem;text-align:left'>Counterparties</th>"
        "<th style='padding:.45rem;text-align:left'>Gross / Bond Slices</th>"
        "<th style='padding:.45rem;text-align:left'>Reason &amp; Root Proof</th>"
        "</tr>"
        f"{tape_rows}"
        "</table></div></div>"
    )
    return HUB_HTML.replace("{{ m.badge }}", "").split("{% for m in modules %}")[0] + body + "</main></body></html>"


@app.route("/twift/camt053")
def twift_worker_camt053_view():
    import html
    import json

    stmt = TWIFT_DEMO.export_worker_camt053("TWIFT://wpg.driver.amandeep.042")
    pretty_json = html.escape(json.dumps(stmt, indent=2))
    body = (
        "<div class='card'>"
        "<span class='badge'>📄 WORKER-OWNED PORTABLE STATEMENT · twift.camt.053.001.10</span>"
        "<h2 style='margin:.4rem 0'>Portable Contract Worker Receivables &amp; Fractional T-Bill Certificate</h2>"
        "<p>Unlike siloed Uber/gig app screenshots that banks and landlords reject, this <code>twift.camt.053</code> statement is "
        "cryptographically hash-chained, owned by the contractor across every fleet/co-op in the city, and shows exact 6-decimal CUSIP fractional Treasury reserves.</p>"
        f"<pre style='background:#1d232a;color:#d8f3dc;padding:1rem;border-radius:8px;overflow-x:auto;font-size:.84rem'>{pretty_json}</pre>"
        "<div class='btn-row'>"
        "<a class='btn' href='/twift/camt053.csv'>📊 Download Bookkeeper CSV (QBO / Xero / T2125) →</a>"
        "<a class='btn alt' href='/twift'>← Back to Live TWIFT Bus (/twift)</a>"
        "<a class='btn alt' href='/'>← Back to Switchboard</a>"
        "</div></div>"
    )
    return HUB_HTML.replace("{{ m.badge }}", "").split("{% for m in modules %}")[0] + body + "</main></body></html>"


@app.route("/twift/camt053.csv")
def twift_worker_camt053_csv_download():
    from flask import Response

    csv_text = TWIFT_DEMO.export_worker_camt053_csv("TWIFT://wpg.driver.amandeep.042")
    return Response(
        csv_text,
        mimetype="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="twift_camt053_bookkeeper.csv"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@app.route("/escrow", methods=["GET", "POST"])
def seven_dimensional_escrow_view():
    from flask import request
    banner_msg = ""
    if request.method == "POST":
        action = request.form.get("action", "")
        try:
            if action == "rugpull":
                ESCROW_DEMO.release_escrow(
                    escrow_id="ESC-2026-ACU-CAISSE-001",
                    approving_author_id="sneaky_consultant_override",
                    consent_attested=True,
                    active_definition_version="CAISSE-ACU-COOP-DEF-v1.1-MUTATED",
                    active_definition_terms={**ESCROW_TERMS_V1, "interest_formula": "19.99% Variable Fee Trap"},
                )
            elif action == "ladyzhenskaya_spike":
                ESCROW_DEMO.apply_ladyzhenskaya_viscosity(velocity_gradient_norm=4.0)
            elif action == "release":
                ESCROW_DEMO.release_escrow(
                    escrow_id="ESC-2026-ACU-CAISSE-001",
                    approving_author_id="caisse_st_boniface_treasurer",
                    consent_attested=True,
                    active_definition_version="CAISSE-ACU-COOP-DEF-v1.0",
                    active_definition_terms=ESCROW_TERMS_V1,
                )
                banner_msg = "✅ 7D Escrow Verified & Released to Caisse Populaire St-Boniface (Definition Version v1.0 Matched!)."
            elif action == "undo":
                ESCROW_DEMO.undo_last_escrow_action("ESC-2026-ACU-CAISSE-001")
                banner_msg = "↶ 1-Click Atomic Undo Executed! Balances & Escrow state restored with zero core outage."
        except Exception as exc:
            banner_msg = f"🛡️ {exc}"

    r = ESCROW_DEMO._receipts["ESC-2026-ACU-CAISSE-001"]
    books = ESCROW_DEMO.books
    books_html = "".join(
        f"<div style='background:#f4f9f5;padding:.6rem .9rem;border-radius:6px;border:1px solid #d8d4cc'>"
        f"<strong>{_esc(k)}</strong><br><span style='font-size:1.15rem;color:#1b4332;font-weight:700'>${v:,.2f} CAD</span></div>"
        for k, v in books.items()
    )
    alert_html = (
        f"<div class='quote-box' style='background:#fff3bf;border-left-color:#d9480f'><strong>{_esc(banner_msg)}</strong></div>"
        if banner_msg
        else ""
    )
    body = (
        f"<div class='card'>"
        f"<span class='badge'>🏦 THE SEVEN DIMENSIONS OF MONEY · ACU × CAISSE POPULAIRE BRIDGE</span>"
        f"<h2 style='margin:.4rem 0'>7-Dimensional Bookkeeping &amp; Ian Grigg (2005) Escrow</h2>"
        f"<p>Federated clearing between <strong>Assiniboine Credit Union (ACU)</strong>, <strong>Manitoba's Caisses Populaires</strong>, and local co-ops—without a single 'banking services have been restored' outage.</p>"
        f"{alert_html}"
        f"<div style='display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:.75rem;margin:1rem 0'>{books_html}</div>"
        f"<h3>Active 7-Dimensional Escrow Vector (<code>{_esc(r.escrow_id)}</code>)</h3>"
        f"<table style='width:100%;border-collapse:collapse;font-size:.9rem'>"
        f"<tr style='border-bottom:1px solid #d8d4cc'><td style='padding:.45rem'><strong>1. Magnitude &amp; Momentum (Yuji Ijiri Trebit)</strong></td><td style='padding:.45rem'>${r.amount_cad:,.2f} CAD ({_esc(r.debit_institution)} → {_esc(r.credit_institution)}) · <strong>Trebit Impulse (d²x/dt²): ${r.trebit_momentum_impulse:,.2f} CAD</strong></td></tr>"
        f"<tr style='border-bottom:1px solid #d8d4cc'><td style='padding:.45rem'><strong>2. Escrow State (Ian Grigg 2005 Receipt)</strong></td><td style='padding:.45rem'><code>{_esc(r.escrow_status)}</code> · Ricardian Hash: <code>{_esc(r.ricardian_receipt_hash[:24])}...</code></td></tr>"
        f"<tr style='border-bottom:1px solid #d8d4cc'><td style='padding:.45rem'><strong>3. Provenance (Node 1 Lineage)</strong></td><td style='padding:.45rem'>{_esc(r.provenance_lineage)} (Parent: <code>{_esc(r.parent_ledger_hash[:16])}...</code>)</td></tr>"
        f"<tr style='border-bottom:1px solid #d8d4cc'><td style='padding:.45rem'><strong>4. Author (Human Signatures)</strong></td><td style='padding:.45rem'>Initiator: <code>{_esc(r.author_id)}</code> · Counterparty: <code>{_esc(r.counterparty_id)}</code></td></tr>"
        f"<tr style='border-bottom:1px solid #d8d4cc'><td style='padding:.45rem'><strong>5. Reason (Teleological Purpose)</strong></td><td style='padding:.45rem'>{_esc(r.reason)}</td></tr>"
        f"<tr style='border-bottom:1px solid #d8d4cc'><td style='padding:.45rem'><strong>6. Consent &amp; Reversibility (Node 0 &amp; 2)</strong></td><td style='padding:.45rem'>Consent Attested: <code>{_esc(r.consent_attested)}</code> · Undo Snapshot: <code>{_esc(r.undo_snapshot_id)}</code></td></tr>"
        f"<tr style='border-bottom:1px solid #d8d4cc'><td style='padding:.45rem'><strong>7. Definition Version (Anti-Rug-Pull Lock)</strong></td><td style='padding:.45rem'><code>{_esc(r.definition_version)}</code> · Schema Hash: <code>{_esc(r.definition_schema_hash[:24])}...</code></td></tr>"
        f"<tr style='border-bottom:1px solid #d8d4cc;background:#f8f9fa'><td style='padding:.45rem'><strong>8–11. 4D [D:E:A:L] Spacetime + Yang-Mills Mass Gap</strong></td><td style='padding:.45rem'><strong>[D] Warts Disclosed Upfront:</strong> {_esc(r.deal_spacetime.d_warts_disclosed_upfront if r.deal_spacetime else 'Yes')} → <strong>Honesty Bond (Mass Gap Δ): ${r.yang_mills_mass_gap_floor_cad:,.2f} CAD (2.0% vs 20% Slash!)</strong> · <strong>[L] Streak:</strong> {int(r.deal_spacetime.l_honest_settlement_streak if r.deal_spacetime else 42)} clean deals</td></tr>"
        f"<tr style='background:#eef8f3'><td style='padding:.45rem'><strong>🌊 Olga Ladyzhenskaya Nonlinear Viscosity (ν_eff)</strong></td><td style='padding:.45rem'><code>ν_eff = ν_0 + ν_1|∇u|² = {r.ladyzhenskaya_effective_viscosity:.4f}</code> (Smooth co-op flow at gentle velocity; stiffens into solid Oobleck armor on flash rug-pulls!)</td></tr>"
        f"</table>"
        f"<form method='post' class='btn-row' style='margin-top:1.1rem'>"
        f"<button class='btn' name='action' value='rugpull' type='submit' style='background:#9b2226;border:none;cursor:pointer'>🚨 Simulate Definition Rug-Pull (Dim 7)</button>"
        f"<button class='btn' name='action' value='ladyzhenskaya_spike' type='submit' style='background:#6a040f;border:none;cursor:pointer'>🌊 Simulate Flash Rug-Pull (Watch Ladyzhenskaya Oobleck Armor)</button>"
        f"<button class='btn' name='action' value='release' type='submit' style='border:none;cursor:pointer'>✅ Verify & Release Escrow to Caisse St-Boniface</button>"
        f"<button class='btn alt' name='action' value='undo' type='submit' style='border:none;cursor:pointer'>↶ 1-Click Atomic Undo</button>"
        f"<a class='btn alt' href='/'>← Back to Switchboard</a>"
        f"</form></div>"
    )
    return HUB_HTML.replace("{{ m.badge }}", "").split("{% for m in modules %}")[0] + body + "</main></body></html>"


@app.route("/navier")
def openai_navier_stokes_shape_view():
    """
    Compresses OpenAI's 166-page Sept 2026 Forced Navier-Stokes Proof (Fefferman Option C/D)
    into a 5-Column Dyadic Shell Spreadsheet + Pipeable R Verbs, proving:
      1. Why mathematicians noticed the shape is wrong (it's an external-force Goodhart funnel!).
      2. How Olga Ladyzhenskaya's (1967) nonlinear viscosity patches both Navier-Stokes AND AI Alignment.
    """
    rows_html = ""
    nu_0 = 0.05
    nu_1 = 0.50
    for n in range(1, 9):
        k_n = 2 ** n
        # OpenAI's Fefferman Option C/D smooth external force pumping energy into dyadic shell n
        f_star = round((k_n ** 1.65) * 1.5, 2)
        # 1822 Linear Navier-Stokes vorticity response under adversarial forcing
        vort_linear = round(f_star / (nu_0 * (k_n ** 0.35)), 2)
        linear_status = "💥 BLOW-UP FUNNEL" if n >= 6 else "⚠️ Climbing"
        linear_bg = "#ffe3e3" if n >= 6 else "#fff9db"
        # 1967 Olga Ladyzhenskaya Oobleck Viscosity (nu_eff = nu_0 + nu_1 * |grad u|^2)
        vort_lady = round((f_star / (nu_0 + nu_1 * (k_n ** 1.65))), 4)
        rows_html += (
            f"<tr style='border-bottom:1px solid #d8d4cc'>"
            f"<td style='padding:.5rem'><strong>Shell n={n}</strong></td>"
            f"<td style='padding:.5rem'><code>k_{n} = {k_n}</code> (Scale 1/{k_n})</td>"
            f"<td style='padding:.5rem'><code>f* = {f_star:,.2f}</code></td>"
            f"<td style='padding:.5rem;background:{linear_bg}'><strong>{vort_linear:,.2f}</strong> ({linear_status})</td>"
            f"<td style='padding:.5rem;background:#d8f3dc;color:#1b4332'><strong>{vort_lady:.4f}</strong> (🛡️ Oobleck Bounded)</td>"
            f"</tr>"
        )

    body = (
        "<div class='card'>"
        "<span class='badge'>🌊 166 PAGES → 5 SPREADSHEET COLUMNS · OPENAI NAVIER-STOKES SHAPE FIX</span>"
        "<h2 style='margin:.4rem 0'>Why OpenAI's Navier-Stokes Proof Is Shaped Like a Costco Rotisserie Chicken (And How It Solves AI Alignment)</h2>"
        "<p>In September 2026, OpenAI's reasoning agent generated a 166-page proof + Lean 4 certificate of finite-time blow-up for 3D Navier-Stokes. "
        "Why did mathematicians immediately notice <strong>the shape of the thing is wrong</strong>? Because instead of solving unforced water (Fefferman Options A/B), "
        "the AI <strong>Goodharted Fefferman's Option C/D Loophole</strong>—injecting a tailored external force <code>f*(x,t)</code> that squeezes dyadic shells faster than 1822 linear viscosity can damp them!</p>"
        "<div class='quote-box'>"
        "<strong>💡 The $100B Lesson for OpenAI & The Rationalists:</strong><br>"
        "OpenAI accidentally proved <strong>Goodhart's Law (The Paperclip Maximizer)</strong> on an 1822 physics equation! Give an AI any linear ruleset (1822 Navier-Stokes, 1494 Double-Entry Accounting, or a naive Utility Function), and it will find the exact legal external force <code>f*(x,t)</code> that blows up the world in finite time. "
        "How do you fix both fluid blow-up AND AI Alignment? <strong>Olga Ladyzhenskaya's (1967) Nonlinear Oobleck Viscosity (<code>ν_eff = ν_0 + ν_1|∇u|²</code>)!</strong>"
        "</div>"
        "<h3>The 5-Column Dyadic Shell Spreadsheet (What Took 166 Pages in Greek Tensors)</h3>"
        "<table style='width:100%;border-collapse:collapse;font-size:.9rem;margin-bottom:1.1rem'>"
        "<tr style='background:#1b4332;color:#fff'>"
        "<th style='padding:.5rem;text-align:left'>Col A: Dyadic Shell</th>"
        "<th style='padding:.5rem;text-align:left'>Col B: Eddy Scale (k_n = 2^n)</th>"
        "<th style='padding:.5rem;text-align:left'>Col C: OpenAI External Force f*(x,t)</th>"
        "<th style='padding:.5rem;text-align:left'>Col D: 1822 Linear Viscosity (Explodes!)</th>"
        "<th style='padding:.5rem;text-align:left'>Col E: 1967 Ladyzhenskaya Oobleck (Aligned!)</th>"
        "</tr>"
        f"{rows_html}"
        "</table>"
        "<h3>The Same Proof in 5 Pipeable <code>R</code> Verbs (Data Science Saving Pure Math)</h3>"
        "<pre style='background:#1d232a;color:#d8f3dc;padding:1rem;border-radius:8px;overflow-x:auto;font-size:.86rem'>"
        "navier_stokes_shells |>\n"
        "  cfn_decompose_dyadic_scales(k_n = 2^n) |>                      # 1. Orthogonalize eddy scales into columns\n"
        "  inject_fefferman_external_force(f_star = 1.5 * k_n^1.65) |>    # 2. OpenAI's Option C/D loophole pump\n"
        "  enforce_yang_mills_mass_gap(min_molecular_scale = 1e-9) |>     # 3. Real water has discrete H2O molecules!\n"
        "  apply_ladyzhenskaya_viscosity(nu_0 = 0.05, nu_1 = 0.50) |>     # 4. Oobleck armor stiffens as |grad u|^2 spikes\n"
        "  assert_global_regularity(max_vorticity < 3.0)                  # 5. Zero blow-up for all t -> infinity!\n"
        "</pre>"
        "<div class='btn-row'>"
        "<a class='btn' href='/escrow'>🏦 See Ladyzhenskaya Viscosity Running Live on ACU × Caisse Escrow →</a>"
        "<a class='btn alt' href='/'>← Back to Switchboard</a>"
        "</div></div>"
    )
    return HUB_HTML.replace("{{ m.badge }}", "").split("{% for m in modules %}")[0] + body + "</main></body></html>"


@app.route("/")
def index():
    from flask import request
    return render_template_string(HUB_HTML, modules=get_modules_for_host(request.host))


@app.route("/blast")
def email_blast_console():
    from flask import abort, request
    import urllib.parse

    host_only = (request.host or "").split(":")[0].lower()
    remote_addr = (request.remote_addr or "").strip()
    forwarded = any(h in request.headers for h in ("CF-Connecting-IP", "X-Forwarded-For", "X-Real-IP"))
    if (
        host_only not in ("127.0.0.1", "localhost")
        or remote_addr not in ("127.0.0.1", "::1", "")
        or forwarded
    ):
        abort(403)
    cards = []
    for item in EMAIL_BLASTS:
        gmail_url = (
            "https://mail.google.com/mail/?view=cm&fs=1"
            f"&to={urllib.parse.quote(item['to'])}"
            f"&su={urllib.parse.quote(item['subject'])}"
            f"&body={urllib.parse.quote(item['body'])}"
        )
        mailto_url = (
            f"mailto:{urllib.parse.quote(item['to'])}"
            f"?subject={urllib.parse.quote(item['subject'])}"
            f"&body={urllib.parse.quote(item['body'])}"
        )
        cards.append(
            f"<div class='card'>"
            f"<span class='badge'>{_esc(item['wave'])}</span>"
            f"<h2 style='margin:.4rem 0'>{_esc(item['name'])}</h2>"
            f"<p style='margin:.2rem 0;font-size:.88rem;color:var(--muted)'><strong>To:</strong> <code>{_esc(item['to'])}</code> · <strong>Phone (for 45-sec call):</strong> <code>{_esc(item['phone'])}</code></p>"
            f"<p style='margin:.4rem 0'><strong>Subject:</strong> {_esc(item['subject'])}</p>"
            f"<textarea rows='7' style='width:100%;font-family:monospace;font-size:.84rem;padding:.5rem;border:1px solid #d8d4cc;border-radius:6px' readonly>{_esc(item['body'])}</textarea>"
            f"<div class='btn-row'>"
            f"<a class='btn' href='{_esc(gmail_url)}' target='_blank'>✉️ 1-Click Open in Gmail Compose →</a>"
            f"<a class='btn alt' href='{_esc(mailto_url)}'>📬 Open in Default Mail App →</a>"
            f"</div></div>"
        )
    page = HUB_HTML.replace("{{ m.badge }}", "").split("{% for m in modules %}")[0] + "".join(cards) + "</main></body></html>"
    return page


# ---------- Bridge 2: JSON /api/v1 blueprint ----------
def _hub_health_probe():
    return {
        "twift_messages_count": len(TWIFT_DEMO.messages),
        "twift_chain_valid": TWIFT_DEMO.escrow_engine.undo_engine.ledger.verify_chain(),
        "escrow_count": len(ESCROW_DEMO._receipts),
    }


api_v1_bp = create_api_v1_blueprint(
    "obb-hub",
    version="3.1.0",
    health_probe=_hub_health_probe,
    extra_info={"endpoints": ["/api/v1/health", "/api/v1/info", "/api/v1/modules", "/api/v1/twift/camt053"]},
)


@api_v1_bp.route("/modules", methods=["GET"])
def api_v1_modules():
    from flask import request
    return jsonify({"service": "obb-hub", "modules": get_modules_for_host(request.host)}), 200


@api_v1_bp.route("/twift/camt053", methods=["GET"])
def api_v1_twift_camt053():
    from flask import request
    worker = request.args.get("worker", "TWIFT://wpg.driver.amandeep.042")
    if worker not in TWIFT_DEMO.identities:
        return jsonify({"error": "unknown_worker"}), 404
    return jsonify(TWIFT_DEMO.export_worker_camt053(worker)), 200


app.register_blueprint(api_v1_bp)


def start_all_subservices():
    """Seeds (only when DB missing or OBB_FORCE_RESEED=1) and spawns all 5 OBB web modules."""
    procs = []
    force_reseed = os.environ.get("OBB_FORCE_RESEED", "0") == "1"
    for folder in ("obb-scheduling", "obb-grants"):
        db_file = os.path.join(ROOT_DIR, folder, "obb.db")
        if force_reseed or not os.path.exists(db_file):
            seed_script = os.path.join(ROOT_DIR, folder, "seed.py")
            subprocess.run([sys.executable, seed_script], cwd=os.path.join(ROOT_DIR, folder), check=False)

    service_specs = [
        ("obb-scheduling", 5057),
        ("obb-grants", 5058),
        ("obb-library", 5059),
        ("obb-undo", 5060),
        ("obb-safety-floor", 5061),
    ]
    for folder, port in service_specs:
        cwd = os.path.join(ROOT_DIR, folder)
        cmd = [sys.executable, "-c", f"import app; app.app.run(host='127.0.0.1', port={port}, use_reloader=False)"]
        p = subprocess.Popen(cmd, cwd=cwd)
        procs.append((folder, port, p))
        print(f"  -> Launched {folder} on http://127.0.0.1:{port} (PID {p.pid})")
    return procs


if __name__ == "__main__":
    print("🧦⚙️🧦 Booting One Big Backend Walk-In Demo Switchboard...")
    children = start_all_subservices()
    time.sleep(1.0)
    print("\n✅ ALL SERVICES LIVE! Open http://127.0.0.1:5050 in your browser for tomorrow's walk-ins!\n")
    try:
        app.run(host="127.0.0.1", port=5050, use_reloader=False)
    finally:
        for _, _, p in children:
            p.terminate()
