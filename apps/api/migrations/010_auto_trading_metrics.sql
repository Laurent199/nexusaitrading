-- Add columns for monetary-based P/L tracking and auto-trading probability threshold

-- Add profit_amount and loss_amount to trades table for monetary-based P/L percentages
ALTER TABLE trades
ADD COLUMN IF NOT EXISTS profit_amount NUMERIC(18, 4),
ADD COLUMN IF NOT EXISTS loss_amount NUMERIC(18, 4);

-- Add probability_threshold to execution_settings for auto-trading configuration
ALTER TABLE execution_settings
ADD COLUMN IF NOT EXISTS probability_threshold NUMERIC(5, 2) DEFAULT 75.0;

-- Add comments for documentation
COMMENT ON COLUMN trades.profit_amount IS 'Absolute profit amount for winning trades (positive values only)';
COMMENT ON COLUMN trades.loss_amount IS 'Absolute loss amount for losing trades (positive values only)';
COMMENT ON COLUMN execution_settings.probability_threshold IS 'Minimum win probability score (0-100) required for auto-execution';
