CREATE TABLE IF NOT EXISTS news_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    currency TEXT NOT NULL,
    title TEXT NOT NULL,
    impact TEXT NOT NULL,
    event_time TIMESTAMPTZ NOT NULL,
    fetched_at TIMESTAMPTZ DEFAULT now(),
    UNIQUE (currency, title, event_time)
);
