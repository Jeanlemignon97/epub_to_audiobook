CREATE TABLE public.voice_costs (
    user_id VARCHAR(36) NOT NULL REFERENCES public.accounts (id),
    month VARCHAR(7) NOT NULL,
    micros BIGINT NOT NULL CHECK (micros >= 0),
    PRIMARY KEY (user_id, month)
);
CREATE INDEX ix_voice_costs_month ON public.voice_costs (month);
ALTER TABLE public.voice_costs ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON TABLE public.voice_costs FROM PUBLIC, anon, authenticated, service_role;
