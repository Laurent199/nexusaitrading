export interface Instrument {
  id: string;
  symbol: string;
  base_currency: string | null;
  quote_currency: string | null;
  category: string;
  enabled: boolean;
}

export interface Candle {
  instrument_id: string;
  timeframe: string;
  open_time: string;
  open: number;
  high: number;
  low: number;
  close: number;
  tick_volume: number | null;
}

export interface Quote {
  symbol: string;
  bid: number | null;
  ask: number | null;
  source: string;
  timestamp: string | null;
}

export interface Signal {
  id: string;
  instrument_id: string;
  symbol: string | null;
  timeframe: string;
  direction: "BUY" | "SELL" | "WAIT" | string;
  probability_up: number | null;
  probability_down: number | null;
  entry_reference: number | null;
  target_price: number | null;
  stop_loss: number | null;
  take_profit: number | null;
  generated_at: string;
  target_time: string;
  status: string;
}

export interface TradingAccount {
  id: string;
  platform: string;
  broker_name: string | null;
  account_reference: string | null;
  environment: string;
  connection_status: string;
  created_at: string;
}
