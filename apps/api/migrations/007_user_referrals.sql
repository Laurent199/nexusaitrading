-- Attribute users to the partner whose referral code they registered with

ALTER TABLE users ADD COLUMN IF NOT EXISTS partner_id UUID REFERENCES partners(id) ON DELETE SET NULL;
CREATE INDEX IF NOT EXISTS idx_users_partner ON users(partner_id);
