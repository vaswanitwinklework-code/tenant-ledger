CREATE TABLE IF NOT EXISTS firms (
    id   bigserial PRIMARY KEY,
    name text NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS api_keys (
    id       bigserial PRIMARY KEY,
    firm_id  bigint NOT NULL REFERENCES firms (id),
    key_hash text NOT NULL UNIQUE,          -- SHA-256; the key itself is never stored
    role     text NOT NULL CHECK (role IN ('writer', 'reader', 'support')),
    actor    text NOT NULL,                 -- who the audit log names
    UNIQUE (firm_id, id)
);

-- Append-only ledger. A balance is always SUM(amount_minor); it is never stored.
CREATE TABLE IF NOT EXISTS transactions (
    id             bigserial PRIMARY KEY,
    firm_id        bigint NOT NULL REFERENCES firms (id),
    client_ref     text NOT NULL,
    external_id    text,                    -- sender's id; NULL for reversals
    type           text NOT NULL CHECK (type IN
                     ('deposit', 'withdrawal', 'fee', 'transfer_in', 'transfer_out')),
    amount_minor   bigint NOT NULL CHECK (amount_minor <> 0),  -- signed effect on balance, in cents etc.
    currency       text NOT NULL,
    effective_date date NOT NULL,           -- when the money moved
    recorded_at    timestamptz NOT NULL DEFAULT now(),         -- when we learned of it
    reverses_id    bigint,
    created_by     bigint NOT NULL,
    UNIQUE (firm_id, external_id),          -- stops re-sent rows being counted twice
    UNIQUE (reverses_id),                   -- an entry can be reversed only once
    UNIQUE (firm_id, id),
    -- composite keys: the database itself refuses cross-firm links
    FOREIGN KEY (firm_id, reverses_id) REFERENCES transactions (firm_id, id),
    FOREIGN KEY (firm_id, created_by) REFERENCES api_keys (firm_id, id),
    CHECK ((reverses_id IS NULL) = (external_id IS NOT NULL)),
    -- normal entries: money in is positive, money out negative; reversals are the opposite
    CHECK ((amount_minor > 0) = ((type IN ('deposit', 'transfer_in')) = (reverses_id IS NULL)))
);

CREATE INDEX IF NOT EXISTS transactions_client_date
    ON transactions (firm_id, client_ref, effective_date);

CREATE TABLE IF NOT EXISTS audit_log (
    id             bigserial PRIMARY KEY,
    firm_id        bigint NOT NULL REFERENCES firms (id),
    api_key_id     bigint NOT NULL,
    actor          text NOT NULL,
    action         text NOT NULL,
    transaction_id bigint,
    details        jsonb NOT NULL DEFAULT '{}',
    at             timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (firm_id, api_key_id) REFERENCES api_keys (firm_id, id),
    FOREIGN KEY (firm_id, transaction_id) REFERENCES transactions (firm_id, id)
);

-- History cannot be rewritten, even by a bug in the application.
CREATE OR REPLACE FUNCTION forbid_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION '% is append-only', TG_TABLE_NAME;
END $$;

CREATE OR REPLACE TRIGGER transactions_append_only
    BEFORE UPDATE OR DELETE OR TRUNCATE ON transactions
    FOR EACH STATEMENT EXECUTE FUNCTION forbid_change();

CREATE OR REPLACE TRIGGER audit_log_append_only
    BEFORE UPDATE OR DELETE OR TRUNCATE ON audit_log
    FOR EACH STATEMENT EXECUTE FUNCTION forbid_change();
