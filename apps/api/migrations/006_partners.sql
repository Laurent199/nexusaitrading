-- Broker/partner referral program: partners get commission on referred payments

CREATE TABLE IF NOT EXISTS partners (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name            VARCHAR(120) NOT NULL,
    code            VARCHAR(40) NOT NULL UNIQUE,        -- used as ?ref=CODE on /pricing
    contact_email   VARCHAR(255),
    commission_pct  NUMERIC(5, 2) NOT NULL DEFAULT 25.00,
    status          VARCHAR(20) NOT NULL DEFAULT 'active',  -- active | paused | disabled
    notes           TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_partners_code ON partners(code);
CREATE INDEX IF NOT EXISTS idx_partners_status ON partners(status);

-- Attribute each payment to the partner whose code was used at checkout
ALTER TABLE payments ADD COLUMN IF NOT EXISTS partner_id UUID REFERENCES partners(id) ON DELETE SET NULL;
CREATE INDEX IF NOT EXISTS idx_payments_partner ON payments(partner_id);
