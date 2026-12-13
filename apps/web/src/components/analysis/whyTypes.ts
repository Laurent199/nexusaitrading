export interface HistoryRow {
  signal: {
    id: string;
    symbol?: string | null;
    timeframe: string;
    direction: string;
    probability_up: number | null;
    probability_down: number | null;
    entry_reference: number | null;
    target_price: number | null;
    stop_loss: number | null;
    take_profit: number | null;
    generated_at: string;
    target_time: string;
    status: string;
  };
  result: {
    actual_close: number | null;
    actual_direction: string | null;
    directional_correct: boolean | null;
    evaluated_at: string | null;
  } | null;
}
