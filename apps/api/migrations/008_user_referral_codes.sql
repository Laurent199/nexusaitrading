-- User-to-user referral program: every user gets a shareable code;
-- referred signups are attributed, and their payments carry referrer_user_id.

ALTER TABLE users ADD COLUMN IF NOT EXISTS referral_code VARCHAR(24);
ALTER TABLE users ADD COLUMN IF NOT EXISTS referred_by UUID REFERENCES users(id) ON DELETE SET NULL;

CREATE UNIQUE INDEX IF NOT EXISTS idx_users_referral_code
    ON users(referral_code) WHERE referral_code IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_users_referred_by ON users(referred_by);

-- Backfill codes for existing users
UPDATE users
SET referral_code = 'nxs-' || substr(replace(id::text, '-', ''), 1, 10)
WHERE referral_code IS NULL;

ALTER TABLE payments ADD COLUMN IF NOT EXISTS referrer_user_id UUID REFERENCES users(id) ON DELETE SET NULL;
CREATE INDEX IF NOT EXISTS idx_payments_referrer ON payments(referrer_user_id);
