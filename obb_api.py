# SPDX-License-Identifier: AGPL-3.0-or-later
"""One Big Backend — Bridge 2 JSON API Blueprint & DarkSnail Optional Compute Hooks (`obb_api.py`).

Provides:
1. Reusable `/api/v1/health` + `/api/v1/info` JSON blueprint scaffold for all OBB Flask apps.
2. Optional `fortchuck_project_linear_box` bridge (exact `fortchuck.project_linear_box(z, lower, upper, a, b)`
   or C-ABI `FORTCHUCK_LIB` ctypes call) with an exact O(d log d) pure-Python piecewise-linear
   KKT projection fallback (`<= 1e-14` feasibility).
"""

from __future__ import annotations

import ctypes
import os
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from flask import Blueprint, jsonify


def detect_darksnail_bridges() -> Dict[str, Any]:
    """Non-intrusively detect optional DarkSnail native/Python Bridge 2 providers."""
    fortchuck_py = False
    try:
        import fortchuck as _fc  # type: ignore
        fortchuck_py = hasattr(_fc, "project_linear_box")
    except Exception:
        fortchuck_py = False

    fortchuck_lib = bool(os.environ.get("FORTCHUCK_LIB") and os.path.exists(os.environ["FORTCHUCK_LIB"]))
    triad_lib = bool(os.environ.get("TRIAD_CORE_LIB") and os.path.exists(os.environ["TRIAD_CORE_LIB"]))
    earthsnail_lib = bool(os.environ.get("EARTHSNAIL_LIB") and os.path.exists(os.environ["EARTHSNAIL_LIB"]))

    return {
        "fortchuck_linear_box": "native_python" if fortchuck_py else ("native_ctypes" if fortchuck_lib else "pure_python_exact_fallback"),
        "triad_core_morse": "native_ctypes" if triad_lib else "pure_python_fallback",
        "earthsnail_morse": "native_ctypes" if earthsnail_lib else "pure_python_fallback",
    }


def _pure_python_project_linear_box(
    z: Sequence[float],
    lower: Sequence[float],
    upper: Sequence[float],
    a: Sequence[float],
    b: float,
    tol: float = 1e-14,
) -> Tuple[List[float], float]:
    """Exact O(d log d) Euclidean projection onto {w in [lower, upper]^d : a^T w = b}.

    Solves min 0.5 * ||w - z||_2^2 s.t. lower_i <= w_i <= upper_i and sum_i a_i w_i = b.
    By KKT optimality, w_i(nu) = clip(z_i - nu * a_i, lower_i, upper_i), and
    g(nu) = sum_i a_i * w_i(nu) - b is continuous, piecewise-linear, and monotonically
    non-increasing in nu.
    """
    d = len(z)
    if d == 0 or len(lower) != d or len(upper) != d or len(a) != d:
        raise ValueError("z, lower, upper, and a must be non-empty 1D sequences of equal length.")

    zf = [float(v) for v in z]
    lf = [float(v) for v in lower]
    uf = [float(v) for v in upper]
    af = [float(v) for v in a]
    bf = float(b)

    for i in range(d):
        if lf[i] > uf[i] + 1e-15:
            raise ValueError(f"Invalid box bounds at index {i}: lower={lf[i]} > upper={uf[i]}")
        if lf[i] > uf[i]:
            mid = 0.5 * (lf[i] + uf[i])
            lf[i] = uf[i] = mid

    b_min = sum(af[i] * (lf[i] if af[i] >= 0.0 else uf[i]) for i in range(d))
    b_max = sum(af[i] * (uf[i] if af[i] >= 0.0 else lf[i]) for i in range(d))
    scale_tol = tol * max(1.0, abs(bf), abs(b_min), abs(b_max))

    if bf < b_min - scale_tol or bf > b_max + scale_tol:
        raise ValueError(
            f"Infeasible linear-box constraint: b={bf:.6g} outside [{b_min:.6g}, {b_max:.6g}]."
        )

    def _eval_w(nu: float) -> List[float]:
        out: List[float] = []
        for i in range(d):
            val = zf[i] - nu * af[i]
            if val < lf[i]:
                val = lf[i]
            elif val > uf[i]:
                val = uf[i]
            out.append(val)
        return out

    def _g(nu: float) -> float:
        total = 0.0
        for i in range(d):
            val = zf[i] - nu * af[i]
            if val < lf[i]:
                val = lf[i]
            elif val > uf[i]:
                val = uf[i]
            total += af[i] * val
        return total - bf

    # Collect exact slope-change breakpoints where z_i - nu * a_i hits lower_i or upper_i
    breakpoints: List[float] = []
    for i in range(d):
        if af[i] != 0.0:
            breakpoints.append((zf[i] - lf[i]) / af[i])
            breakpoints.append((zf[i] - uf[i]) / af[i])

    if not breakpoints:
        # All a_i == 0 and b ~= 0 -> plain box clip
        return _eval_w(0.0), 0.0

    pts = sorted(set(breakpoints))
    # Clamp to boundary solutions if b is at extreme feasible limits
    g_left = _g(pts[0])
    if g_left <= scale_tol:
        return _eval_w(pts[0]), pts[0]
    g_right = _g(pts[-1])
    if g_right >= -scale_tol:
        return _eval_w(pts[-1]), pts[-1]

    # Binary search for the unique bracket [pts[lo], pts[lo+1]] where g crosses 0
    lo, hi = 0, len(pts) - 1
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if _g(pts[mid]) > 0.0:
            lo = mid
        else:
            hi = mid

    nu_lo, nu_hi = pts[lo], pts[hi]
    g_lo, g_hi = _g(nu_lo), _g(nu_hi)
    if abs(g_lo - g_hi) <= 1e-30:
        nu_star = 0.5 * (nu_lo + nu_hi)
    else:
        # g(nu) is strictly affine on [nu_lo, nu_hi] -> exact linear interpolation!
        nu_star = nu_lo + (nu_hi - nu_lo) * (g_lo / (g_lo - g_hi))
    return _eval_w(nu_star), float(nu_star)


def fortchuck_project_linear_box(
    z: Sequence[float],
    lower: Sequence[float],
    upper: Sequence[float],
    a: Sequence[float],
    b: float,
) -> Tuple[List[float], float, str]:
    """Project `z` onto `{w in [lower, upper]^d : a^T w = b}`.

    Tries native DarkSnail `fortchuck` (`fortchuck.project_linear_box` Python binding,
    then `FORTCHUCK_LIB` ctypes `fortchuck_project_linear_box`) and falls back seamlessly
    to an exact pure-Python O(d log d) KKT solver.

    Returns `(projected_list, nu_multiplier, backend_used)`.
    """
    # 1. Optional native Python `fortchuck` package (verified arg order: z, lower, upper, a, b)
    try:
        import fortchuck as _fc  # type: ignore

        proj_arr, nu_val = _fc.project_linear_box(z, lower, upper, a, float(b))
        return [float(x) for x in proj_arr], float(nu_val), "fortchuck_python"
    except ValueError:
        raise
    except Exception:
        pass

    # 2. Optional direct C-ABI ctypes binding via FORTCHUCK_LIB (fortchuck.h:166)
    lib_path = os.environ.get("FORTCHUCK_LIB", "").strip()
    if lib_path and os.path.exists(lib_path):
        try:
            lib = ctypes.CDLL(lib_path)
            fn = lib.fortchuck_project_linear_box
            fn.argtypes = [
                ctypes.c_int32,
                ctypes.POINTER(ctypes.c_double),
                ctypes.POINTER(ctypes.c_double),
                ctypes.POINTER(ctypes.c_double),
                ctypes.c_double,
                ctypes.POINTER(ctypes.c_double),
                ctypes.POINTER(ctypes.c_double),
            ]
            fn.restype = ctypes.c_int32

            d = len(z)
            arr_t = ctypes.c_double * d
            c_l = arr_t(*[float(v) for v in lower])
            c_u = arr_t(*[float(v) for v in upper])
            c_a = arr_t(*[float(v) for v in a])
            c_z = arr_t(*[float(v) for v in z])
            nu_out = ctypes.c_double(0.0)
            st = int(fn(d, c_l, c_u, c_a, float(b), c_z, ctypes.byref(nu_out)))
            if st == 0:
                return [float(c_z[i]) for i in range(d)], float(nu_out.value), "fortchuck_ctypes"
            raise ValueError(f"fortchuck_project_linear_box failed with C-ABI status {st}")
        except ValueError:
            raise
        except Exception:
            pass

    # 3. Exact pure-Python O(d log d) KKT piecewise-linear projection fallback
    proj, nu = _pure_python_project_linear_box(z, lower, upper, a, float(b))
    return proj, nu, "pure_python_exact"


def create_api_v1_blueprint(
    service_name: str,
    version: str = "1.0.0",
    health_probe: Optional[Callable[[], Dict[str, Any]]] = None,
    extra_info: Optional[Dict[str, Any]] = None,
) -> Blueprint:
    """Create a reusable `/api/v1` JSON blueprint with `/api/v1/health` and `/api/v1/info`."""
    bp = Blueprint(f"obb_api_v1_{service_name.replace('-', '_')}", __name__, url_prefix="/api/v1")

    @bp.route("/health", methods=["GET"])
    def api_v1_health():
        payload: Dict[str, Any] = {
            "status": "ok",
            "service": service_name,
            "version": version,
            "api_version": "v1",
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "bridges": detect_darksnail_bridges(),
        }
        if health_probe is not None:
            try:
                extra = health_probe() or {}
                payload.update(extra)
            except Exception as exc:
                payload["status"] = "degraded"
                payload["probe_error"] = str(exc)
                return jsonify(payload), 503
        return jsonify(payload), 200

    @bp.route("/info", methods=["GET"])
    def api_v1_info():
        payload: Dict[str, Any] = {
            "service": service_name,
            "version": version,
            "api_version": "v1",
            "license": "AGPL-3.0-or-later",
            "bridges": detect_darksnail_bridges(),
        }
        if extra_info:
            payload.update(extra_info)
        return jsonify(payload), 200

    return bp
