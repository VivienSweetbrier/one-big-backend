# `obb-twift` — Standalone 11D ISO-20022 Coordination & Offline Continuity Ledger

**License:** GNU AGPLv3  
**External Dependencies:** `0` (100% Python Standard Library)  
**Attestation:** `probabilistic_structural`

**TWIFT** ("SWIFT 2" for Small Businesses, Sub-Tier Machine Shops, Carriers & Contract Workers) is a non-custodial, offline-capable `ISO 20022` coordination and 11-Dimensional bookkeeping bus.

Just like actual `SWIFT`, TWIFT never takes custody of client funds—money still moves bank-to-bank via Credit Union EFT, Interac e-Transfer, or commercial wire—while TWIFT eliminates verbal-deal disputes, mid-contract rate rug-pulls, Sybil burner bookings, and cloud-outage ledger loss.

## Zero-Dependency Quickstart (60 Seconds, Offline-Capable)

```bash
# Run deterministic 11D + ISO-20022 + Anti-Sybil + Velocity Circuit-Breaker self-test:
python twift_11d.py --self-test

# Emit a portable worker-owned twift.camt.053 JSON certificate:
python twift_11d.py --demo-camt053

# Emit a clean Bookkeeper CSV ready for QuickBooks Online / Xero / T2125 / T4A:
python twift_11d.py --demo-csv
```

Or install locally via `pip`:

```bash
pip install ./obb-twift
twift-11d --self-test
```

## What Each Transaction Enforces (All 11 Axes)

1. **Magnitude & Momentum:** Debit, Credit, Amount + Yuji Ijiri `trebit_momentum_impulse`.
2. **Ian Grigg (2005) Ricardian Escrow:** Cryptographic `ricardian_receipt_hash` (*"the receipt IS the transaction"*).
3. **Provenance:** Append-only SHA-256 hash chain (`ObbLibraryLedger`).
4. **TWIFT Identity Rule:** Any operational alias is allowed provided it chains back to one verified Auditable First Identity (`ObbSafetyFloor` guarantees `0` bytes of raw SIN/SSN/phone/email PII on the ledger).
5. **Reason:** Explicit milestone & scope purpose (`twift.pain.001` -> `twift.tsmt.019`).
6. **Consent & Reversibility:** Dual human consent + 1-Click Atomic Undo (`ObbUndoEngine`).
7. **Definition Version Lock:** Blocks retroactive terms/rate rug-pulls (`DefinitionRugPullError`).
8. **`[D]` Defect / Risk Disclosure:** Disclosing delays or warts upfront drops honesty bond requirements from `20%` to `2%`.
9. **`[E]` Externality & Labor Floor:** Enforces strictly positive honesty bond floor.
10. **`[A]` Asymmetric Lock-In Immunity:** Pre-signed symmetric 1-Click Undo exit.
11. **`[L]` Long-Horizon Streak + Nonlinear Velocity Circuit-Breaker:** Tracks unbroken honest completions and arrests flash-drain velocity spikes (`apply_ladyzhenskaya_viscosity`).
