-- Blind, stratified audit of the missed-abnormal-frame rate.
ALTER TABLE users DROP CONSTRAINT IF EXISTS users_role_check;
ALTER TABLE users ADD CONSTRAINT users_role_check
    CHECK (role IN ('analyst','reviewer','reader','auditor'));

CREATE TABLE blind_rounds (
    id uuid PRIMARY KEY,
    run_id uuid NOT NULL UNIQUE REFERENCES runs(id),
    dataset_id uuid NOT NULL REFERENCES datasets(id),
    parameters jsonb NOT NULL,
    parameter_key char(64) NOT NULL,
    seed bigint NOT NULL,
    sample_size integer NOT NULL CHECK (sample_size BETWEEN 1 AND 5000),
    miss_rate_limit double precision NOT NULL CHECK (miss_rate_limit >= 0 AND miss_rate_limit <= 1),
    next_seq bigint NOT NULL DEFAULT 1 CHECK (next_seq >= 1),
    state text NOT NULL DEFAULT 'open' CHECK (state IN ('open','closed')),
    result jsonb,
    created_by uuid NOT NULL REFERENCES users(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    closed_at timestamptz,
    CHECK ((state = 'closed') = (result IS NOT NULL)),
    CHECK ((state = 'closed') = (closed_at IS NOT NULL))
);

CREATE TABLE blind_items (
    id uuid PRIMARY KEY,
    round_id uuid NOT NULL REFERENCES blind_rounds(id) ON DELETE CASCADE,
    frame_id text NOT NULL,
    stratum text NOT NULL CHECK (stratum IN ('flagged','normal')),
    weight double precision NOT NULL CHECK (weight > 0),
    payload jsonb NOT NULL,
    dispatched_at timestamptz,
    dispatch_seq bigint,
    submitted_at timestamptz,
    submit_seq bigint,
    answer text CHECK (answer IN ('abnormal','normal')),
    unknown_reason text,
    UNIQUE (round_id, frame_id),
    CHECK ((dispatched_at IS NULL) = (dispatch_seq IS NULL)),
    CHECK ((submitted_at IS NULL) = (submit_seq IS NULL)),
    CHECK ((submitted_at IS NULL) = (answer IS NULL)),
    CHECK (unknown_reason IN ('dispatched_first','voided','not_returned')),
    CHECK (unknown_reason IS DISTINCT FROM 'voided' OR submitted_at IS NULL)
);

CREATE TABLE parameter_decisions (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    parameter_key char(64) NOT NULL,
    parameters jsonb NOT NULL,
    state text NOT NULL CHECK (state IN ('suspended','cleared')),
    round_id uuid REFERENCES blind_rounds(id),
    upper_bound double precision,
    miss_rate_limit double precision,
    reason text NOT NULL,
    decided_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX blind_items_round ON blind_items (round_id, id);
CREATE INDEX blind_rounds_recent ON blind_rounds (created_at DESC, id DESC);
CREATE INDEX parameter_decisions_key ON parameter_decisions (parameter_key, id DESC);
