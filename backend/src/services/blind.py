"""Blind audit service: lock a stratified sample, hide the original verdict,
collect answers, and compute the miss-rate bounds that gate the parameter set."""
import secrets

from src.database import pool
from src.domain import audit as stats
from src.enums import AuditAnswer, RoundState, RunState, SuspensionState
from src.errors import Problem
from src.models import audit, blind, datasets, runs


def _parameters(row):
    return {name: row["parameters"][name] for name in row["parameters"]}


def _measured(row):
    return {
        "diameter_mm": row["diameter_mm"],
        "fall_mps": row["fall_mps"],
        "small_fraction": row["small_fraction"],
        "drop_count": row["drop_count"],
    }


def _present(row):
    return {
        "id": row["id"], "run_id": row["run_id"], "dataset_id": row["dataset_id"],
        "parameters": row["parameters"], "parameter_key": row["parameter_key"],
        "seed": row["seed"], "sample_size": row["sample_size"],
        "miss_rate_limit": row["miss_rate_limit"], "state": row["state"],
        "created_at": row["created_at"], "closed_at": row["closed_at"],
    }


def open_round(run_id, data, actor_id):
    """Lock a sample.  The auditor never sees scores or the original verdict."""
    with pool.connection() as conn:
        locked = runs.retrieve(conn, run_id, lock=True)
        if locked is None:
            raise Problem(404, "run_missing", "Run was not found.")
        if locked["state"] != RunState.SUCCEEDED:
            raise Problem(409, "run_not_complete", "Blind audit requires a successful run.")
        parameters = _parameters(locked)
        key = stats.parameter_key(parameters)
        if blind.by_run(conn, run_id) is not None:
            raise Problem(409, "round_exists", "This run already has a blind audit round.")
        previous = blind.parameter_state(conn, key)
        if previous is not None and previous["state"] == SuspensionState.SUSPENDED:
            audited = blind.retrieve(conn, previous["round_id"])
            if audited is None or audited["dataset_id"] == locked["dataset_id"]:
                raise Problem(409, "parameters_suspended",
                              "This parameter set is suspended; audit it on a fresh batch first.")
        records = locked["report"]["artifact"]["records"]
        groups = stats.strata(records)
        try:
            allocation, sizes = stats.allocate(groups, data.sample_size)
        except ValueError as error:
            raise Problem(422, "invalid_sample", str(error)) from None
        seed = data.seed if data.seed is not None else secrets.randbits(63)
        picked = stats.select(groups, allocation, seed)
        # Measurements come from the source rows, not the scored artifact, so
        # the blind payload cannot leak the score or the verdict.
        source = {row["id"]: row for row in datasets.retrieve(conn, locked["dataset_id"])["rows"]}
        items = [
            (stratum, frame_id, stats.weight(groups, allocation, stratum), _measured(source[frame_id]))
            for stratum, frame_id in picked
        ]
        row = blind.create(conn, locked, parameters, key, seed, data.sample_size,
                           data.miss_rate_limit, items, actor_id)
        audit.record(conn, actor_id, "blind.opened", row["id"], {
            "run_id": str(run_id), "parameter_key": key,
            "strata": sizes, "allocation": allocation, "seed": seed,
        })
    return _present(row)


def rounds(limit, offset):
    with pool.connection() as conn:
        return [_present(row) for row in blind.latest(conn, limit, offset)]


def round_detail(round_id):
    with pool.connection() as conn:
        row = blind.retrieve(conn, round_id)
        if row is None:
            raise Problem(404, "round_missing", "Blind audit round was not found.")
        total = blind.count_items(conn, round_id)
    return {**_present(row), "result": row["result"], "total": total}


def dispatch(round_id, actor_id):
    """Hand the whole locked sample to the correction team; idempotent."""
    with pool.connection() as conn:
        row = blind.retrieve(conn, round_id, lock=True)
        if row is None:
            raise Problem(404, "round_missing", "Blind audit round was not found.")
        if row["state"] != RoundState.OPEN:
            raise Problem(409, "round_closed", "A closed round cannot be dispatched.")
        sent = blind.dispatch(conn, round_id)
        audit.record(conn, actor_id, "blind.dispatched", round_id, {"frames": len(sent)})
    return {"round_id": round_id, "dispatched": len(sent)}


def sheet(round_id, limit, offset):
    """The blind-facing page: no score, no original verdict, no stratum."""
    with pool.connection() as conn:
        row = blind.retrieve(conn, round_id)
        if row is None:
            raise Problem(404, "round_missing", "Blind audit round was not found.")
        total = blind.count_items(conn, round_id)
        items = blind.items(conn, round_id, limit, offset)
    return {
        "round_id": round_id, "total": total, "offset": offset,
        "items": [
            {
                "item_id": item["id"], "frame_id": item["frame_id"],
                **item["payload"],
                "dispatched_at": item["dispatched_at"],
                "submitted_at": item["submitted_at"],
                "answered": item["submitted_at"] is not None,
            }
            for item in items
        ],
    }


def _answer_view(item):
    return {
        "item_id": item["id"], "frame_id": item["frame_id"],
        "answer": item["answer"], "submitted_at": item["submitted_at"],
    }


def answer(round_id, item_id, data, actor_id):
    """Record one blind answer.  A resent answer is counted once."""
    value = AuditAnswer(data.answer)
    with pool.connection() as conn:
        row = blind.retrieve(conn, round_id, lock=True)
        if row is None:
            raise Problem(404, "round_missing", "Blind audit round was not found.")
        if row["state"] != RoundState.OPEN:
            raise Problem(409, "round_closed", "A closed round cannot receive answers.")
        item = blind.item(conn, round_id, item_id, lock=True)
        if item is None:
            raise Problem(404, "item_missing", "That frame is not in this round.")
        if item["unknown_reason"] == "voided":
            raise Problem(409, "item_voided", "This frame was voided.")
        if item["submitted_at"] is not None:
            if item["answer"] == value:
                return _answer_view(item)
            raise Problem(409, "answer_final", "This frame already has a blind answer.")
        saved = blind.submit_answer(conn, round_id, item_id, value.value)
        audit.record(conn, actor_id, "blind.answered", round_id, {"item": str(item_id)})
    return _answer_view(saved)


def void(round_id, item_id, actor_id):
    with pool.connection() as conn:
        row = blind.retrieve(conn, round_id, lock=True)
        if row is None:
            raise Problem(404, "round_missing", "Blind audit round was not found.")
        if row["state"] != RoundState.OPEN:
            raise Problem(409, "round_closed", "A closed round cannot be changed.")
        saved = blind.item(conn, round_id, item_id, lock=True)
        if saved is None:
            raise Problem(404, "item_missing", "That frame is not in this round.")
        if saved["submitted_at"] is not None:
            raise Problem(409, "item_submitted", "A frame with a blind answer cannot be voided.")
        saved, changed = blind.void(conn, round_id, item_id)
        audit.record(conn, actor_id, "blind.voided", round_id, {"item": str(item_id), "changed": changed})
    return {"item_id": saved["id"], "frame_id": saved["frame_id"], "unknown_reason": saved["unknown_reason"]}


def close(round_id, actor_id):
    """Freeze the bounds and gate the parameter set on the upper bound."""
    with pool.connection() as conn:
        row = blind.retrieve(conn, round_id, lock=True)
        if row is None:
            raise Problem(404, "round_missing", "Blind audit round was not found.")
        if row["state"] == RoundState.CLOSED:
            return row["result"]
        items = blind.all_items(conn, round_id)
        result = stats.estimate(items, row["miss_rate_limit"])
        result = {**result, "action": (
            "suspend_parameters_and_open_new_batch" if result["decision"] == "fail"
            else "parameters_cleared")}
        result["round_id"] = str(round_id)
        blind.close(conn, round_id, result)
        state = SuspensionState.SUSPENDED if result["decision"] == "fail" else SuspensionState.CLEARED
        reason = (
            f"miss-rate upper bound {result['miss_rate_upper']} exceeds limit {row['miss_rate_limit']}."
            if result["decision"] == "fail"
            else f"miss-rate upper bound {result['miss_rate_upper']} is within limit {row['miss_rate_limit']}."
        )
        if not result["computable"]:
            reason = "The miss rate cannot be computed from the returned frames."
        blind.record_parameter(conn, row["parameter_key"], row["parameters"], state,
                               round_id, result["miss_rate_upper"], row["miss_rate_limit"], reason)
        audit.record(conn, actor_id, "blind.closed", round_id, {
            "decision": result["decision"], "upper": result["miss_rate_upper"],
            "lower": result["miss_rate_lower"], "computable": result["computable"],
        })
    return result


def eligibility(parameters):
    """Whether a parameter set may start a fresh batch."""
    key = stats.parameter_key(parameters)
    with pool.connection() as conn:
        state = blind.parameter_state(conn, key)
    return {
        "parameter_key": key,
        "eligible": state is None or state["state"] != SuspensionState.SUSPENDED,
        "state": None if state is None else state["state"],
        "reason": None if state is None else state["reason"],
    }
