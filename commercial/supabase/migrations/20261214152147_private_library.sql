-- The API connects as table owner. No client accesses these tables directly.

SET LOCAL search_path TO public;

CREATE TABLE accounts (
    id VARCHAR(36) NOT NULL,
    email VARCHAR NOT NULL,
    expires_at BIGINT NOT NULL,
    cancel_pending BOOLEAN NOT NULL,
    customer_id VARCHAR,
    subscription_id VARCHAR,
    prefs JSON NOT NULL,
    previews JSON NOT NULL,
    PRIMARY KEY (id),
    UNIQUE (customer_id),
    UNIQUE (subscription_id)
);

CREATE TABLE cleanup (
    key VARCHAR NOT NULL,
    due BIGINT NOT NULL,
    PRIMARY KEY (key)
);

CREATE INDEX ix_cleanup_due ON cleanup (due);

CREATE TABLE books (
    id VARCHAR(36) NOT NULL,
    user_id VARCHAR(36) NOT NULL,
    created BIGINT NOT NULL,
    title VARCHAR NOT NULL,
    author VARCHAR NOT NULL,
    cover BOOLEAN NOT NULL,
    chapters JSON NOT NULL,
    state JSON NOT NULL,
    status VARCHAR NOT NULL,
    progress INTEGER NOT NULL,
    eta INTEGER,
    voice VARCHAR,
    error VARCHAR,
    size BIGINT NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(user_id) REFERENCES accounts (id)
);

CREATE INDEX ix_books_user_id ON books (user_id);

CREATE TABLE generations (
    id VARCHAR(36) NOT NULL,
    user_id VARCHAR(36) NOT NULL,
    created BIGINT NOT NULL,
    characters INTEGER NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(user_id) REFERENCES accounts (id)
);

CREATE INDEX ix_generations_user_id ON generations (user_id);

CREATE INDEX ix_generations_created ON generations (created);

CREATE TABLE billing_credits (
    id SERIAL NOT NULL,
    receipt VARCHAR NOT NULL,
    user_id VARCHAR(36) NOT NULL,
    product VARCHAR NOT NULL,
    cents INTEGER NOT NULL,
    purchased BIGINT NOT NULL,
    expires BIGINT NOT NULL,
    remaining INTEGER NOT NULL,
    purged BOOLEAN NOT NULL,
    PRIMARY KEY (id),
    UNIQUE (receipt),
    FOREIGN KEY(user_id) REFERENCES accounts (id)
);

CREATE INDEX ix_billing_credits_purchased ON billing_credits (purchased);

CREATE INDEX ix_billing_credits_expires ON billing_credits (expires);

CREATE INDEX ix_billing_credits_user_id ON billing_credits (user_id);

CREATE TABLE billing_reservations (
    user_id VARCHAR(36) NOT NULL,
    job_id VARCHAR NOT NULL,
    parts JSON NOT NULL,
    used INTEGER,
    PRIMARY KEY (user_id, job_id),
    FOREIGN KEY(user_id) REFERENCES accounts (id)
);

CREATE TABLE billing_orders (
    user_id VARCHAR(36) NOT NULL,
    request_id VARCHAR NOT NULL,
    product VARCHAR NOT NULL,
    session_id VARCHAR,
    url VARCHAR NOT NULL,
    expires BIGINT NOT NULL,
    PRIMARY KEY (user_id, request_id),
    FOREIGN KEY(user_id) REFERENCES accounts (id),
    UNIQUE (session_id)
);

CREATE TABLE billing_outbox (
    id VARCHAR NOT NULL,
    user_id VARCHAR(36) NOT NULL,
    kind VARCHAR NOT NULL,
    key VARCHAR NOT NULL,
    attempts INTEGER NOT NULL,
    due BIGINT,
    PRIMARY KEY (id),
    FOREIGN KEY(user_id) REFERENCES accounts (id)
);

CREATE INDEX ix_billing_outbox_user_id ON billing_outbox (user_id);

CREATE INDEX ix_billing_outbox_due ON billing_outbox (due);

CREATE TABLE jobs (
    id VARCHAR(36) NOT NULL,
    user_id VARCHAR(36) NOT NULL,
    book_id VARCHAR(36) NOT NULL,
    created BIGINT NOT NULL,
    pending JSON NOT NULL,
    total INTEGER NOT NULL,
    used INTEGER NOT NULL,
    lease VARCHAR,
    expires BIGINT NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(user_id) REFERENCES accounts (id),
    UNIQUE (book_id),
    FOREIGN KEY(book_id) REFERENCES books (id)
);

CREATE INDEX ix_jobs_expires ON jobs (expires);

CREATE INDEX ix_jobs_user_id ON jobs (user_id);

ALTER TABLE public.accounts ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON TABLE public.accounts FROM PUBLIC, anon, authenticated, service_role;

ALTER TABLE public.cleanup ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON TABLE public.cleanup FROM PUBLIC, anon, authenticated, service_role;

ALTER TABLE public.billing_credits ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON TABLE public.billing_credits FROM PUBLIC, anon, authenticated, service_role;

ALTER TABLE public.billing_orders ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON TABLE public.billing_orders FROM PUBLIC, anon, authenticated, service_role;

ALTER TABLE public.billing_outbox ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON TABLE public.billing_outbox FROM PUBLIC, anon, authenticated, service_role;

ALTER TABLE public.billing_reservations ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON TABLE public.billing_reservations FROM PUBLIC, anon, authenticated, service_role;

ALTER TABLE public.books ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON TABLE public.books FROM PUBLIC, anon, authenticated, service_role;

ALTER TABLE public.generations ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON TABLE public.generations FROM PUBLIC, anon, authenticated, service_role;

ALTER TABLE public.jobs ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON TABLE public.jobs FROM PUBLIC, anon, authenticated, service_role;

REVOKE ALL ON SEQUENCE public.billing_credits_id_seq FROM PUBLIC, anon, authenticated, service_role;
