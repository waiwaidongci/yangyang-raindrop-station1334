from src.database import pool
from src.domain import audit as stats
from src.enums import RunState, SuspensionState, Verdict
from src.errors import Problem
from src.models import audit, blind, reviews, runs


def read(run_id):
    with pool.connection() as conn:
        review = reviews.retrieve(conn, run_id)
    if review is None:
        raise Problem(404, "review_missing", "The run has no final review.")
    return review


def decide(run_id, actor_id, data):
    with pool.connection() as conn:
        run = runs.retrieve(conn, run_id, lock=True)
        if run is None:
            raise Problem(404, "run_missing", "Run was not found.")
        existing = reviews.retrieve(conn, run_id)
        if existing is not None:
            if existing["verdict"] == data.verdict and existing["note"] == data.note:
                return existing
            raise Problem(409, "review_finalized", "This run already has a final review.")
        if run["state"] != RunState.SUCCEEDED:
            raise Problem(409, "run_not_complete", "Review requires a successful run.")
        if data.verdict == Verdict.APPROVE and not run["report"]["handoff"]["eligible"]:
            raise Problem(409, "gate_not_met", "The reported value did not meet the handoff rule.")
        # A clean later batch can clear the parameter set, but it cannot vouch
        # for output that this very run's own blind audit failed.
        own_round = blind.by_run(conn, run_id)
        own = blind.retrieve(conn, own_round["id"]) if own_round else None
        if (data.verdict == Verdict.APPROVE and own is not None
                and own["state"] == "closed" and own["result"]["decision"] == "fail"):
            raise Problem(409, "audit_failed",
                          "This run failed its own blind audit and cannot be approved.")
        suspended = blind.parameter_state(conn, stats.parameter_key(run["parameters"]))
        if (data.verdict == Verdict.APPROVE and suspended is not None
                and suspended["state"] == SuspensionState.SUSPENDED):
            raise Problem(409, "parameters_suspended",
                          "These parameters failed the blind audit; a fresh batch must pass first.")
        review = reviews.create(conn, run_id, actor_id, data)
        audit.record(conn, actor_id, "review.finalized", run_id, {"verdict": data.verdict.value})
        return review
