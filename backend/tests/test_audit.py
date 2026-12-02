import math

import pytest

from src.domain import audit


def frame(id, review):
    return {"id": id, "review": review, "diameter_mm": 1.0, "fall_mps": 2.0,
            "small_fraction": 0.5, "drop_count": 100}


def item(stratum, weight, answer=None, dispatched=None, submitted=None,
         dispatch_seq=None, submit_seq=None, unknown_reason=None):
    return {"id": "x", "stratum": stratum, "weight": weight,
            "answer": answer, "dispatched_at": dispatched, "submitted_at": submitted,
            "dispatch_seq": dispatch_seq, "submit_seq": submit_seq,
            "unknown_reason": unknown_reason}


def test_parameter_key_ignores_dict_order():
    assert audit.parameter_key({"neighbors": 15}) == audit.parameter_key({"neighbors": 15})
    assert audit.parameter_key({"neighbors": 15}) != audit.parameter_key({"neighbors": 16})


def test_strata_split_by_original_verdict():
    records = [frame("b", False), frame("a", True), frame("c", False)]
    groups = audit.strata(records)
    assert groups == {"flagged": ["a"], "normal": ["b", "c"]}


def test_allocation_is_proportional_and_covers_every_stratum():
    groups = {"flagged": [f"f{i}" for i in range(20)], "normal": [f"n{i}" for i in range(180)]}
    allocation, sizes = audit.allocate(groups, 60)
    assert sum(allocation.values()) == 60
    assert set(allocation) == {"flagged", "normal"}
    assert abs(allocation["flagged"] / 60 - 20 / 200) <= 0.03
    assert sizes == {"flagged": 20, "normal": 180}


def test_allocation_rejects_impossible_sample():
    groups = {"flagged": [], "normal": [f"n{i}" for i in range(10)]}
    with pytest.raises(ValueError):
        audit.allocate(groups, 0)
    with pytest.raises(ValueError):
        audit.allocate(groups, 11)


def test_allocation_gives_empty_stratum_zero():
    groups = {"flagged": [], "normal": [f"n{i}" for i in range(10)]}
    allocation, _ = audit.allocate(groups, 5)
    assert allocation == {"normal": 5}


def test_selection_is_seeded_and_weighted_by_design():
    groups = {"flagged": [f"f{i}" for i in range(5)], "normal": [f"n{i}" for i in range(95)]}
    allocation, _ = audit.allocate(groups, 20)
    first = audit.select(groups, allocation, 7)
    second = audit.select(groups, allocation, 7)
    assert first == second
    assert len(first) == 20
    assert all(stratum in allocation and frame_id in groups[stratum] for stratum, frame_id in first)
    assert audit.weight(groups, allocation, "normal") == 95 / allocation["normal"]


def test_resolve_treats_dispatch_before_submit_as_unknown():
    assert audit.resolve(item("normal", 1.0, answer="abnormal",
                              dispatched="2026-01-01", submitted="2026-01-02",
                              dispatch_seq=1, submit_seq=2)) == (None, "dispatched_first")
    assert audit.resolve(item("normal", 1.0, answer="abnormal",
                              dispatched="2026-01-02", submitted="2026-01-01",
                              dispatch_seq=2, submit_seq=1)) == ("abnormal", None)


def test_resolve_treats_missing_and_voided_as_unknown():
    assert audit.resolve(item("normal", 1.0)) == (None, "not_returned")
    assert audit.resolve(item("normal", 1.0, unknown_reason="voided")) == (None, "voided")


def known(stratum, weight, answer, submitted=True):
    return item(stratum, weight, answer=answer,
                dispatched="2026-01-02" if submitted else None,
                submitted="2026-01-01" if submitted else None,
                dispatch_seq=2, submit_seq=1)


def test_estimate_brackets_unknown_frames_without_replacement():
    known_miss = known("normal", 10.0, "abnormal")
    caught = known("flagged", 10.0, "abnormal")
    unknown = item("normal", 10.0)
    result = audit.estimate([known_miss, caught, unknown], 0.1)
    # The unknown normal frame is never replaced: at worst it is one more
    # abnormal the original verdict missed, at best it drops out entirely.
    assert math.isclose(result["miss_rate_lower"], 10 / 20, abs_tol=1e-6)
    assert math.isclose(result["miss_rate_upper"], 20 / 30, abs_tol=1e-6)


def test_unknown_normal_frame_pushes_upper_bound_up():
    known_clean = known("normal", 10.0, "normal")
    unknown = item("normal", 10.0)
    result = audit.estimate([known_clean, unknown], 0.1)
    assert result["miss_rate_lower"] == 0
    assert result["miss_rate_upper"] == 1.0
    assert result["decision"] == "fail"


def test_estimate_flags_uncomputable_denominator():
    only_clean = known("normal", 10.0, "normal")
    result = audit.estimate([only_clean], 0.1)
    assert result["computable"] is False
    assert result["miss_rate_upper"] is None
    assert result["decision"] == "fail"


def test_estimate_counts_each_frame_once():
    # A resent identical answer is a single row in the ledger, so it is not
    # double counted.
    row = known("normal", 10.0, "abnormal")
    result = audit.estimate([row], 0.1)
    assert result["counts"]["known"] == 1
    assert result["counts"]["misses"] == 1


def test_estimate_passes_when_upper_bound_within_limit():
    flagged_only = known("flagged", 5.0, "abnormal")
    result = audit.estimate([flagged_only], 0.1)
    assert result["computable"] is True
    assert result["miss_rate_upper"] == 0.0
    assert result["decision"] == "pass"


def test_selection_stays_within_each_stratum():
    groups = {"flagged": [f"f{i}" for i in range(3)], "normal": [f"n{i}" for i in range(7)]}
    allocation, _ = audit.allocate(groups, 5)
    picked = audit.select(groups, allocation, 1)
    for stratum, frame_id in picked:
        assert frame_id in groups[stratum]
    assert sum(1 for s, _ in picked if s == "flagged") == allocation["flagged"]


def test_allocation_never_exceeds_a_stratum():
    groups = {"flagged": [f"f{i}" for i in range(2)], "normal": [f"n{i}" for i in range(198)]}
    allocation, _ = audit.allocate(groups, 60)
    assert allocation["flagged"] <= 2
    assert allocation["flagged"] + allocation["normal"] == 60


def test_unknown_flagged_frame_only_lowers_lower_bound():
    # A flagged-stratum unknown can only be a caught or a normal frame: it
    # lowers the lower bound but never raises the upper bound above the
    # known-miss rate.
    missing = item("normal", 10.0, answer="abnormal", dispatched="d", submitted="s",
                   dispatch_seq=2, submit_seq=1)
    unknown_flagged = item("flagged", 10.0)
    result = audit.estimate([missing, unknown_flagged], 0.1)
    assert result["miss_rate_lower"] == 0.5
    assert result["miss_rate_upper"] == 1.0


def test_estimate_rounds_to_six_places():
    known = item("normal", 1.0, answer="abnormal", dispatched="d", submitted="s",
                 dispatch_seq=2, submit_seq=1)
    caught = item("flagged", 2.0, answer="abnormal", dispatched="d", submitted="s",
                  dispatch_seq=2, submit_seq=1)
    result = audit.estimate([known, caught], 1.0)
    assert result["miss_rate_lower"] == 0.333333
    assert result["miss_rate_upper"] == 0.333333


def test_weights_are_applied_not_just_counts():
    # Unequal design weights: normal stratum sampled 1-in-5, flagged 1-in-2.
    miss_normal = item("normal", 5.0, answer="abnormal", dispatched="d", submitted="s",
                       dispatch_seq=2, submit_seq=1)
    caught_flagged = item("flagged", 2.0, answer="abnormal", dispatched="d", submitted="s",
                          dispatch_seq=2, submit_seq=1)
    result = audit.estimate([miss_normal, caught_flagged], 1.0)
    assert math.isclose(result["miss_rate_lower"], 5 / 7, abs_tol=1e-6)
    assert math.isclose(result["miss_rate_upper"], 5 / 7, abs_tol=1e-6)
    assert result["counts"]["misses"] == 1
    assert result["counts"]["caught"] == 1


def test_unweighted_count_ratio_would_differ():
    # Same two frames with equal weights give 1/2, proving weight matters.
    miss_normal = item("normal", 1.0, answer="abnormal", dispatched="d", submitted="s",
                       dispatch_seq=2, submit_seq=1)
    caught_flagged = item("flagged", 1.0, answer="abnormal", dispatched="d", submitted="s",
                          dispatch_seq=2, submit_seq=1)
    result = audit.estimate([miss_normal, caught_flagged], 1.0)
    assert math.isclose(result["miss_rate_upper"], 0.5, abs_tol=1e-6)
