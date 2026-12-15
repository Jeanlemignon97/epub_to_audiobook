-- Private receipts for retries across API replicas. No EPUB, text or audio here.
CREATE TABLE public.request_receipts (
    user_id VARCHAR(36) NOT NULL REFERENCES public.accounts(id),
    request_id VARCHAR(36) NOT NULL,
    fingerprint VARCHAR(64) NOT NULL,
    result VARCHAR,
    expires BIGINT NOT NULL,
    PRIMARY KEY (user_id, request_id)
);
CREATE INDEX ix_request_receipts_expires ON public.request_receipts (expires);
ALTER TABLE public.request_receipts ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON TABLE public.request_receipts FROM PUBLIC, anon, authenticated, service_role;
ALTER TABLE public.generations ADD COLUMN azure BOOLEAN NOT NULL DEFAULT false;
