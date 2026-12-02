from uuid import uuid4

from psycopg.types.json import Jsonb


SUMMARY = "id, run_id, dataset_id, parameters, parameter_key, seed, sample_size, miss_rate_limit, state, created_by, created_at, closed_at"


def create(conn, run, parameters, key, seed, sample_size, miss_rate_limit, items, actor_id):
    round_id = uuid4()
    row = conn.execute(
        f"""INSERT INTO blind_rounds(id,run_id,dataset_id,parameters,parameter_key,seed,sample_size,
            miss_rate_limit,created_by) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING {SUMMARY}""",
        (round_id, run["id"], run["dataset_id"], Jsonb(parameters), key, seed, sample_size,
         miss_rate_limit, actor_id),
    ).fetchone()
    for stratum, frame_id, weight, payload in items:
        conn.execute(
            "INSERT INTO blind_items(id,round_id,frame_id,stratum,weight,payload) VALUES (%s,%s,%s,%s,%s,%s)",
            (uuid4(), round_id, frame_id, stratum, weight, Jsonb(payload)),
        )
    return row


def retrieve(conn, round_id, lock=False):
    statement = "SELECT * FROM blind_rounds WHERE id=%s"
    if lock:
        statement += " FOR UPDATE"
    return conn.execute(statement, (round_id,)).fetchone()


def by_run(conn, run_id):
    return conn.execute("SELECT id FROM blind_rounds WHERE run_id=%s", (run_id,)).fetchone()


def latest(conn, limit, offset):
    return conn.execute(
        f"SELECT {SUMMARY} FROM blind_rounds ORDER BY created_at DESC, id DESC LIMIT %s OFFSET %s",
        (limit, offset),
    ).fetchall()


def count_items(conn, round_id):
    return conn.execute(
        "SELECT count(*) AS total FROM blind_items WHERE round_id=%s", (round_id,),
    ).fetchone()["total"]


def items(conn, round_id, limit, offset):
    return conn.execute(
        """SELECT id, frame_id, stratum, weight, payload, dispatched_at, submitted_at, answer, unknown_reason
        FROM blind_items WHERE round_id=%s ORDER BY id LIMIT %s OFFSET %s""",
        (round_id, limit, offset),
    ).fetchall()


def all_items(conn, round_id):
    return conn.execute(
        """SELECT id, stratum, weight, dispatched_at, dispatch_seq, submitted_at, submit_seq, answer, unknown_reason
        FROM blind_items WHERE round_id=%s ORDER BY id""", (round_id,),
    ).fetchall()


def reserve(conn, round_id, count):
    """Allocate a contiguous block of confirmation sequence numbers."""
    row = conn.execute(
        "UPDATE blind_rounds SET next_seq=next_seq+%s WHERE id=%s RETURNING next_seq-%s AS base",
        (count, round_id, count),
    ).fetchone()
    return row["base"]


def dispatch(conn, round_id):
    """Hand the sampled suspicion frames to the correction team, idempotently."""
    pending = conn.execute(
        """SELECT id FROM blind_items WHERE round_id=%s AND stratum='flagged'
        AND dispatched_at IS NULL ORDER BY id""", (round_id,),
    ).fetchall()
    if not pending:
        return []
    base = reserve(conn, round_id, len(pending))
    for offset, item in enumerate(pending):
        conn.execute(
            "UPDATE blind_items SET dispatched_at=now(), dispatch_seq=%s WHERE id=%s",
            (base + offset, item["id"]),
        )
    return pending


def item(conn, round_id, item_id, lock=False):
    statement = "SELECT * FROM blind_items WHERE round_id=%s AND id=%s"
    if lock:
        statement += " FOR UPDATE"
    return conn.execute(statement, (round_id, item_id)).fetchone()


def submit_answer(conn, round_id, item_id, value):
    base = reserve(conn, round_id, 1)
    conn.execute(
        "UPDATE blind_items SET submitted_at=now(), submit_seq=%s, answer=%s WHERE id=%s",
        (base, value, item_id),
    )
    return item(conn, round_id, item_id)


def void(conn, round_id, item_id):
    changed = conn.execute(
        """UPDATE blind_items SET unknown_reason='voided'
        WHERE round_id=%s AND id=%s AND submitted_at IS NULL AND unknown_reason IS DISTINCT FROM 'voided'""",
        (round_id, item_id),
    ).rowcount
    return item(conn, round_id, item_id), changed == 1


def close(conn, round_id, result):
    return conn.execute(
        """UPDATE blind_rounds SET state='closed', result=%s, closed_at=now() WHERE id=%s
        RETURNING id""", (Jsonb(result), round_id),
    ).fetchone()


def record_parameter(conn, key, parameters, state, round_id, upper, limit, reason):
    return conn.execute(
        """INSERT INTO parameter_decisions(parameter_key,parameters,state,round_id,upper_bound,
        miss_rate_limit,reason) VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING id, decided_at""",
        (key, Jsonb(parameters), state, round_id, upper, limit, reason),
    ).fetchone()


def parameter_state(conn, key):
    return conn.execute(
        """SELECT parameter_key, parameters, state, round_id, upper_bound, miss_rate_limit, reason, decided_at
        FROM parameter_decisions WHERE parameter_key=%s ORDER BY id DESC LIMIT 1""", (key,),
    ).fetchone()
