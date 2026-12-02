"""Blind stratified audit: locking a sample, design weights and miss-rate bounds.

The audited quantity is the share of truly abnormal frames whose original
verdict was ``normal`` (a missed abnormality).  Sampling is stratified by the
original verdict, so every sampled frame keeps the design weight
``N_h / n_h`` of its stratum.  Unreturned, voided and contaminated frames are
unknown: they are never replaced, and the reported miss rate is bounded by
letting every unknown frame take its worst and best case.
"""
import hashlib
import json
import random

from src.domain.numeric import number


ALGORITHM = "lof"
ALGORITHM_VERSION = 1

RULE = {
    "metric": "miss_rate",
    "operator": "<=",
    "threshold": 0.10,
    "definition": "share of truly abnormal frames that the original verdict marked normal",
    "on_failure": "suspend_parameters_and_open_new_batch",
    "on_success": "reopen_parameters",
}

DEFAULT_SAMPLE_SIZE = 60


def parameter_key(parameters):
    """Identity of a parameter set, independent of insertion order."""
    payload = {
        "algorithm": ALGORITHM,
        "version": ALGORITHM_VERSION,
        "parameters": {name: parameters[name] for name in sorted(parameters)},
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(canonical.encode()).hexdigest()


def strata(records):
    """Group frame IDs by the original verdict.  Order is deterministic."""
    groups = {"flagged": [], "normal": []}
    for record in records:
        groups["flagged" if record["review"] else "normal"].append(record["id"])
    for members in groups.values():
        members.sort()
    return groups


def allocate(groups, sample_size):
    """Proportional allocation with at least one frame per non-empty stratum."""
    sizes = {name: len(members) for name, members in groups.items()}
    total = sum(sizes.values())
    if not 1 <= sample_size <= total:
        raise ValueError(f"sample_size must be between 1 and the {total} audited frames.")
    populated = [name for name in sizes if sizes[name] > 0]
    if sample_size < len(populated):
        raise ValueError("sample_size cannot cover every stratum at least once.")
    allocation = {name: 1 for name in populated}
    remaining = sample_size - len(populated)
    while remaining > 0:
        candidates = [name for name in populated if allocation[name] < sizes[name]]
        if not candidates:
            raise ValueError("sample_size exceeds the available frames.")
        chosen = max(
            candidates,
            key=lambda name: (sample_size * sizes[name] / total - allocation[name], sizes[name] - allocation[name], name),
        )
        allocation[chosen] += 1
        remaining -= 1
    return allocation, sizes


def select(groups, allocation, seed):
    """Draw the locked sample.  Weight is fixed by the design, not by the draw."""
    rng = random.Random(seed)
    picked = []
    for name in sorted(groups):
        count = allocation.get(name, 0)
        if not count:
            continue
        for frame_id in rng.sample(groups[name], count):
            picked.append((name, frame_id))
    return picked


def weight(groups, allocation, stratum):
    return len(groups[stratum]) / allocation[stratum]


def resolve(item):
    """Return ``(answer, unknown_reason)`` at close time for one audited frame."""
    if item["unknown_reason"] == "voided":
        return None, "voided"
    if item["submitted_at"] is None:
        return None, "not_returned"
    if item["dispatched_at"] is not None and item["dispatch_seq"] < item["submit_seq"]:
        # The frame reached the correction team before the blind sheet was in,
        # so the blind answer cannot be trusted.
        return None, "dispatched_first"
    return item["answer"], None


def estimate(items, limit, rule=RULE):
    """Worst-case bounds for the miss rate with unknown frames kept in place."""
    known_misses = 0.0
    known_caught = 0.0
    unknown_normal = 0.0
    unknown_flagged = 0.0
    counts = {"sampled": len(items), "known": 0, "unknown": 0,
              "misses": 0, "caught": 0,
              "unknown_voided": 0, "unknown_not_returned": 0, "unknown_dispatched_first": 0}
    for item in items:
        answer, reason = resolve(item)
        if reason is not None:
            counts["unknown"] += 1
            counts[f"unknown_{reason}"] += 1
            if item["stratum"] == "normal":
                unknown_normal += item["weight"]
            else:
                unknown_flagged += item["weight"]
            continue
        counts["known"] += 1
        if answer != "abnormal":
            continue
        if item["stratum"] == "normal":
            counts["misses"] += 1
            known_misses += item["weight"]
        else:
            counts["caught"] += 1
            known_caught += item["weight"]

    # The miss rate is misses / all truly abnormal frames.  An unknown frame is
    # never replaced; it is pushed to whichever side is worse.
    # Best case: normal-stratum unknowns are truly normal (drop out) and
    # flagged-stratum unknowns are caught abnormalities (enlarge the
    # denominator only).
    lower_den = known_misses + known_caught + unknown_flagged
    lower = known_misses / lower_den if lower_den > 0 else (0.0 if known_misses == 0 else None)
    # Worst case: normal-stratum unknowns are missed abnormalities (numerator
    # and denominator) and flagged-stratum unknowns are truly normal.
    upper_den = known_misses + known_caught + unknown_normal
    upper = (known_misses + unknown_normal) / upper_den if upper_den > 0 else None
    computable = upper is not None
    decision = "fail" if not computable or upper > limit else "pass"
    return {
        "metric": rule["metric"],
        "operator": rule["operator"],
        "limit": limit,
        "miss_rate_lower": None if lower is None else number(lower),
        "miss_rate_upper": None if upper is None else number(upper),
        "computable": computable,
        "decision": decision,
        "counts": counts,
    }
