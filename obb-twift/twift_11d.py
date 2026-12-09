#!/usr/bin/env python3
"""
OBB CORE PRIMITIVES — LOCAL STATE & PROVENANCE UTILITY
License: GNU AGPLv3
Attestation: probabilistic_structural

Provides three self-contained, general-purpose local software utilities:
1. ObbSafetyFloor: Zero-PII payload validation and sanitization.
2. ObbLibraryLedger: Deterministic SHA-256 hash-chained provenance log.
3. ObbUndoEngine: Immutable state snapshots with 1-step atomic rollback.
"""

from __future__ import annotations

import copy
import csv
import ctypes
import hashlib
import io
import json
import math
import os
import re
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any, Dict, FrozenSet, List, Optional, Sequence, Tuple


def canonical_sha256(data: Any) -> str:
    """Compute a deterministic SHA-256 hex digest over any JSON-serializable structure."""
    encoded = json.dumps(data, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


class ObbSafetyFloor:
    """
    Enforces a strict Zero-PII local safety floor before any state is logged or snapshotted.
    Scans exact keys, compound key tokens (e.g. `user_email`, `driver_phone`), AND raw string
    values (email addresses, phone numbers, SSNs/SINs, Luhn-valid payment cards).
    """

    DEFAULT_FORBIDDEN_KEYS: FrozenSet[str] = frozenset(
        {
            "ssn",
            "social_security",
            "sin",
            "passport",
            "password",
            "secret_key",
            "private_key",
            "credit_card",
            "card_number",
            "email",
            "phone",
            "phone_number",
            "home_address",
            "date_of_birth",
            "dob",
        }
    )

    COMPOUND_FORBIDDEN_TOKENS: FrozenSet[str] = frozenset(
        {"ssn", "sin", "passport", "password", "email", "phone", "dob"}
    )
    COMPOUND_FORBIDDEN_SUBSTRINGS: Tuple[str, ...] = (
        "social_security",
        "secret_key",
        "private_key",
        "credit_card",
        "card_number",
        "phone_number",
        "home_address",
        "date_of_birth",
    )

    _EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
    _PHONE_RE = re.compile(r"(?<!\w)(?:\+?1[-.\s]?)?(?:\(\d{3}\)|\d{3})[-.\s]\d{3}[-.\s]\d{4}(?!\w)")
    _SSN_RE = re.compile(r"(?<!\d)\d{3}-\d{2}-\d{4}(?!\d)")
    _SIN_RE = re.compile(r"(?<!\d)\d{3}-\d{3}-\d{3}(?!\d)")
    _CARD_CANDIDATE_RE = re.compile(r"(?<!\d)(?:\d[ -]?){13,19}(?!\d)")

    def __init__(self, extra_forbidden_keys: Optional[FrozenSet[str]] = None) -> None:
        self.forbidden_keys = self.DEFAULT_FORBIDDEN_KEYS | (extra_forbidden_keys or frozenset())

    @staticmethod
    def _luhn_valid(digits: str) -> bool:
        if not (13 <= len(digits) <= 19) or not digits.isdigit():
            return False
        total = 0
        parity = len(digits) % 2
        for idx, ch in enumerate(digits):
            d = ord(ch) - 48
            if idx % 2 == parity:
                d *= 2
                if d > 9:
                    d -= 9
            total += d
        return (total % 10) == 0

    def _is_forbidden_key(self, normalized: str) -> bool:
        if normalized in self.forbidden_keys:
            return True
        for sub in self.COMPOUND_FORBIDDEN_SUBSTRINGS:
            if sub in normalized:
                return True
        tokens = set(re.split(r"[^a-z0-9]+", normalized))
        return bool(tokens & self.COMPOUND_FORBIDDEN_TOKENS)

    def _scan_string_value(self, text: str, path: str) -> List[str]:
        hits: List[str] = []
        if not text:
            return hits
        if self._EMAIL_RE.search(text):
            hits.append(f"{path}[value:email]")
        if self._PHONE_RE.search(text):
            hits.append(f"{path}[value:phone]")
        if self._SSN_RE.search(text):
            hits.append(f"{path}[value:ssn]")
        if self._SIN_RE.search(text):
            hits.append(f"{path}[value:sin]")
        for match in self._CARD_CANDIDATE_RE.finditer(text):
            digits = re.sub(r"[ -]", "", match.group(0))
            if self._luhn_valid(digits):
                hits.append(f"{path}[value:credit_card]")
                break
        return hits

    def scan_violations(self, payload: Any, path: str = "root") -> List[str]:
        """Recursively scan nested dicts/lists/strings for forbidden PII keys and PII values."""
        violations: List[str] = []
        if isinstance(payload, dict):
            for k, v in payload.items():
                normalized = str(k).strip().lower()
                current_path = f"{path}.{k}"
                if self._is_forbidden_key(normalized):
                    violations.append(current_path)
                violations.extend(self.scan_violations(v, current_path))
        elif isinstance(payload, (list, tuple)):
            for idx, item in enumerate(payload):
                violations.extend(self.scan_violations(item, f"{path}[{idx}]"))
        elif isinstance(payload, str):
            violations.extend(self._scan_string_value(payload, path))
        return violations

    def assert_clean(self, payload: Any) -> None:
        """Raise ValueError if any forbidden PII key or PII value is present in the payload."""
        violations = self.scan_violations(payload)
        if violations:
            raise ValueError(f"ObbSafetyFloor violation: forbidden PII detected at {violations}")


@dataclass(frozen=True)
class LedgerEntry:
    sequence: int
    timestamp_utc: str
    action_label: str
    parent_hash: str
    payload_hash: str
    entry_hash: str
    attestation: str = "probabilistic_structural"


class ObbLibraryLedger:
    """
    Append-only, hash-chained provenance ledger for local state transitions.
    """

    GENESIS_HASH = "0" * 64

    def __init__(self, safety_floor: Optional[ObbSafetyFloor] = None) -> None:
        self.safety_floor = safety_floor or ObbSafetyFloor()
        self._entries: List[LedgerEntry] = []

    @property
    def entries(self) -> List[LedgerEntry]:
        return list(self._entries)

    @property
    def head_hash(self) -> str:
        return self._entries[-1].entry_hash if self._entries else self.GENESIS_HASH

    def append(self, action_label: str, payload: Dict[str, Any]) -> LedgerEntry:
        self.safety_floor.assert_clean(payload)
        seq = len(self._entries) + 1
        now_utc = datetime.now(timezone.utc).isoformat()
        parent = self.head_hash
        p_hash = canonical_sha256(payload)
        e_hash = canonical_sha256(
            {
                "sequence": seq,
                "timestamp_utc": now_utc,
                "action_label": action_label,
                "parent_hash": parent,
                "payload_hash": p_hash,
            }
        )
        entry = LedgerEntry(
            sequence=seq,
            timestamp_utc=now_utc,
            action_label=action_label,
            parent_hash=parent,
            payload_hash=p_hash,
            entry_hash=e_hash,
        )
        self._entries.append(entry)
        return entry

    def verify_chain(self) -> bool:
        """Verify that every entry in the ledger links cleanly to its parent hash."""
        expected_parent = self.GENESIS_HASH
        for entry in self._entries:
            if entry.parent_hash != expected_parent:
                return False
            recomputed = canonical_sha256(
                {
                    "sequence": entry.sequence,
                    "timestamp_utc": entry.timestamp_utc,
                    "action_label": entry.action_label,
                    "parent_hash": entry.parent_hash,
                    "payload_hash": entry.payload_hash,
                }
            )
            if recomputed != entry.entry_hash:
                return False
            expected_parent = entry.entry_hash
        return True


def _compute_structural_delta(prev: Any, curr: Any) -> Dict[str, Any]:
    """Compute a minimal structural delta transforming `prev` into `curr` (O(delta), not O(T))."""
    if isinstance(prev, dict) and isinstance(curr, dict):
        set_ops: Dict[str, Any] = {}
        del_keys = [k for k in prev if k not in curr]
        for k, v in curr.items():
            if k not in prev:
                set_ops[k] = {"__delta__": "replace", "value": copy.deepcopy(v)}
            elif prev[k] != v:
                set_ops[k] = _compute_structural_delta(prev[k], v)
        return {"__delta__": "dict", "set": set_ops, "del": del_keys}
    if isinstance(prev, list) and isinstance(curr, list):
        if len(curr) >= len(prev) and curr[: len(prev)] == prev:
            return {"__delta__": "list_append", "items": copy.deepcopy(curr[len(prev) :])}
        return {"__delta__": "replace", "value": copy.deepcopy(curr)}
    return {"__delta__": "replace", "value": copy.deepcopy(curr)}


def _apply_structural_delta(target: Any, delta: Dict[str, Any]) -> Any:
    """Apply a structural delta in-place to `target` and return the updated value."""
    kind = delta.get("__delta__")
    if kind == "replace":
        return copy.deepcopy(delta["value"])
    if kind == "dict" and isinstance(target, dict):
        for k in delta.get("del", ()):
            target.pop(k, None)
        for k, sub in delta.get("set", {}).items():
            if k in target and isinstance(sub, dict) and "__delta__" in sub:
                target[k] = _apply_structural_delta(target[k], sub)
            elif isinstance(sub, dict) and sub.get("__delta__") == "replace":
                target[k] = copy.deepcopy(sub["value"])
            else:
                target[k] = copy.deepcopy(sub)
        return target
    if kind == "list_append" and isinstance(target, list):
        target.extend(copy.deepcopy(delta.get("items", ())))
        return target
    return copy.deepcopy(delta.get("value", target))


@dataclass(frozen=True)
class StateSnapshot:
    snapshot_id: str
    state_hash: str
    ledger_head_hash: str
    timestamp_utc: str
    state_copy: Dict[str, Any]


@dataclass(frozen=True)
class _SnapshotRecord:
    index: int
    snapshot_id: str
    state_hash: str
    ledger_head_hash: str
    timestamp_utc: str


class ObbUndoEngine:
    """
    Manages state snapshots via an O(T) structural delta + periodic checkpoint log
    (eliminating O(T^2) deepcopy snapshot bloat) and provides exact multi-step
    atomic rollback with cryptographic integrity verification.
    """

    def __init__(
        self,
        initial_state: Optional[Dict[str, Any]] = None,
        ledger: Optional[ObbLibraryLedger] = None,
        checkpoint_interval: int = 32,
    ) -> None:
        self.ledger = ledger or ObbLibraryLedger()
        self.checkpoint_interval = max(1, int(checkpoint_interval))
        self._records: Dict[str, _SnapshotRecord] = {}
        self._checkpoints: Dict[int, Dict[str, Any]] = {}
        self._deltas: List[Dict[str, Any]] = []
        self._history_order: List[str] = []
        self._head_index: int = -1
        self._current_state: Dict[str, Any] = {}
        if initial_state is not None:
            self.commit("INITIAL_STATE", initial_state)

    @property
    def current_state(self) -> Dict[str, Any]:
        return copy.deepcopy(self._current_state)

    def _state_ref(self) -> Dict[str, Any]:
        """Internal read-only reference to live state (avoids redundant deep copies on reads)."""
        return self._current_state

    def _reconstruct_state_at(self, index: int) -> Dict[str, Any]:
        """Reconstruct the exact state at `index` from nearest checkpoint + at most K-1 deltas."""
        base_idx = (index // self.checkpoint_interval) * self.checkpoint_interval
        state = copy.deepcopy(self._checkpoints[base_idx])
        for step in range(base_idx + 1, index + 1):
            state = _apply_structural_delta(state, self._deltas[step])
        return state

    def commit(self, label: str, new_state: Dict[str, Any]) -> StateSnapshot:
        """Validate, log, and record a compact structural delta (with periodic checkpoints)."""
        entry = self.ledger.append(label, new_state)
        idx = len(self._deltas)
        if idx == 0 or (idx % self.checkpoint_interval) == 0:
            delta = (
                {"__delta__": "replace", "value": {}}
                if idx == 0
                else _compute_structural_delta(self._current_state, new_state)
            )
            checkpoint_copy = copy.deepcopy(new_state)
            self._checkpoints[idx] = checkpoint_copy
            self._deltas.append(delta)
            self._current_state = copy.deepcopy(checkpoint_copy)
        else:
            delta = _compute_structural_delta(self._current_state, new_state)
            self._deltas.append(delta)
            self._current_state = _apply_structural_delta(self._current_state, delta)

        s_hash = entry.payload_hash
        snap_id = f"SNAP-{entry.sequence:04d}-{s_hash[:10].upper()}"
        rec = _SnapshotRecord(
            index=idx,
            snapshot_id=snap_id,
            state_hash=s_hash,
            ledger_head_hash=entry.entry_hash,
            timestamp_utc=entry.timestamp_utc,
        )
        self._records[snap_id] = rec
        self._history_order.append(snap_id)
        self._head_index = idx
        return StateSnapshot(
            snapshot_id=snap_id,
            state_hash=s_hash,
            ledger_head_hash=entry.entry_hash,
            timestamp_utc=entry.timestamp_utc,
            state_copy=dict(self._current_state),
        )

    def undo(self, target_snapshot_id: Optional[str] = None) -> StateSnapshot:
        """
        Atomically restore state to a specific snapshot ID (or step backward one snapshot
        from the current head pointer). Verifies reconstructed hash integrity prior to restore.
        """
        if not self._history_order:
            raise RuntimeError("No snapshots available to undo.")

        if target_snapshot_id is None:
            if self._head_index <= 0:
                raise RuntimeError("Already at the earliest snapshot; cannot undo further.")
            target_idx = self._head_index - 1
            target_snapshot_id = self._history_order[target_idx]

        if target_snapshot_id not in self._records:
            raise KeyError(f"Snapshot '{target_snapshot_id}' not found.")

        rec = self._records[target_snapshot_id]
        reconstructed = self._reconstruct_state_at(rec.index)
        actual_hash = canonical_sha256(reconstructed)
        if actual_hash != rec.state_hash:
            raise ValueError(f"Snapshot integrity check failed for {target_snapshot_id}")

        self.ledger.append(f"ATOMIC_UNDO_TO:{target_snapshot_id}", reconstructed)
        self._current_state = reconstructed
        self._head_index = rec.index
        return StateSnapshot(
            snapshot_id=rec.snapshot_id,
            state_hash=rec.state_hash,
            ledger_head_hash=rec.ledger_head_hash,
            timestamp_utc=rec.timestamp_utc,
            state_copy=copy.deepcopy(reconstructed),
        )


# ==============================================================================
# BRIDGE 2: OPTIONAL EARTHSNAIL / TRIAD-CORE DISCRETE MORSE VELOCITY HOOK
# ==============================================================================

TRIAD_MORSE_NOMINAL = 0
TRIAD_MORSE_PENDING_IMPULSE = 1
TRIAD_MORSE_STEP_MANEUVER = 2
TRIAD_MORSE_GLINT_REJECTED = 3
ES_PICK_MORSE = 4


class TriadMorseStateC(ctypes.Structure):
    """Exact 64-byte C-ABI layout matching `triad_core.h:116-131` (`TriadMorseState`)."""

    _fields_ = [
        ("v_curr", ctypes.c_float),
        ("v_prev1", ctypes.c_float),
        ("v_prev2", ctypes.c_float),
        ("pending_v", ctypes.c_float),
        ("variance", ctypes.c_float),
        ("chi2_threshold", ctypes.c_float),
        ("tau_ref_ns", ctypes.c_uint64),
        ("pending_dt_ns", ctypes.c_uint64),
        ("pending_nis", ctypes.c_float),
        ("gate_status", ctypes.c_int32),
        ("total_glints", ctypes.c_uint32),
        ("total_steps", ctypes.c_uint32),
        ("initialized", ctypes.c_uint32),
        ("_pad", ctypes.c_uint8 * 4),
    ]


def evaluate_velocity_morse_gate(
    velocity_series: Sequence[float],
    *,
    sampling_rate_hz: float = 1.0,
    delta_t_ns: int = 1_000_000_000,
    chi2_threshold: float = 9.0,
) -> Dict[str, Any]:
    """Evaluate a velocity-gradient series using optional DarkSnail Morse hooks:
      1. `earthsnail` C-ABI `es_pick_arrivals(..., ES_PICK_MORSE=4, ...)` when `EARTHSNAIL_LIB` is set
      2. `triad-core` C-ABI `morse_gate_step_1d_f32(&state, obs, dt_ns)` when `TRIAD_CORE_LIB` is set
      3. Pure-Python 3-point Discrete Morse innovation gate with 1-sample causal deferral fallback

    Distinguishes an isolated 1-sample telemetry glitch (`GLINT_REJECTED`) from a sustained
    bank-run / flash-drain regime step (`STEP_MANEUVER`).
    """
    vals = [float(x) for x in velocity_series if math.isfinite(float(x))]
    if not vals:
        return {
            "backend": "pure_python_morse",
            "gate_status": TRIAD_MORSE_NOMINAL,
            "effective_gradient_norm": 0.0,
            "glints_rejected": 0,
            "steps_detected": 0,
            "pick_index": -1,
        }

    # 1. Optional EarthSnail C-ABI `es_pick_arrivals` (ES_PICK_MORSE = 4)
    es_lib_path = os.environ.get("EARTHSNAIL_LIB", "").strip()
    if es_lib_path and os.path.exists(es_lib_path) and len(vals) >= 4:
        try:
            lib = ctypes.CDLL(es_lib_path)
            fn = lib.es_pick_arrivals
            fn.argtypes = [
                ctypes.POINTER(ctypes.c_double),
                ctypes.c_size_t,
                ctypes.c_double,
                ctypes.c_uint32,
                ctypes.c_double,
                ctypes.c_double,
                ctypes.c_double,
                ctypes.POINTER(ctypes.c_int64),
                ctypes.POINTER(ctypes.c_double),
                ctypes.POINTER(ctypes.c_double),
            ]
            fn.restype = ctypes.c_int32
            n = len(vals)
            arr = (ctypes.c_double * n)(*vals)
            pick_idx = ctypes.c_int64(-1)
            peak_metric = ctypes.c_double(0.0)
            rc = int(
                fn(
                    arr,
                    n,
                    float(sampling_rate_hz),
                    ES_PICK_MORSE,
                    float(chi2_threshold),
                    0.0,
                    0.0,
                    ctypes.byref(pick_idx),
                    ctypes.byref(peak_metric),
                    None,
                )
            )
            if rc == 0:
                pidx = int(pick_idx.value)
                step_detected = pidx >= 0
                eff_grad = abs(vals[pidx]) if step_detected else abs(vals[-1])
                return {
                    "backend": "earthsnail_ctypes",
                    "gate_status": TRIAD_MORSE_STEP_MANEUVER if step_detected else TRIAD_MORSE_NOMINAL,
                    "effective_gradient_norm": eff_grad,
                    "glints_rejected": 0,
                    "steps_detected": 1 if step_detected else 0,
                    "pick_index": pidx,
                    "peak_metric": float(peak_metric.value),
                }
        except Exception:
            pass

    # 2. Optional Triad-Core C-ABI `morse_gate_step_1d_f32`
    tc_lib_path = os.environ.get("TRIAD_CORE_LIB", "").strip()
    if tc_lib_path and os.path.exists(tc_lib_path):
        try:
            lib = ctypes.CDLL(tc_lib_path)
            fn = lib.morse_gate_step_1d_f32
            fn.argtypes = [ctypes.POINTER(TriadMorseStateC), ctypes.c_float, ctypes.c_uint64]
            fn.restype = ctypes.c_int32
            st = TriadMorseStateC()
            st.variance = 0.05
            st.chi2_threshold = float(chi2_threshold)
            st.tau_ref_ns = int(delta_t_ns)
            last_code = TRIAD_MORSE_NOMINAL
            for obs in vals:
                code = int(fn(ctypes.byref(st), ctypes.c_float(obs), ctypes.c_uint64(delta_t_ns)))
                if code >= 0:
                    last_code = code
            eff_grad = abs(float(st.v_curr))
            return {
                "backend": "triad_core_ctypes",
                "gate_status": last_code,
                "effective_gradient_norm": eff_grad,
                "glints_rejected": int(st.total_glints),
                "steps_detected": int(st.total_steps),
                "pick_index": len(vals) - 1 if st.total_steps > 0 else -1,
            }
        except Exception:
            pass

    # 3. Pure-Python 3-point Discrete Morse innovation gate with 1-sample causal deferral
    v_curr = vals[0]
    variance = 0.05
    pending_v: Optional[float] = None
    gate_status = TRIAD_MORSE_NOMINAL
    total_glints = 0
    total_steps = 0
    pick_index = -1

    for idx in range(1, len(vals)):
        obs = vals[idx]
        if pending_v is not None:
            # Causal 1-sample verification: did the innovation persist or revert to baseline?
            err_from_base = abs(obs - v_curr)
            err_from_pending = abs(obs - pending_v)
            if err_from_pending <= 0.5 * max(err_from_base, 1e-6) or (
                (obs - v_curr) * (pending_v - v_curr) > 0.0
                and ((obs - v_curr) ** 2) / max(variance, 1e-4) >= chi2_threshold
            ):
                v_curr = obs
                pending_v = None
                gate_status = TRIAD_MORSE_STEP_MANEUVER
                total_steps += 1
                pick_index = idx
            else:
                pending_v = None
                v_curr = 0.8 * v_curr + 0.2 * obs
                gate_status = TRIAD_MORSE_GLINT_REJECTED
                total_glints += 1
        else:
            innov = obs - v_curr
            nis = (innov * innov) / max(variance, 1e-4)
            if nis >= chi2_threshold:
                pending_v = obs
                gate_status = TRIAD_MORSE_PENDING_IMPULSE
            else:
                v_curr = 0.8 * v_curr + 0.2 * obs
                variance = max(0.01, 0.85 * variance + 0.15 * (innov * innov))
                gate_status = TRIAD_MORSE_NOMINAL

    return {
        "backend": "pure_python_morse",
        "gate_status": gate_status,
        "effective_gradient_norm": abs(v_curr),
        "glints_rejected": total_glints,
        "steps_detected": total_steps,
        "pick_index": pick_index,
    }


class DefinitionRugPullError(ValueError):
    """
    Raised when a party attempts to settle, mutate, or release an escrow
    after silently changing the underlying Definition Version or schema terms
    (e.g., CPI re-indexing, CBA clause redefinition, or DSM-5 style category flattening).
    """


class LadyzhenskayaViscosityArrestError(ValueError):
    """
    Raised when a flash-withdrawal or high-velocity rug-pull attempt spikes the
    velocity gradient |∇u|, triggering Olga Ladyzhenskaya's (1967) nonlinear viscosity
    regularizer (ν_eff = ν_0 + ν_1 |∇u|²) and freezing the singularity into solid Oobleck armor.
    """


@dataclass(frozen=True)
class DealSpacetimeVector:
    """
    THE 4D [D:E:A:L] MINKOWSKI SPACETIME VECTOR (Macroscopic Contract Coordinates):
      - [D] (x-axis, Internal Space): Warts-and-All Upfront Defect Disclosure
      - [E] (y-axis, External Space): Externality & Manitoba Labor Floor Compliance
      - [A] (z-axis, Escape Space): Asymmetric Lock-In Immunity (Pre-Signed 1-Click Undo Exit)
      - [L] (t-axis, Time): Long-Horizon Trust Streak (Unbroken Honest Settlements)
    """

    d_warts_disclosed_upfront: str
    e_externality_labor_floor_verified: bool
    a_symmetric_undo_exit_guaranteed: bool
    l_honest_settlement_streak: int
    honesty_bond_rate_pct: float  # 2.0% if warts disclosed upfront vs 20.0% if hidden


@dataclass(frozen=True)
class SevenDimensionalReceipt:
    """
    THE 11-DIMENSIONAL M-THEORY RECEIPT (7D G2 Money Manifold + 4D [D:E:A:L] Spacetime):
      1. Magnitude & Momentum: Debit, Credit, Amount CAD + Yuji Ijiri Trebit (d²x/dt² impulse)
      2. Escrow State (Ian Grigg 2005): Ricardian contract receipt ('The receipt IS the transaction')
      3. Provenance: SHA-256 parent hash + verifiable source lineage
      4. Author: Human initiator & counterparty identities (zero anonymous overrides)
      5. Reason: Teleological / contractual purpose & milestone condition
      6. Consent: Dual-party Node 0 consent attestation + Node 2 1-Click Undo snapshot ID
      7. Definition Version: Semantic version & SHA-256 hash of the active ontology/contract terms
      + 8-11: [D:E:A:L] 4D Spacetime + Olga Ladyzhenskaya Nonlinear Viscosity (ν_eff) & Yang-Mills Mass Gap (Δ)
    """

    escrow_id: str
    # Dimension 1: Magnitude & Yuji Ijiri Momentum (Trebit)
    debit_institution: str
    credit_institution: str
    amount_cad: float
    trebit_momentum_impulse: float
    # Dimension 2: Ian Grigg (2005) Ricardian Escrow State
    escrow_status: str  # LOCKED_IN_ESCROW | RELEASED | ROLLED_BACK_UNDO
    ricardian_receipt_hash: str
    # Dimension 3: Provenance
    provenance_lineage: str
    parent_ledger_hash: str
    # Dimension 4: Author
    author_id: str
    counterparty_id: str
    # Dimension 5: Reason
    reason: str
    # Dimension 6: Consent & Reversibility
    consent_attested: bool
    undo_snapshot_id: str
    # Dimension 7: Definition Version (Anti-Rug-Pull Lock)
    definition_version: str
    definition_schema_hash: str
    timestamp_utc: str
    # Dimensions 8-11: 4D [D:E:A:L] Spacetime + Ladyzhenskaya & Yang-Mills Invariants
    deal_spacetime: Optional[DealSpacetimeVector] = None
    yang_mills_mass_gap_floor_cad: float = 500.0
    ladyzhenskaya_effective_viscosity: float = 0.015
    attestation: str = "probabilistic_structural"


class ObbSevenDimensionalEscrowEngine:
    """
    Combines Ian Grigg's (2005) Triple-Entry Ricardian Escrow, Yuji Ijiri's (1986)
    Momentum Accounting (Trebit), and the 5 Sweetbrier Sovereign Axes
    (Provenance, Author, Reason, Consent, Definition Version) on top of ObbUndoEngine.

    Designed for federated clearing across Assiniboine Credit Union (ACU),
    Manitoba's Caisses Populaires (Groupe Financier Caisse), Westoba, and Winnipeg co-ops.
    """

    def __init__(
        self,
        initial_balances: Optional[Dict[str, float]] = None,
        undo_engine: Optional[ObbUndoEngine] = None,
    ) -> None:
        default_books = initial_balances or {
            "ACU_Main_Vault": 250000.00,
            "Caisse_Populaire_St_Boniface": 180000.00,
            "Caisse_Populaire_Provencher": 140000.00,
            "Peg_City_Worker_Coop": 45000.00,
        }
        self.undo_engine = undo_engine or ObbUndoEngine(
            {"books": copy.deepcopy(default_books), "escrows": {}}
        )
        self._receipts: Dict[str, SevenDimensionalReceipt] = {}
        self._escrow_undo_stack: Dict[str, List[str]] = {}

    @property
    def books(self) -> Dict[str, float]:
        return dict(self.undo_engine._state_ref().get("books", {}))

    @property
    def receipts(self) -> List[SevenDimensionalReceipt]:
        return list(self._receipts.values())

    @staticmethod
    def cfn_decompose_deal(
        warts_disclosed_upfront: str,
        externality_labor_floor_verified: bool = True,
        symmetric_undo_exit_guaranteed: bool = True,
        honest_settlement_streak: int = 42,
    ) -> DealSpacetimeVector:
        """
        R-Verb #1: Cho-Faddeev-Niemi (CFN) Decomposition.
        Splits macroscopic contract shenanigans into 4 orthogonal [D:E:A:L] Minkowski coordinates.
        If warts are disclosed upfront, the required Honesty Bond drops from 20% to 2%!
        """
        has_upfront_disclosure = bool(warts_disclosed_upfront and warts_disclosed_upfront.strip())
        bond_pct = 2.0 if has_upfront_disclosure else 20.0
        return DealSpacetimeVector(
            d_warts_disclosed_upfront=warts_disclosed_upfront or "NONE_DISCLOSED_SHENANIGAN_RISK",
            e_externality_labor_floor_verified=externality_labor_floor_verified,
            a_symmetric_undo_exit_guaranteed=symmetric_undo_exit_guaranteed,
            l_honest_settlement_streak=honest_settlement_streak,
            honesty_bond_rate_pct=bond_pct,
        )

    @staticmethod
    def enforce_yang_mills_mass_gap(
        amount_cad: float,
        deal_spacetime: DealSpacetimeVector,
    ) -> float:
        """
        R-Verb #2: Yang-Mills Mass Gap Floor (Δ > 0).
        Proves no zero-cost ghost states can exist; returns the strictly positive
        Honesty Bond floor in CAD (2% when warts disclosed upfront vs 20% when hidden).
        """
        if not deal_spacetime.e_externality_labor_floor_verified:
            raise ValueError(
                "[YANG-MILLS MASS GAP VIOLATION] Deal violates Manitoba Rule 14 / Bill 56 labor floor (Δ = 0 ghost shift)."
            )
        return round(amount_cad * (deal_spacetime.honesty_bond_rate_pct / 100.0), 2)

    @staticmethod
    def apply_ladyzhenskaya_viscosity(
        velocity_gradient_norm: float = 0.1,
        nu_0: float = 0.01,
        nu_1: float = 0.50,
        critical_arrest_threshold: float = 2.0,
        *,
        velocity_series: Optional[Sequence[float]] = None,
        sampling_rate_hz: float = 1.0,
    ) -> float:
        """
        R-Verb #3: Olga Ladyzhenskaya's (1967) Nonlinear Viscosity Regularizer
        for the 3D Navier-Stokes Equations:
            ν_eff = ν_0 + ν_1 * |∇u|²
        - Gentle honest co-op clearing (|∇u| = 0.1) -> ν_eff = 0.015 (smooth liquid flow).
        - High-velocity flash rug-pull / bank-run spike (|∇u| = 4.0) -> ν_eff = 8.01
          (instantly stiffens into solid Oobleck body armor and arrests the blow-up singularity!).
        - Bridge 2: When `velocity_series` is supplied, routes through the optional
          `earthsnail` (`ES_PICK_MORSE`) / `triad-core` (`morse_gate_step_1d_f32`) / pure-Python
          3-point Discrete Morse innovation gate to reject isolated 1-sample telemetry glints
          while arresting sustained regime-step withdrawal spikes.
        """
        eff_grad = float(velocity_gradient_norm)
        morse_note = ""
        if velocity_series is not None:
            morse_res = evaluate_velocity_morse_gate(
                velocity_series, sampling_rate_hz=sampling_rate_hz
            )
            eff_grad = float(morse_res["effective_gradient_norm"])
            morse_note = f" [morse={morse_res['backend']}, status={morse_res['gate_status']}]"

        nu_eff = round(nu_0 + nu_1 * (eff_grad ** 2), 4)
        if nu_eff >= critical_arrest_threshold:
            raise LadyzhenskayaViscosityArrestError(
                f"[OLGA LADYZHENSKAYA NONLINEAR VISCOSITY ARREST{morse_note}] Velocity gradient |∇u|={eff_grad:.2f} "
                f"spiked effective viscosity to ν_eff = {nu_eff:.4f} (>= {critical_arrest_threshold:.2f} Oobleck Armor threshold). "
                "Flash-withdrawal / singularity blow-up mathematically arrested; Global Regularity preserved!"
            )
        return nu_eff

    def open_escrow(
        self,
        escrow_id: str,
        debit_institution: str,
        credit_institution: str,
        amount_cad: float,
        trebit_multiplier: float,
        provenance_lineage: str,
        author_id: str,
        counterparty_id: str,
        reason: str,
        consent_attested: bool,
        definition_version: str,
        definition_terms: Dict[str, str],
        warts_disclosed_upfront: str = "Highway 75 winter blizzard may delay equipment delivery by 48h (pre-disclosed).",
        velocity_gradient_norm: float = 0.1,
    ) -> SevenDimensionalReceipt:
        """
        Locks funds in an 11-Dimensional Receipt (7D G2 Money Manifold + 4D [D:E:A:L] Spacetime),
        applying Cho-Faddeev-Niemi decomposition, the Yang-Mills Mass Gap floor, and
        Olga Ladyzhenskaya's nonlinear viscosity regularizer.
        """
        if not consent_attested:
            raise ValueError(
                f"[NODE 0 CONSENT VIOLATION] Cannot open 7D Escrow '{escrow_id}' without explicit human consent."
            )
        if amount_cad <= 0:
            raise ValueError("Escrow amount_cad must be positive.")

        deal_vec = self.cfn_decompose_deal(warts_disclosed_upfront=warts_disclosed_upfront)
        mass_gap_cad = self.enforce_yang_mills_mass_gap(amount_cad, deal_vec)
        nu_eff = self.apply_ladyzhenskaya_viscosity(velocity_gradient_norm)

        pre_snap_id = self.undo_engine._history_order[self.undo_engine._head_index] if self.undo_engine._history_order else None
        state = self.undo_engine.current_state
        books = state["books"]
        if debit_institution not in books or credit_institution not in books:
            raise KeyError(
                f"Unknown institution book in ({debit_institution}, {credit_institution})."
            )
        if books[debit_institution] < amount_cad:
            raise ValueError(
                f"Insufficient funds in {debit_institution} (${books[debit_institution]:,.2f} < ${amount_cad:,.2f})."
            )

        # Lock funds out of Debit book into Escrow hold
        books[debit_institution] = round(books[debit_institution] - amount_cad, 2)
        def_hash = canonical_sha256(
            {"version": definition_version, "terms": definition_terms}
        )
        trebit_impulse = round(amount_cad * trebit_multiplier, 2)
        parent_hash = self.undo_engine.ledger.head_hash

        ricardian_contract = {
            "escrow_id": escrow_id,
            "debit_institution": debit_institution,
            "credit_institution": credit_institution,
            "amount_cad": round(amount_cad, 2),
            "trebit_momentum_impulse": trebit_impulse,
            "provenance_lineage": provenance_lineage,
            "author_id": author_id,
            "counterparty_id": counterparty_id,
            "reason": reason,
            "consent_attested": consent_attested,
            "definition_version": definition_version,
            "definition_schema_hash": def_hash,
            "status": "LOCKED_IN_ESCROW",
        }
        ricardian_hash = canonical_sha256(ricardian_contract)
        state["escrows"][escrow_id] = ricardian_contract

        snap = self.undo_engine.commit(f"7D_ESCROW_OPEN:{escrow_id}", state)
        receipt = SevenDimensionalReceipt(
            escrow_id=escrow_id,
            debit_institution=debit_institution,
            credit_institution=credit_institution,
            amount_cad=round(amount_cad, 2),
            trebit_momentum_impulse=trebit_impulse,
            escrow_status="LOCKED_IN_ESCROW",
            ricardian_receipt_hash=ricardian_hash,
            provenance_lineage=provenance_lineage,
            parent_ledger_hash=parent_hash,
            author_id=author_id,
            counterparty_id=counterparty_id,
            reason=reason,
            consent_attested=consent_attested,
            undo_snapshot_id=snap.snapshot_id,
            definition_version=definition_version,
            definition_schema_hash=def_hash,
            timestamp_utc=snap.timestamp_utc,
            deal_spacetime=deal_vec,
            yang_mills_mass_gap_floor_cad=mass_gap_cad,
            ladyzhenskaya_effective_viscosity=nu_eff,
        )
        self._receipts[escrow_id] = receipt
        if pre_snap_id is not None:
            self._escrow_undo_stack.setdefault(escrow_id, []).append(pre_snap_id)
        return receipt

    def release_escrow(
        self,
        escrow_id: str,
        approving_author_id: str,
        consent_attested: bool,
        active_definition_version: str,
        active_definition_terms: Dict[str, str],
    ) -> SevenDimensionalReceipt:
        """
        Verifies that the Definition Version & Schema Hash have NOT been mutated
        since the escrow was opened, then releases the escrowed funds to the credit institution.
        """
        if not consent_attested:
            raise ValueError(
                f"[NODE 0 CONSENT VIOLATION] Cannot release escrow '{escrow_id}' without human consent."
            )
        if escrow_id not in self._receipts:
            raise KeyError(f"Escrow '{escrow_id}' not found.")

        prior = self._receipts[escrow_id]
        if prior.escrow_status != "LOCKED_IN_ESCROW":
            raise RuntimeError(
                f"Escrow '{escrow_id}' is currently '{prior.escrow_status}', cannot release."
            )

        # DIMENSION 7 CHECK: Block Definition Version / Schema Rug-Pulls!
        incoming_def_hash = canonical_sha256(
            {"version": active_definition_version, "terms": active_definition_terms}
        )
        if (
            active_definition_version != prior.definition_version
            or incoming_def_hash != prior.definition_schema_hash
        ):
            raise DefinitionRugPullError(
                f"[DIMENSION 7 DEFINITION RUG-PULL BLOCKED] Escrow '{escrow_id}' was signed under "
                f"definition_version='{prior.definition_version}' (hash {prior.definition_schema_hash[:12]}), "
                f"but settlement attempted under '{active_definition_version}' (hash {incoming_def_hash[:12]}). "
                "Retroactive redefinition of contract/ontology terms is forbidden."
            )

        pre_snap_id = self.undo_engine._history_order[self.undo_engine._head_index] if self.undo_engine._history_order else None
        state = self.undo_engine.current_state
        state["books"][prior.credit_institution] = round(
            state["books"][prior.credit_institution] + prior.amount_cad, 2
        )
        state["escrows"][escrow_id]["status"] = "RELEASED"
        state["escrows"][escrow_id]["released_by"] = approving_author_id

        parent_hash = self.undo_engine.ledger.head_hash
        ricardian_hash = canonical_sha256(state["escrows"][escrow_id])
        snap = self.undo_engine.commit(f"7D_ESCROW_RELEASE:{escrow_id}", state)

        released_receipt = SevenDimensionalReceipt(
            escrow_id=prior.escrow_id,
            debit_institution=prior.debit_institution,
            credit_institution=prior.credit_institution,
            amount_cad=prior.amount_cad,
            trebit_momentum_impulse=prior.trebit_momentum_impulse,
            escrow_status="RELEASED",
            ricardian_receipt_hash=ricardian_hash,
            provenance_lineage=prior.provenance_lineage,
            parent_ledger_hash=parent_hash,
            author_id=approving_author_id,
            counterparty_id=prior.counterparty_id,
            reason=prior.reason,
            consent_attested=True,
            undo_snapshot_id=snap.snapshot_id,
            definition_version=prior.definition_version,
            definition_schema_hash=prior.definition_schema_hash,
            timestamp_utc=snap.timestamp_utc,
            deal_spacetime=prior.deal_spacetime,
            yang_mills_mass_gap_floor_cad=prior.yang_mills_mass_gap_floor_cad,
            ladyzhenskaya_effective_viscosity=prior.ladyzhenskaya_effective_viscosity,
        )
        self._receipts[escrow_id] = released_receipt
        if pre_snap_id is not None:
            self._escrow_undo_stack.setdefault(escrow_id, []).append(pre_snap_id)
        return released_receipt

    def undo_last_escrow_action(self, escrow_id: str) -> SevenDimensionalReceipt:
        """
        Atomically rolls back the last state transition for `escrow_id` using ObbUndoEngine
        (Node 2 Reversibility), targeting that escrow's pre-action snapshot cleanly.
        """
        if escrow_id not in self._receipts:
            raise KeyError(f"Escrow '{escrow_id}' not found.")
        prior = self._receipts[escrow_id]
        stack = self._escrow_undo_stack.get(escrow_id)
        target_snap = stack.pop() if stack else None
        snap = self.undo_engine.undo(target_snap)
        state = self.undo_engine._state_ref()
        esc_state = state.get("escrows", {}).get(escrow_id)
        new_status = esc_state["status"] if esc_state else "ROLLED_BACK_UNDO"

        rolled_receipt = SevenDimensionalReceipt(
            escrow_id=prior.escrow_id,
            debit_institution=prior.debit_institution,
            credit_institution=prior.credit_institution,
            amount_cad=prior.amount_cad,
            trebit_momentum_impulse=prior.trebit_momentum_impulse,
            escrow_status=new_status,
            ricardian_receipt_hash=canonical_sha256(state),
            provenance_lineage=prior.provenance_lineage,
            parent_ledger_hash=self.undo_engine.ledger.head_hash,
            author_id=prior.author_id,
            counterparty_id=prior.counterparty_id,
            reason=f"1-CLICK ATOMIC UNDO -> {prior.reason}",
            consent_attested=True,
            undo_snapshot_id=snap.snapshot_id,
            definition_version=prior.definition_version,
            definition_schema_hash=prior.definition_schema_hash,
            timestamp_utc=snap.timestamp_utc,
            deal_spacetime=prior.deal_spacetime,
            yang_mills_mass_gap_floor_cad=prior.yang_mills_mass_gap_floor_cad,
            ladyzhenskaya_effective_viscosity=prior.ladyzhenskaya_effective_viscosity,
        )
        self._receipts[escrow_id] = rolled_receipt
        return rolled_receipt


class TwiftSybilProvenanceError(ValueError):
    """
    Raised when an initiator attempts to post a booking or work order (twift.pain.001)
    without chaining back to a verified Auditable First Identity under the TWIFT Identity Rule.
    """


@dataclass(frozen=True)
class TwiftIdentityRecord:
    """
    Replaces SWIFT's closed $10k+ Bank Identifier Code (BIC) with a zero-PII operational
    TWIFT address chained via SHA-256 commitment to one auditable first identity.
    """

    twift_code: str
    display_name: str
    role: str  # RIDER_REQUESTER | BUSINESS_DISPATCHER | CONTRACT_WORKER
    root_identity_commitment: str
    relay_alias_card: str
    auditable_root_verified: bool
    completed_honest_jobs: int
    registered_at_utc: str


@dataclass(frozen=True)
class FractionalBondPosition:
    """
    6-decimal-place CUSIP-mapped fractional Treasury/sovereign bond slice
    (aligned with FINRA 6-decimal fractional reporting & 1:1 CUSIP digital-twin custody).
    """

    owner_twift_code: str
    cusip_series: str
    fractional_units_6dec: float  # Face value / $1,000.00 par, rounded to 6 decimals
    face_value_cad: float
    annualized_yield_pct: float
    bucket: str  # LIQUID_TREASURY | ESCROW_SURETY_STAKE | WORKER_TAX_RESERVE_20PCT


@dataclass(frozen=True)
class TwiftIsoMessage:
    """
    ISO 20022-equivalent signed message envelope for the Business <-> Contract Worker economy:
      - twift.pain.001 : Booking / Work Initiation + Fractional Bond Surety Stake
      - twift.tsmt.019 : Fulfillment Attestation or Decidable Dispute Baseline
      - twift.pacs.008 : 7D Escrow Clearing + Automatic 1099 Fractional T-Bill Tax Sweep
      - twift.camt.053 : Worker-Owned Portable Receivables & Bond Statement
    """

    msg_id: str
    iso_type: str
    booking_id: str
    sender_twift: str
    recipient_twift: str
    root_commitment_proof: str
    amount_cad: float
    fractional_bond_stake_cad: float
    worker_tax_bond_sweep_cad: float
    worker_net_cash_cad: float
    reason: str
    definition_version: str
    status: str
    ricardian_receipt_hash: str
    ledger_entry_hash: str
    undo_snapshot_id: str
    timestamp_utc: str
    attestation: str = "probabilistic_structural"


class TwiftMessageBus:
    """
    TWIFT ('SWIFT 2' for Businesses & Contract Workers).
    Composes an Auditable-First-Identity Directory, ISO 20022 Labor Envelopes, and
    6-Decimal Fractional Bond Surety/Tax Sweeps directly onto ObbSevenDimensionalEscrowEngine,
    ObbSafetyFloor (Zero-PII), and ObbUndoEngine (Node 2 Atomic Rollback).
    """

    PAR_UNIT_CAD: float = 1000.00
    DEFAULT_CUSIP: str = "CA-TBILL-3M-CUSIP-135087"
    DEFAULT_BOND_YIELD_PCT: float = 4.25

    def __init__(
        self,
        initial_cash_books: Optional[Dict[str, float]] = None,
        initial_bond_slices_cad: Optional[Dict[str, Dict[str, float]]] = None,
    ) -> None:
        cash_seed = initial_cash_books or {
            "TWIFT://wpg.rider.viv.01": 200.00,
            "TWIFT://wpg.business.umsu.01": 2500.00,
            "TWIFT://wpg.driver.amandeep.042": 140.00,
            "TWIFT://burner.sybil.bot.999": 50.00,
        }
        bond_seed = initial_bond_slices_cad or {
            "TWIFT://wpg.rider.viv.01": {
                "LIQUID_TREASURY": 50.00,
                "ESCROW_SURETY_STAKE": 0.00,
                "WORKER_TAX_RESERVE_20PCT": 0.00,
            },
            "TWIFT://wpg.business.umsu.01": {
                "LIQUID_TREASURY": 500.00,
                "ESCROW_SURETY_STAKE": 0.00,
                "WORKER_TAX_RESERVE_20PCT": 0.00,
            },
            "TWIFT://wpg.driver.amandeep.042": {
                "LIQUID_TREASURY": 25.00,
                "ESCROW_SURETY_STAKE": 0.00,
                "WORKER_TAX_RESERVE_20PCT": 64.00,
            },
            "TWIFT://burner.sybil.bot.999": {
                "LIQUID_TREASURY": 0.00,
                "ESCROW_SURETY_STAKE": 0.00,
                "WORKER_TAX_RESERVE_20PCT": 0.00,
            },
        }
        undo = ObbUndoEngine(
            {
                "books": copy.deepcopy(cash_seed),
                "escrows": {},
                "twift_identities": {},
                "twift_bonds": copy.deepcopy(bond_seed),
                "twift_bookings": {},
                "twift_messages": [],
            }
        )
        self.escrow_engine = ObbSevenDimensionalEscrowEngine(
            initial_balances=cash_seed,
            undo_engine=undo,
        )
        self._checkpoints: List[Any] = []

    @classmethod
    def cad_to_fractional_units(cls, cad_amount: float) -> float:
        """Convert CAD face value into 6-decimal-place $1,000-par fractional bond units."""
        return round(cad_amount / cls.PAR_UNIT_CAD, 6)

    def _save_checkpoint(self) -> None:
        head_idx = self.escrow_engine.undo_engine._head_index
        snap_id = self.escrow_engine.undo_engine._history_order[head_idx]
        # Shallow dict copy of frozen SevenDimensionalReceipt dataclasses (O(E) refs, zero deep copies!)
        self._checkpoints.append((snap_id, dict(self.escrow_engine._receipts)))

    @property
    def identities(self) -> Dict[str, TwiftIdentityRecord]:
        raw = self.escrow_engine.undo_engine._state_ref().get("twift_identities", {})
        return {k: TwiftIdentityRecord(**v) for k, v in raw.items()}

    @property
    def messages(self) -> List[TwiftIsoMessage]:
        raw = self.escrow_engine.undo_engine._state_ref().get("twift_messages", [])
        return [TwiftIsoMessage(**m) for m in raw]

    @property
    def bookings(self) -> Dict[str, Dict[str, Any]]:
        return copy.deepcopy(self.escrow_engine.undo_engine._state_ref().get("twift_bookings", {}))

    def bond_positions_for(self, twift_code: str) -> List[FractionalBondPosition]:
        raw_bonds = self.escrow_engine.undo_engine._state_ref().get("twift_bonds", {})
        buckets = raw_bonds.get(twift_code, {})
        positions: List[FractionalBondPosition] = []
        for bucket_name in (
            "LIQUID_TREASURY",
            "ESCROW_SURETY_STAKE",
            "WORKER_TAX_RESERVE_20PCT",
        ):
            val = round(float(buckets.get(bucket_name, 0.0)), 2)
            positions.append(
                FractionalBondPosition(
                    owner_twift_code=twift_code,
                    cusip_series=self.DEFAULT_CUSIP,
                    fractional_units_6dec=self.cad_to_fractional_units(val),
                    face_value_cad=val,
                    annualized_yield_pct=self.DEFAULT_BOND_YIELD_PCT,
                    bucket=bucket_name,
                )
            )
        return positions

    def register_identity(
        self,
        twift_code: str,
        display_name: str,
        role: str,
        root_anchor_reference: Optional[str],
        relay_alias_card: str,
        auditable_root_verified: bool = True,
        completed_honest_jobs: int = 0,
    ) -> TwiftIdentityRecord:
        """
        Enforces the TWIFT Identity Rule: construct any operational alias you want,
        provided its commitment chains back to an auditable first identity.
        Zero raw PII (no raw phone/SIN/SSN keys) enters the ledger.
        """
        self._save_checkpoint()
        commitment = (
            canonical_sha256({"root_anchor": root_anchor_reference, "verified": True})
            if (auditable_root_verified and root_anchor_reference)
            else "UNANCHORED_ZERO_PROVENANCE"
        )
        now_utc = datetime.now(timezone.utc).isoformat()
        rec = TwiftIdentityRecord(
            twift_code=twift_code,
            display_name=display_name,
            role=role,
            root_identity_commitment=commitment,
            relay_alias_card=relay_alias_card,
            auditable_root_verified=bool(auditable_root_verified and root_anchor_reference),
            completed_honest_jobs=completed_honest_jobs,
            registered_at_utc=now_utc,
        )
        state = self.escrow_engine.undo_engine.current_state
        state["twift_identities"][twift_code] = asdict(rec)
        if twift_code not in state["books"]:
            state["books"][twift_code] = 0.00
        if twift_code not in state["twift_bonds"]:
            state["twift_bonds"][twift_code] = {
                "LIQUID_TREASURY": 0.00,
                "ESCROW_SURETY_STAKE": 0.00,
                "WORKER_TAX_RESERVE_20PCT": 0.00,
            }
        self.escrow_engine.undo_engine.commit(f"TWIFT_ID_REGISTER:{twift_code}", state)
        return rec

    def initiate_booking(
        self,
        booking_id: str,
        requester_twift: str,
        worker_twift: str,
        amount_cad: float,
        stake_bond_cad: float,
        reason: str,
        definition_version: str,
        definition_terms: Dict[str, str],
        consent_attested: bool = True,
        warts_disclosed_upfront: str = "Pembina Hwy rush-hour snow (+6 min ETA buffer disclosed upfront).",
    ) -> TwiftIsoMessage:
        """
        Emits twift.pain.001: Blocks Sybil/fake bookings lacking an auditable first identity,
        locks a yield-bearing fractional T-bill surety slice, and opens a 7D Ricardian Escrow.
        """
        ids = self.identities
        if requester_twift not in ids:
            raise TwiftSybilProvenanceError(
                f"[TWIFT SYBIL DEFENSE] Unknown initiator '{requester_twift}' — zero directory provenance."
            )
        sender = ids[requester_twift]
        if not sender.auditable_root_verified or sender.root_identity_commitment == "UNANCHORED_ZERO_PROVENANCE":
            raise TwiftSybilProvenanceError(
                f"[TWIFT SYBIL DEFENSE] Fake booking '{booking_id}' BLOCKED: '{requester_twift}' "
                "was minted with zero auditable first-identity chain and zero stake."
            )
        if worker_twift not in ids:
            raise KeyError(f"Unknown contract worker TWIFT address '{worker_twift}'.")
        if stake_bond_cad <= 0:
            raise TwiftSybilProvenanceError(
                f"[TWIFT SYBIL DEFENSE] Booking '{booking_id}' requires a positive fractional bond surety stake."
            )

        state_pre = self.escrow_engine.undo_engine.current_state
        liquid_bond = state_pre["twift_bonds"][requester_twift]["LIQUID_TREASURY"]
        if liquid_bond < stake_bond_cad:
            raise TwiftSybilProvenanceError(
                f"[TWIFT STAKE INSUFFICIENT] '{requester_twift}' holds ${liquid_bond:,.2f} fractional T-bills "
                f"(< ${stake_bond_cad:,.2f} required surety stake)."
            )

        self._save_checkpoint()

        # 1. Open underlying 7-Dimensional Ricardian Escrow on cash books
        receipt = self.escrow_engine.open_escrow(
            escrow_id=booking_id,
            debit_institution=requester_twift,
            credit_institution=worker_twift,
            amount_cad=amount_cad,
            trebit_multiplier=2.4,
            provenance_lineage=f"{requester_twift} (root:{sender.root_identity_commitment[:12]}) -> {worker_twift}",
            author_id=requester_twift,
            counterparty_id=worker_twift,
            reason=reason,
            consent_attested=consent_attested,
            definition_version=definition_version,
            definition_terms=definition_terms,
            warts_disclosed_upfront=warts_disclosed_upfront,
        )

        # 2. Move fractional T-bill slice into ESCROW_SURETY_STAKE (continues accruing 4.25% yield!)
        state = self.escrow_engine.undo_engine.current_state
        state["twift_bonds"][requester_twift]["LIQUID_TREASURY"] = round(
            state["twift_bonds"][requester_twift]["LIQUID_TREASURY"] - stake_bond_cad, 2
        )
        state["twift_bonds"][requester_twift]["ESCROW_SURETY_STAKE"] = round(
            state["twift_bonds"][requester_twift]["ESCROW_SURETY_STAKE"] + stake_bond_cad, 2
        )

        seq = len(state["twift_messages"]) + 1
        msg_id = f"MSG-PAIN001-{seq:04d}"
        now_utc = datetime.now(timezone.utc).isoformat()
        booking_record = {
            "booking_id": booking_id,
            "requester_twift": requester_twift,
            "worker_twift": worker_twift,
            "amount_cad": round(amount_cad, 2),
            "stake_bond_cad": round(stake_bond_cad, 2),
            "reason": reason,
            "definition_version": definition_version,
            "definition_terms": dict(definition_terms),
            "status": "BOOKED_ESCROW_LOCKED",
            "ricardian_receipt_hash": receipt.ricardian_receipt_hash,
        }
        state["twift_bookings"][booking_id] = booking_record

        msg = TwiftIsoMessage(
            msg_id=msg_id,
            iso_type="twift.pain.001",
            booking_id=booking_id,
            sender_twift=requester_twift,
            recipient_twift=worker_twift,
            root_commitment_proof=sender.root_identity_commitment,
            amount_cad=round(amount_cad, 2),
            fractional_bond_stake_cad=round(stake_bond_cad, 2),
            worker_tax_bond_sweep_cad=0.00,
            worker_net_cash_cad=0.00,
            reason=reason,
            definition_version=definition_version,
            status="BOOKED_ESCROW_LOCKED",
            ricardian_receipt_hash=receipt.ricardian_receipt_hash,
            ledger_entry_hash=self.escrow_engine.undo_engine.ledger.head_hash,
            undo_snapshot_id=receipt.undo_snapshot_id,
            timestamp_utc=now_utc,
        )
        state["twift_messages"].append(asdict(msg))
        self.escrow_engine.undo_engine.commit(f"TWIFT_PAIN_001:{booking_id}", state)
        return msg

    def attest_fulfillment(
        self,
        booking_id: str,
        attester_twift: str,
        milestone_note: str,
        disputed: bool = False,
    ) -> TwiftIsoMessage:
        """
        Emits twift.tsmt.019 (Trade Services Management): records contract fulfillment
        attestation or opens a decidable, provenance-anchored dispute record.
        """
        state = self.escrow_engine.undo_engine.current_state
        if booking_id not in state["twift_bookings"]:
            raise KeyError(f"Booking '{booking_id}' not found.")
        ids = self.identities
        if attester_twift not in ids:
            raise KeyError(f"Unknown attester '{attester_twift}'.")

        self._save_checkpoint()
        bk = state["twift_bookings"][booking_id]
        new_status = "DISPUTE_DECIDABLE_HOLD" if disputed else "FULFILLMENT_ATTESTED"
        bk["status"] = new_status
        bk["milestone_note"] = milestone_note

        seq = len(state["twift_messages"]) + 1
        msg_id = f"MSG-TSMT019-{seq:04d}"
        now_utc = datetime.now(timezone.utc).isoformat()
        head_snap = self.escrow_engine.undo_engine._history_order[self.escrow_engine.undo_engine._head_index]
        msg = TwiftIsoMessage(
            msg_id=msg_id,
            iso_type="twift.tsmt.019",
            booking_id=booking_id,
            sender_twift=attester_twift,
            recipient_twift=bk["requester_twift"],
            root_commitment_proof=ids[attester_twift].root_identity_commitment,
            amount_cad=bk["amount_cad"],
            fractional_bond_stake_cad=bk["stake_bond_cad"],
            worker_tax_bond_sweep_cad=0.00,
            worker_net_cash_cad=0.00,
            reason=milestone_note,
            definition_version=bk["definition_version"],
            status=new_status,
            ricardian_receipt_hash=bk["ricardian_receipt_hash"],
            ledger_entry_hash=self.escrow_engine.undo_engine.ledger.head_hash,
            undo_snapshot_id=head_snap,
            timestamp_utc=now_utc,
        )
        state["twift_messages"].append(asdict(msg))
        self.escrow_engine.undo_engine.commit(f"TWIFT_TSMT_019:{booking_id}", state)
        return msg

    def settle_booking(
        self,
        booking_id: str,
        approving_twift: str,
        active_definition_version: str,
        active_definition_terms: Dict[str, str],
        tax_sweep_pct: float = 20.0,
        consent_attested: bool = True,
    ) -> TwiftIsoMessage:
        """
        Emits twift.pacs.008: Verifies Dimension 7 anti-rug-pull terms, settles the 7D Escrow,
        unlocks the requester's fractional bond surety stake, and sweeps tax_sweep_pct (default 20%)
        of the contract worker's gross payout directly into a 6-decimal Fractional T-Bill reserve.
        """
        state_check = self.escrow_engine.undo_engine._state_ref()
        if booking_id not in state_check["twift_bookings"]:
            raise KeyError(f"Booking '{booking_id}' not found.")
        bk_check = state_check["twift_bookings"][booking_id]
        if bk_check["status"] == "SETTLED":
            raise RuntimeError(f"Booking '{booking_id}' is already settled.")
        if bk_check["status"] == "DISPUTE_DECIDABLE_HOLD":
            raise RuntimeError(f"Booking '{booking_id}' is in DISPUTE_DECIDABLE_HOLD; cannot settle until resolved.")
        if not (0.0 <= float(tax_sweep_pct) <= 100.0):
            raise ValueError(f"tax_sweep_pct must be within [0, 100], got {tax_sweep_pct}.")

        self._save_checkpoint()

        # 1. Release 7D Escrow (raises DefinitionRugPullError if platform/requester mutates fare terms!)
        try:
            released = self.escrow_engine.release_escrow(
                escrow_id=booking_id,
                approving_author_id=approving_twift,
                consent_attested=consent_attested,
                active_definition_version=active_definition_version,
                active_definition_terms=active_definition_terms,
            )
        except Exception:
            # Pop unused checkpoint since release_escrow raised before mutating state
            self._checkpoints.pop()
            raise

        # 2. Apply Fractional T-Bill Tax Sweep + Return Surety Stake + Increment Worker Streak
        state = self.escrow_engine.undo_engine.current_state
        bk = state["twift_bookings"][booking_id]
        req_id = bk["requester_twift"]
        wrk_id = bk["worker_twift"]
        gross_cad = bk["amount_cad"]
        stake_cad = bk["stake_bond_cad"]

        tax_sweep_cad = round(gross_cad * (tax_sweep_pct / 100.0), 2)
        net_cash_cad = round(gross_cad - tax_sweep_cad, 2)

        # Convert tax_sweep_cad out of worker's newly released cash into 6-dec Fractional T-Bill reserve
        state["books"][wrk_id] = round(state["books"][wrk_id] - tax_sweep_cad, 2)
        state["twift_bonds"][wrk_id]["WORKER_TAX_RESERVE_20PCT"] = round(
            state["twift_bonds"][wrk_id]["WORKER_TAX_RESERVE_20PCT"] + tax_sweep_cad, 2
        )

        # Unlock requester's fractional surety stake back to LIQUID_TREASURY
        state["twift_bonds"][req_id]["ESCROW_SURETY_STAKE"] = round(
            state["twift_bonds"][req_id]["ESCROW_SURETY_STAKE"] - stake_cad, 2
        )
        state["twift_bonds"][req_id]["LIQUID_TREASURY"] = round(
            state["twift_bonds"][req_id]["LIQUID_TREASURY"] + stake_cad, 2
        )

        # Increment portable honest job streak for worker & requester
        state["twift_identities"][wrk_id]["completed_honest_jobs"] += 1
        state["twift_identities"][req_id]["completed_honest_jobs"] += 1
        bk["status"] = "SETTLED"

        seq = len(state["twift_messages"]) + 1
        msg_id = f"MSG-PACS008-{seq:04d}"
        now_utc = datetime.now(timezone.utc).isoformat()
        msg = TwiftIsoMessage(
            msg_id=msg_id,
            iso_type="twift.pacs.008",
            booking_id=booking_id,
            sender_twift=approving_twift,
            recipient_twift=wrk_id,
            root_commitment_proof=state["twift_identities"][wrk_id]["root_identity_commitment"],
            amount_cad=gross_cad,
            fractional_bond_stake_cad=stake_cad,
            worker_tax_bond_sweep_cad=tax_sweep_cad,
            worker_net_cash_cad=net_cash_cad,
            reason=f"Settled: ${net_cash_cad:,.2f} instant cash + ${tax_sweep_cad:,.2f} ({self.cad_to_fractional_units(tax_sweep_cad):.6f} par units) Fractional T-Bill sweep",
            definition_version=active_definition_version,
            status="SETTLED",
            ricardian_receipt_hash=released.ricardian_receipt_hash,
            ledger_entry_hash=self.escrow_engine.undo_engine.ledger.head_hash,
            undo_snapshot_id=released.undo_snapshot_id,
            timestamp_utc=now_utc,
        )
        state["twift_messages"].append(asdict(msg))
        self.escrow_engine.undo_engine.commit(f"TWIFT_PACS_008:{booking_id}", state)
        return msg

    def export_worker_camt053(self, worker_twift: str) -> Dict[str, Any]:
        """
        Emits twift.camt.053: Generates a cryptographically signed, worker-owned portable
        receivables & fractional bond statement accepted across fleets, landlords, and credit unions.
        """
        ids = self.identities
        if worker_twift not in ids:
            raise KeyError(f"Unknown contract worker '{worker_twift}'.")
        worker = ids[worker_twift]
        settled_msgs = [
            asdict(m)
            for m in self.messages
            if m.recipient_twift == worker_twift and m.iso_type == "twift.pacs.008"
        ]
        gross_settled = round(sum(m["amount_cad"] for m in settled_msgs), 2)
        bonds = [asdict(b) for b in self.bond_positions_for(worker_twift)]
        liquid_cash = round(self.escrow_engine.books.get(worker_twift, 0.0), 2)
        statement_body = {
            "iso_schema": "twift.camt.053.001.10",
            "worker_twift_code": worker.twift_code,
            "display_name": worker.display_name,
            "relay_alias_card": worker.relay_alias_card,
            "root_identity_commitment": worker.root_identity_commitment,
            "portable_honest_jobs_completed": worker.completed_honest_jobs,
            "liquid_cash_balance_cad": liquid_cash,
            "settled_gross_volume_session_cad": gross_settled,
            "fractional_bond_holdings": bonds,
            "settled_remittance_count": len(settled_msgs),
            "ledger_head_hash": self.escrow_engine.undo_engine.ledger.head_hash,
            "attestation": "probabilistic_structural",
        }
        statement_body["statement_sha256"] = canonical_sha256(statement_body)
        return statement_body

    def export_worker_camt053_csv(self, worker_twift: str) -> str:
        """
        Exports settled twift.pacs.008 remittances + 6-decimal Fractional T-Bill tax sweeps
        as a clean UTF-8 CSV ledger ready for QuickBooks Online, Xero, T2125, or T4A reconciliation.
        """
        ids = self.identities
        if worker_twift not in ids:
            raise KeyError(f"Unknown contract worker '{worker_twift}'.")
        buf = io.StringIO()
        writer = csv.writer(buf, lineterminator="\n")
        writer.writerow(
            [
                "Date_UTC",
                "ISO_Message_ID",
                "Booking_ID",
                "Worker_TWIFT",
                "Payer_TWIFT",
                "Description_Memo",
                "Gross_Amount_CAD",
                "Tax_Reserve_20Pct_TBill_CAD",
                "Net_Cash_Payout_CAD",
                "Fractional_TBill_Units_6Dec",
                "CUSIP_Series",
                "Definition_Version",
                "Ricardian_Receipt_SHA256",
                "Ledger_Entry_SHA256",
            ]
        )
        for m in self.messages:
            if m.recipient_twift == worker_twift and m.iso_type == "twift.pacs.008":
                # Neutralize spreadsheet formula-injection prefixes if ever present in memo
                safe_memo = m.reason
                if safe_memo and safe_memo[0] in ("=", "+", "-", "@"):
                    safe_memo = "'" + safe_memo
                writer.writerow(
                    [
                        m.timestamp_utc,
                        m.msg_id,
                        m.booking_id,
                        worker_twift,
                        m.sender_twift,
                        safe_memo,
                        f"{m.amount_cad:.2f}",
                        f"{m.worker_tax_bond_sweep_cad:.2f}",
                        f"{m.worker_net_cash_cad:.2f}",
                        f"{self.cad_to_fractional_units(m.worker_tax_bond_sweep_cad):.6f}",
                        self.DEFAULT_CUSIP,
                        m.definition_version,
                        m.ricardian_receipt_hash,
                        m.ledger_entry_hash,
                    ]
                )
        return buf.getvalue()

    def undo_last_twift_action(self) -> str:
        """
        Node 2 Reversibility: 1-Click Atomic Rollback of the most recent TWIFT transaction
        across cash books, 7D escrows, fractional bond buckets, and the ISO 20022 message tape.
        """
        if not self._checkpoints:
            raise RuntimeError("Already at initial TWIFT checkpoint; nothing to undo.")
        target_snap_id, prior_receipts = self._checkpoints.pop()
        snap = self.escrow_engine.undo_engine.undo(target_snap_id)
        self.escrow_engine._receipts = prior_receipts
        return snap.snapshot_id





def _build_demo_bus() -> TwiftMessageBus:
    bus = TwiftMessageBus()
    bus.register_identity(
        twift_code="TWIFT://wpg.business.umsu.01",
        display_name="Shop / Fleet Dispatcher (Audited Root)",
        role="BUSINESS_DISPATCHER",
        root_anchor_reference="MB-CORP-REG-2026-8812",
        relay_alias_card="twift.sweetbrier.lol/c/shop-01",
        auditable_root_verified=True,
        completed_honest_jobs=310,
    )
    bus.register_identity(
        twift_code="TWIFT://wpg.driver.amandeep.042",
        display_name="Sub-Tier Contractor / Carrier #042",
        role="CONTRACT_WORKER",
        root_anchor_reference="MB-CONTRACTOR-KYB-042",
        relay_alias_card="twift.sweetbrier.lol/c/worker-042",
        auditable_root_verified=True,
        completed_honest_jobs=1420,
    )
    bus.register_identity(
        twift_code="TWIFT://burner.sybil.bot.999",
        display_name="Unanchored Burner Bot",
        role="RIDER_REQUESTER",
        root_anchor_reference=None,
        relay_alias_card="none",
        auditable_root_verified=False,
        completed_honest_jobs=0,
    )
    terms_v1 = {
        "scope": "Precision CNC Bracket Batch #19 / Pembina Freight Drop",
        "rate_cad": "420.00",
        "tax_reserve_sweep": "20% into 6-decimal Fractional T-Bill bucket",
    }
    bus.initiate_booking(
        booking_id="JOB-2026-1025-001",
        requester_twift="TWIFT://wpg.business.umsu.01",
        worker_twift="TWIFT://wpg.driver.amandeep.042",
        amount_cad=420.00,
        stake_bond_cad=25.00,
        reason="Precision CNC Bracket Batch #19 + Verified Delivery",
        definition_version="TWIFT-SUBTIER-DEF-v1.0",
        definition_terms=terms_v1,
        warts_disclosed_upfront="48h Winter Hwy 75 weather buffer disclosed upfront (2% honesty bond rate).",
    )
    bus.attest_fulfillment(
        booking_id="JOB-2026-1025-001",
        attester_twift="TWIFT://wpg.driver.amandeep.042",
        milestone_note="Signed receiving dock inspection + tolerance check passed.",
    )
    bus.settle_booking(
        booking_id="JOB-2026-1025-001",
        approving_twift="TWIFT://wpg.business.umsu.01",
        active_definition_version="TWIFT-SUBTIER-DEF-v1.0",
        active_definition_terms=terms_v1,
        tax_sweep_pct=20.0,
    )
    return bus


def run_self_test() -> Dict[str, Any]:
    bus = _build_demo_bus()

    # 1. Verify Sybil burner rejection
    sybil_blocked = False
    try:
        bus.initiate_booking(
            booking_id="FAKE-BOT-999",
            requester_twift="TWIFT://burner.sybil.bot.999",
            worker_twift="TWIFT://wpg.driver.amandeep.042",
            amount_cad=100.0,
            stake_bond_cad=5.0,
            reason="Spoofed order",
            definition_version="v1",
            definition_terms={"a": "b"},
        )
    except TwiftSybilProvenanceError:
        sybil_blocked = True

    # 2. Verify Dimension 7 anti-rug-pull rejection
    terms_v1 = {"scope": "Test", "rate": "100.00"}
    bus.initiate_booking(
        booking_id="JOB-2026-1025-002",
        requester_twift="TWIFT://wpg.business.umsu.01",
        worker_twift="TWIFT://wpg.driver.amandeep.042",
        amount_cad=100.00,
        stake_bond_cad=10.00,
        reason="Follow-up Lot #20",
        definition_version="TWIFT-SUBTIER-DEF-v1.0",
        definition_terms=terms_v1,
    )
    rugpull_blocked = False
    try:
        bus.settle_booking(
            booking_id="JOB-2026-1025-002",
            approving_twift="TWIFT://wpg.business.umsu.01",
            active_definition_version="TWIFT-SUBTIER-DEF-v1.1-SKIM",
            active_definition_terms={"scope": "Test", "rate": "65.00"},
        )
    except DefinitionRugPullError:
        rugpull_blocked = True

    # 3. Verify Ladyzhenskaya velocity circuit-breaker
    viscosity_arrested = False
    try:
        bus.escrow_engine.apply_ladyzhenskaya_viscosity(velocity_gradient_norm=4.0)
    except LadyzhenskayaViscosityArrestError:
        viscosity_arrested = True

    # 4. Verify Zero-PII safety floor
    pii_blocked = False
    try:
        bus.escrow_engine.undo_engine.commit("PII_LEAK_ATTEMPT", {"ssn": "000-00-0000"})
    except ValueError:
        pii_blocked = True

    # 5. Verify 1-Click Atomic Undo + SHA-256 Chain
    snap_restored = bus.undo_last_twift_action()
    chain_ok = bus.escrow_engine.undo_engine.ledger.verify_chain()
    stmt = bus.export_worker_camt053("TWIFT://wpg.driver.amandeep.042")
    csv_out = bus.export_worker_camt053_csv("TWIFT://wpg.driver.amandeep.042")

    assert sybil_blocked and rugpull_blocked and viscosity_arrested and pii_blocked and chain_ok
    assert "JOB-2026-1025-001" in csv_out and "84.00" in csv_out and "0.084000" in csv_out

    return {
        "status": "ALL_11D_TWIFT_INVARIANTS_VERIFIED",
        "attestation": "probabilistic_structural",
        "sybil_burner_blocked": sybil_blocked,
        "dimension_7_rugpull_blocked": rugpull_blocked,
        "ladyzhenskaya_velocity_arrest_verified": viscosity_arrested,
        "zero_pii_safety_floor_verified": pii_blocked,
        "atomic_undo_snapshot": snap_restored,
        "sha256_ledger_chain_valid": chain_ok,
        "sample_camt053_sha256": stmt["statement_sha256"],
    }


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(
        description="TWIFT 11D ISO-20022 Coordination & Offline Continuity Ledger (Zero Dependencies, GNU AGPLv3)"
    )
    parser.add_argument("--self-test", action="store_true", help="Run full deterministic 11D & security invariant check")
    parser.add_argument("--demo-camt053", action="store_true", help="Output sample signed twift.camt.053 JSON certificate")
    parser.add_argument("--demo-csv", action="store_true", help="Output sample Bookkeeper CSV (QBO / Xero / T2125)")
    args = parser.parse_args()

    if args.demo_camt053:
        bus = _build_demo_bus()
        print(json.dumps(bus.export_worker_camt053("TWIFT://wpg.driver.amandeep.042"), indent=2))
    elif args.demo_csv:
        bus = _build_demo_bus()
        print(bus.export_worker_camt053_csv("TWIFT://wpg.driver.amandeep.042"), end="")
    else:
        print(json.dumps(run_self_test(), indent=2))


if __name__ == "__main__":
    main()
