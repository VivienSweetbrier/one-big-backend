"""One Big Backend — Bayesian M/G/c Queueing & Demand Forecasting Engine (`bayesian_queue.py`)
==============================================================================================
Origin: https://github.com/VivienSweetbrier/bayesian-queue
Attestation: probabilistic_structural | Modal Gate: □(Bayesian M/G/c Verifier)

Integrates Christopher Duguay's (`VivienSweetbrier/bayesian-queue`) Heavy-Tailed M/G/c
Weibull + Poisson Bayesian Queueing model directly into One Big Backend:

1. **Retail & Volunteer Staffing Forecasting (`obb-scheduling` V3)**:
   - Models customer/volunteer arrivals as a Poisson process with Gamma(2.0, 0.1) prior.
   - Models real-world, bursty service times (e.g., budtender consultations, key-cutting
     at Kildare Stop Shop, Friday 8pm-11pm rushes at Big Buds, parish checkouts) using a
     non-memoryless **Weibull(scale, k)** distribution where:
       E[S] = scale * Gamma(1 + 1/k)
       C_S^2 = Gamma(1 + 2/k) / Gamma(1 + 1/k)^2 - 1
       mu   = 1 / E[S]
       rho(c) = (lambda / mu) / c = rho(1) / c
   - Evaluates candidate staffing levels `c` against:
     a) **Manitoba Bill 56 statutory minimum staffing**,
     b) **The Empirical Thermodynamic Stability Bound**:
        `(P95(rho) + 0.1 * Var(rho)) < 1.0` and `P(rho >= 1.0) <= 0.05`, AND
     c) **Heavy-Tailed M/G/c Expected Queue Wait `W_q`** via Sakasegawa / Allen-Cunneen:
        `W_q = E[S] * ((1 + C_S^2) / 2) * (rho ** (sqrt(2*(c+1)) - 1)) / (c * (1 - rho))`.

2. **Database Connection Pool Saturation Shield ('Nothing Can Unplug It')**:
   - Predicts SQLite/Gunicorn worker saturation `P(rho >= 1.0)` under deadline spikes.

Implemented as a deterministic, zero-dependency **Conjugate Gamma-Poisson + Weibull
Monte Carlo** solver that samples single-channel traffic load `rho(1) = lambda / mu`
once and evaluates all staffing levels `c` in O(1) rescaling (`rho(c) = rho(1) / c`).
"""

import math
import random
from dataclasses import dataclass
from typing import List, Dict, Any, Optional, Tuple


@dataclass
class BayesianQueueWindowReport:
    window_label: str
    day: int
    start_minutes: int
    end_minutes: int
    scheduled_staff_c: int
    bill56_min_staff: int
    arrival_rate_per_hr: float
    weibull_k: float
    weibull_scale_hr: float
    mean_service_mins: float
    mean_rho: float
    hdi_95_low: float
    hdi_95_high: float
    p_saturation: float
    bound_metric: float
    is_thermodynamically_stable: bool
    recommended_optimal_c: int
    status_badge: str  # "STABLE", "BILL56_VIOLATION", "QUEUE_SATURATION_RISK"
    weibull_cs2: float = 1.0
    expected_wait_mins: Optional[float] = None
    recommended_wait_mins: Optional[float] = None


def weibull_squared_cv(weibull_k: float) -> float:
    """Exact squared coefficient of variation C_S^2 = Var(S) / E[S]^2 for Weibull(scale, k)."""
    k = max(0.25, float(weibull_k))
    g1 = math.gamma(1.0 + 1.0 / k)
    g2 = math.gamma(1.0 + 2.0 / k)
    return max(0.0, (g2 / (g1 * g1)) - 1.0)


def sakasegawa_wait_minutes(
    mean_service_mins: float,
    rho: float,
    num_channels_c: int,
    cs2: float,
    arrival_ca2: float = 1.0,
) -> float:
    """Sakasegawa (1977) / Allen-Cunneen M/G/c expected queue wait W_q in minutes.

    Formula:
        W_q = E[S] * ((c_a^2 + c_s^2) / 2) * (rho ** (sqrt(2*(c+1)) - 1)) / (c * (1 - rho))

    Reduces identically to exact Pollaczek-Khinchine for M/G/1 (c=1, c_a^2=1).
    Returns `float('inf')` when saturated (rho >= 1.0 or c <= 0).
    """
    if num_channels_c <= 0 or rho >= 1.0:
        return float("inf")
    if rho <= 0.0:
        return 0.0
    c = float(num_channels_c)
    exponent = math.sqrt(2.0 * (c + 1.0)) - 1.0
    var_factor = 0.5 * (max(0.0, float(arrival_ca2)) + max(0.0, float(cs2)))
    wait_mult = var_factor * (rho ** exponent) / (c * (1.0 - rho))
    return float(mean_service_mins) * wait_mult


def compute_hdi_95(sorted_samples: List[float]) -> Tuple[float, float]:
    """Compute the shortest-width 95% Highest Density Interval (HDI) from sorted samples."""
    n = len(sorted_samples)
    if n == 0:
        return 0.0, 0.0
    span = max(1, int(math.floor(0.95 * n)))
    if span >= n:
        return sorted_samples[0], sorted_samples[-1]
    best_width = float("inf")
    best_lo = sorted_samples[0]
    best_hi = sorted_samples[span]
    for i in range(n - span):
        lo = sorted_samples[i]
        hi = sorted_samples[i + span]
        w = hi - lo
        if w < best_width:
            best_width = w
            best_lo = lo
            best_hi = hi
    return best_lo, best_hi


def candidate_stability_bound(rho_samples: List[float]) -> Tuple[bool, float]:
    """
    The Heuristic Discovery Bound from `VivienSweetbrier/bayesian-queue`:
        p95_rho = percentile(rho_samples, 95.0)
        tail_volatility = var(rho_samples)
        return (p95_rho + (0.1 * tail_volatility)) < 1.0
    """
    if not rho_samples:
        return False, 999.0
    s = sorted(rho_samples)
    n = len(s)
    p95 = s[min(n - 1, int(0.95 * n))]
    mean_r = sum(s) / n
    var_r = sum((x - mean_r) ** 2 for x in s) / n
    metric = p95 + (0.1 * var_r)
    return (metric < 1.0), metric


def _candidate_bound_from_sorted_unit(sorted_unit_load: List[float], c: int) -> Tuple[bool, float, float]:
    """Evaluate stability bound and P(rho >= 1) in O(1) scaled statistics from sorted rho(1)."""
    n = len(sorted_unit_load)
    if n == 0 or c <= 0:
        return False, 999.0, 1.0
    inv_c = 1.0 / float(c)
    p95 = sorted_unit_load[min(n - 1, int(0.95 * n))] * inv_c
    mean_u = sum(sorted_unit_load) / n
    var_u = sum((x - mean_u) ** 2 for x in sorted_unit_load) / n
    var_r = var_u * (inv_c * inv_c)
    metric = p95 + (0.1 * var_r)
    p_sat = sum(1 for x in sorted_unit_load if x >= c) / n
    return (metric < 1.0), metric, p_sat


def sample_mgc_unit_load_mc(
    arrival_counts: List[int],
    weibull_k_obs: float,
    weibull_scale_hr_obs: float,
    num_samples: int = 1000,
    seed: int = 42,
) -> List[float]:
    """Sample single-server traffic intensity rho(1) = lambda / mu once.

    Because rho(c) = rho(1) / c scales identically in 1/c for fixed arrival and
    service posteriors, sampling rho(1) once avoids redundant Monte Carlo runs
    when searching across candidate channel counts c = 1..14.
    """
    rng = random.Random(seed)
    alpha_post = 2.0 + sum(arrival_counts)
    beta_post = 0.1 + len(arrival_counts)

    unit_load_samples: List[float] = []
    for _ in range(num_samples):
        # Sample arrival rate lambda from exact conjugate Gamma posterior
        # Note: random.gammavariate(alpha, scale) uses scale = 1 / rate
        lam = rng.gammavariate(alpha_post, 1.0 / beta_post)

        # Sample posterior uncertainty around Weibull concentration k and scale
        k_sample = max(0.35, rng.gauss(weibull_k_obs, 0.04 * weibull_k_obs))
        scale_sample = max(1e-4, rng.gauss(weibull_scale_hr_obs, 0.05 * weibull_scale_hr_obs))

        mean_service_time = scale_sample * math.gamma(1.0 + (1.0 / k_sample))
        unit_load_samples.append(lam * mean_service_time)

    return unit_load_samples


def sample_mgc_posterior_mc(
    arrival_counts: List[int],
    weibull_k_obs: float,
    weibull_scale_hr_obs: float,
    num_connections_c: int,
    num_samples: int = 1000,
    seed: int = 42,
) -> List[float]:
    """
    Samples the posterior distribution of traffic intensity:
        rho(c) = lambda / (c * mu) = rho(1) / c
    If `num_connections_c <= 0`, returns `[99.9] * num_samples` (instant saturation).
    """
    if num_connections_c <= 0:
        return [99.9] * num_samples

    unit_samples = sample_mgc_unit_load_mc(
        arrival_counts, weibull_k_obs, weibull_scale_hr_obs, num_samples=num_samples, seed=seed
    )
    inv_c = 1.0 / float(num_connections_c)
    return [u * inv_c for u in unit_samples]


def evaluate_window_mgc(
    window_label: str,
    day: int,
    start_minutes: int,
    end_minutes: int,
    scheduled_staff_c: int,
    bill56_min_staff: int,
    observed_hourly_arrivals: List[int],
    weibull_k: float,
    weibull_scale_mins: float,
) -> BayesianQueueWindowReport:
    """
    Runs the Bayesian M/G/c Verifier on a store or parish shift window and determines:
    1. Empirical saturation probability P(rho >= 1.0)
    2. Shortest-width 95% Highest Density Interval (HDI) for rho
    3. Heavy-tailed Sakasegawa / Allen-Cunneen M/G/c expected queue wait W_q (mins)
    4. Optimal staff count `c*` that satisfies BOTH Manitoba Bill 56 AND
       thermodynamic stability (P(rho >= 1.0) <= 5% and bound_metric < 1.0),
       computed in a single Monte Carlo pass using rho(c) = rho(1) / c.
    """
    scale_hr = weibull_scale_mins / 60.0
    mean_srv_mins = weibull_scale_mins * math.gamma(1.0 + (1.0 / weibull_k))
    cs2 = weibull_squared_cv(weibull_k)

    # Sample single-server traffic intensity rho(1) ONCE instead of up to 15 times!
    unit_samples = sample_mgc_unit_load_mc(
        observed_hourly_arrivals, weibull_k, scale_hr
    )
    sorted_unit = sorted(unit_samples)
    n = len(sorted_unit)

    if scheduled_staff_c <= 0:
        s_sorted = [99.9] * n
    else:
        inv_sched = 1.0 / float(scheduled_staff_c)
        s_sorted = [u * inv_sched for u in sorted_unit]

    mean_rho = sum(s_sorted) / n
    hdi_low, hdi_high = compute_hdi_95(s_sorted)
    p_sat = sum(1 for x in s_sorted if x >= 1.0) / n
    bound_ok, bound_val = candidate_stability_bound(s_sorted)

    is_stable = (
        scheduled_staff_c >= bill56_min_staff
        and p_sat <= 0.05
        and bound_ok
    )

    # Search for minimum optimal staff c* in O(1) rescaling of rho(1) (no extra MC loops)
    optimal_c = max(1, bill56_min_staff)
    found_c = False
    for cand_c in range(max(1, bill56_min_staff), 15):
        cand_bound_ok, _, cand_psat = _candidate_bound_from_sorted_unit(sorted_unit, cand_c)
        if cand_psat <= 0.05 and cand_bound_ok:
            optimal_c = cand_c
            found_c = True
            break
    if not found_c:
        optimal_c = 14

    wq_sched = sakasegawa_wait_minutes(mean_srv_mins, mean_rho, scheduled_staff_c, cs2)
    mean_rho_opt = (sum(sorted_unit) / n) / float(optimal_c)
    wq_opt = sakasegawa_wait_minutes(mean_srv_mins, mean_rho_opt, optimal_c, cs2)

    if scheduled_staff_c < bill56_min_staff:
        badge = "BILL56_AND_QUEUE_CRITICAL" if p_sat > 0.05 else "BILL56_VIOLATION"
    elif not is_stable:
        badge = "QUEUE_SATURATION_RISK"
    else:
        badge = "STABLE"

    arr_rate = (
        sum(observed_hourly_arrivals) / len(observed_hourly_arrivals)
        if observed_hourly_arrivals
        else (2.0 / 0.1)
    )

    return BayesianQueueWindowReport(
        window_label=window_label,
        day=day,
        start_minutes=start_minutes,
        end_minutes=end_minutes,
        scheduled_staff_c=scheduled_staff_c,
        bill56_min_staff=bill56_min_staff,
        arrival_rate_per_hr=arr_rate,
        weibull_k=weibull_k,
        weibull_scale_hr=scale_hr,
        mean_service_mins=mean_srv_mins,
        mean_rho=mean_rho,
        hdi_95_low=hdi_low,
        hdi_95_high=hdi_high,
        p_saturation=p_sat,
        bound_metric=bound_val,
        is_thermodynamically_stable=is_stable,
        recommended_optimal_c=optimal_c,
        status_badge=badge,
        weibull_cs2=cs2,
        expected_wait_mins=None if math.isinf(wq_sched) else round(wq_sched, 3),
        recommended_wait_mins=None if math.isinf(wq_opt) else round(wq_opt, 3),
    )


if __name__ == "__main__":
    print("=== BAYESIAN M/G/c QUEUEING ENGINE (WEIBULL HEAVY-TAILED VERIFIER) ===")
    # Test Big Buds Friday 8pm-11pm Rush (only 1 staff scheduled, k=0.8 heavy-tailed!)
    rep = evaluate_window_mgc(
        window_label="Friday Evening Rush (8:00 PM – 11:00 PM)",
        day=4,
        start_minutes=20 * 60,
        end_minutes=23 * 60,
        scheduled_staff_c=1,
        bill56_min_staff=2,
        observed_hourly_arrivals=[14, 16, 15, 18, 13, 17],
        weibull_k=0.80,
        weibull_scale_mins=5.5,
    )
    print(f"Window         : {rep.window_label}")
    print(f"Scheduled (c)  : {rep.scheduled_staff_c} staff (Bill 56 requires >= {rep.bill56_min_staff})")
    print(f"Mean Service   : {rep.mean_service_mins:.2f} mins (Weibull k={rep.weibull_k}, C_S^2={rep.weibull_cs2:.2f})")
    print(f"Posterior rho  : {rep.mean_rho:.2f} (95% HDI: [{rep.hdi_95_low:.2f}, {rep.hdi_95_high:.2f}])")
    print(f"P(Saturation)  : {rep.p_saturation * 100:.1f}%")
    print(f"Expected W_q   : {rep.expected_wait_mins if rep.expected_wait_mins is not None else 'SATURATED (inf)'} mins -> at c*={rep.recommended_optimal_c}: {rep.recommended_wait_mins} mins")
    print(f"Status         : {rep.status_badge} -> Optimal Staff c* = {rep.recommended_optimal_c}")
