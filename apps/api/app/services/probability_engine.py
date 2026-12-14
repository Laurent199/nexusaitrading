"""Probability engine for automated trading.

Calculates real-time win probability scores for Forex pairs using:
- Trend detection (EMA alignment)
- Indicator confluence (RSI, Bollinger Bands, MACD)
- Historical pattern matching (stored predictions)
- Volatility analysis (ATR)

Returns ranked pairs with probability scores (0-100%).
"""

import asyncio
import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Instrument
from app.models.ai import Prediction
from app.services import market_service, ta

logger = logging.getLogger(__name__)


@dataclass
class PairProbability:
    """Represents a trading pair with its win probability score."""
    instrument_id: str
    symbol: str
    direction: str  # BUY | SELL | WAIT
    probability_score: float  # 0-100
    probability_up: Optional[float]
    probability_down: Optional[float]
    entry_price: Optional[float]
    stop_loss: Optional[float]
    take_profit: Optional[float]
    timeframe: str
    generated_at: datetime
    indicators: dict
    reasoning: str


class ProbabilityEngine:
    """Calculates win probability scores for trading pairs."""

    # Configuration thresholds
    DEFAULT_PROBABILITY_THRESHOLD = 75.0  # Minimum score to trigger execution
    DEFAULT_TIMEFRAME = "M5"
    FOREX_CATEGORY = "forex"

    # Indicator weights for probability calculation
    WEIGHTS = {
        "trend_alignment": 0.30,  # EMA alignment
        "rsi_signal": 0.20,  # RSI overbought/oversold
        "bollinger_position": 0.15,  # Bollinger band position
        "macd_signal": 0.15,  # MACD histogram
        "ai_prediction": 0.20,  # Stored AI model prediction
    }

    def __init__(self, threshold: float = DEFAULT_PROBABILITY_THRESHOLD):
        self.threshold = threshold

    async def scan_all_pairs(
        self,
        db: AsyncSession,
        timeframe: str = DEFAULT_TIMEFRAME,
        category: str = FOREX_CATEGORY,
    ) -> list[PairProbability]:
        """Scan all available pairs and calculate probability scores.

        Returns:
            List of PairProbability objects ranked by score (descending).
        """
        start_time = datetime.now(timezone.utc)

        # Get all enabled instruments for the category
        instruments = await db.scalars(
            select(Instrument).where(
                Instrument.enabled.is_(True),
                Instrument.category == category,
            )
        )
        instruments_list = list(instruments)

        if not instruments_list:
            logger.warning(f"No enabled instruments found for category: {category}")
            return []

        logger.info(f"Scanning {len(instruments_list)} {category} pairs...")

        # Calculate probability for each pair in parallel
        tasks = [
            self._calculate_pair_probability(db, inst, timeframe)
            for inst in instruments_list
        ]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        # Filter out exceptions and None results
        valid_results = [
            r for r in results
            if not isinstance(r, Exception) and r is not None
        ]

        # Sort by probability score (descending)
        valid_results.sort(key=lambda x: x.probability_score, reverse=True)

        elapsed = (datetime.now(timezone.utc) - start_time).total_seconds()
        logger.info(
            f"Scanned {len(instruments_list)} pairs in {elapsed:.2f}s, "
            f"{len(valid_results)} valid results"
        )

        return valid_results

    async def get_top_pair(
        self,
        db: AsyncSession,
        timeframe: str = DEFAULT_TIMEFRAME,
        category: str = FOREX_CATEGORY,
    ) -> Optional[PairProbability]:
        """Get the top-ranked pair that exceeds the probability threshold.

        Returns:
            PairProbability if top pair exceeds threshold, None otherwise.
        """
        ranked_pairs = await self.scan_all_pairs(db, timeframe, category)

        if not ranked_pairs:
            return None

        top_pair = ranked_pairs[0]

        if top_pair.probability_score >= self.threshold:
            logger.info(
                f"Top pair: {top_pair.symbol} "
                f"(score: {top_pair.probability_score:.1f}%, "
                f"direction: {top_pair.direction})"
            )
            return top_pair

        logger.info(
            f"Top pair {top_pair.symbol} score {top_pair.probability_score:.1f}% "
            f"below threshold {self.threshold}%"
        )
        return None

    async def _calculate_pair_probability(
        self,
        db: AsyncSession,
        instrument: Instrument,
        timeframe: str,
    ) -> Optional[PairProbability]:
        """Calculate probability score for a single pair."""
        try:
            # Get candles for indicator calculation
            candles = await market_service.get_candles(
                db, instrument.id, timeframe, limit=300, symbol=instrument.symbol
            )

            if len(candles) < 50:
                logger.debug(
                    f"Skipping {instrument.symbol}: insufficient candles ({len(candles)})"
                )
                return None

            # Compute technical indicators
            indicators = ta.compute_indicators(candles)
            if not indicators:
                logger.debug(f"Skipping {instrument.symbol}: no indicators computed")
                return None

            # Get latest AI prediction for this pair/timeframe
            prediction = await self._get_latest_prediction(db, instrument.id, timeframe)

            # Calculate component scores
            trend_score = self._calculate_trend_score(indicators)
            rsi_score = self._calculate_rsi_score(indicators)
            bollinger_score = self._calculate_bollinger_score(indicators)
            macd_score = self._calculate_macd_score(indicators)
            ai_score = self._calculate_ai_score(prediction)

            # Determine direction and overall probability
            direction, probability_score = self._determine_direction_and_score(
                trend_score, rsi_score, bollinger_score, macd_score, ai_score
            )

            # Extract prediction values if available
            prob_up = float(prediction.probability_up) if prediction and prediction.probability_up else None
            prob_down = float(prediction.probability_down) if prediction and prediction.probability_down else None
            entry_price = float(prediction.entry_reference) if prediction and prediction.entry_reference else indicators.get("close")
            stop_loss = float(prediction.stop_loss) if prediction and prediction.stop_loss else None
            take_profit = float(prediction.take_profit) if prediction and prediction.take_profit else None
            generated_at = prediction.generated_at if prediction else datetime.now(timezone.utc)

            # Build reasoning string
            reasoning = self._build_reasoning(
                indicators, direction, probability_score, trend_score,
                rsi_score, bollinger_score, macd_score, ai_score
            )

            return PairProbability(
                instrument_id=str(instrument.id),
                symbol=instrument.symbol,
                direction=direction,
                probability_score=probability_score,
                probability_up=prob_up,
                probability_down=prob_down,
                entry_price=entry_price,
                stop_loss=stop_loss,
                take_profit=take_profit,
                timeframe=timeframe,
                generated_at=generated_at,
                indicators=indicators,
                reasoning=reasoning,
            )

        except Exception as e:
            logger.error(f"Error calculating probability for {instrument.symbol}: {e}")
            return None

    async def _get_latest_prediction(
        self,
        db: AsyncSession,
        instrument_id: str,
        timeframe: str,
    ) -> Optional[Prediction]:
        """Get the latest active prediction for an instrument."""
        try:
            result = await db.scalars(
                select(Prediction)
                .where(
                    Prediction.instrument_id == instrument_id,
                    Prediction.timeframe == timeframe,
                    Prediction.status == "active",
                )
                .order_by(Prediction.generated_at.desc())
                .limit(1)
            )
            return result.first()
        except Exception:
            return None

    def _calculate_trend_score(self, indicators: dict) -> tuple[float, float]:
        """Calculate trend alignment score (buy_score, sell_score)."""
        above_ema20 = indicators.get("above_ema20", False)
        above_ema50 = indicators.get("above_ema50", False)

        # Strong uptrend: price above both EMAs
        if above_ema20 and above_ema50:
            return 0.9, 0.1
        # Strong downtrend: price below both EMAs
        elif not above_ema20 and not above_ema50:
            return 0.1, 0.9
        # Mixed trend
        else:
            return 0.5, 0.5

    def _calculate_rsi_score(self, indicators: dict) -> tuple[float, float]:
        """Calculate RSI-based score (buy_score, sell_score)."""
        rsi = indicators.get("rsi_14")
        if rsi is None:
            return 0.5, 0.5

        # RSI < 30: oversold (buy signal)
        if rsi < 30:
            # The lower the RSI, the stronger the buy signal
            buy_score = 0.9 - (rsi / 30) * 0.2  # 0.7-0.9
            return buy_score, 1.0 - buy_score
        # RSI > 70: overbought (sell signal)
        elif rsi > 70:
            # The higher the RSI, the stronger the sell signal
            sell_score = 0.9 - ((100 - rsi) / 30) * 0.2  # 0.7-0.9
            return 1.0 - sell_score, sell_score
        # Neutral zone
        else:
            return 0.5, 0.5

    def _calculate_bollinger_score(self, indicators: dict) -> tuple[float, float]:
        """Calculate Bollinger Band position score (buy_score, sell_score)."""
        bb_position = indicators.get("bb_position")
        if bb_position is None:
            return 0.5, 0.5

        # bb_position: 0 = lower band, 1 = upper band
        # Near lower band: buy signal
        if bb_position < 0.2:
            buy_score = 0.8
            return buy_score, 1.0 - buy_score
        # Near upper band: sell signal
        elif bb_position > 0.8:
            sell_score = 0.8
            return 1.0 - sell_score, sell_score
        # Neutral
        else:
            return 0.5, 0.5

    def _calculate_macd_score(self, indicators: dict) -> tuple[float, float]:
        """Calculate MACD histogram score (buy_score, sell_score)."""
        macd_hist = indicators.get("macd_hist")
        if macd_hist is None:
            return 0.5, 0.5

        # Positive histogram: bullish
        if macd_hist > 0:
            # Cap at 0.8 for strong signals
            buy_score = min(0.5 + abs(macd_hist) * 10, 0.8)
            return buy_score, 1.0 - buy_score
        # Negative histogram: bearish
        else:
            sell_score = min(0.5 + abs(macd_hist) * 10, 0.8)
            return 1.0 - sell_score, sell_score

    def _calculate_ai_score(self, prediction: Optional[Prediction]) -> tuple[float, float]:
        """Calculate AI model prediction score (buy_score, sell_score)."""
        if prediction is None:
            return 0.5, 0.5

        prob_up = float(prediction.probability_up) if prediction.probability_up else 0.5
        prob_down = float(prediction.probability_down) if prediction.probability_down else 0.5

        return prob_up, prob_down

    def _determine_direction_and_score(
        self,
        trend_score: tuple[float, float],
        rsi_score: tuple[float, float],
        bollinger_score: tuple[float, float],
        macd_score: tuple[float, float],
        ai_score: tuple[float, float],
    ) -> tuple[str, float]:
        """Determine overall direction and probability score."""
        # Calculate weighted buy and sell scores
        buy_score = (
            trend_score[0] * self.WEIGHTS["trend_alignment"] +
            rsi_score[0] * self.WEIGHTS["rsi_signal"] +
            bollinger_score[0] * self.WEIGHTS["bollinger_position"] +
            macd_score[0] * self.WEIGHTS["macd_signal"] +
            ai_score[0] * self.WEIGHTS["ai_prediction"]
        )

        sell_score = (
            trend_score[1] * self.WEIGHTS["trend_alignment"] +
            rsi_score[1] * self.WEIGHTS["rsi_signal"] +
            bollinger_score[1] * self.WEIGHTS["bollinger_position"] +
            macd_score[1] * self.WEIGHTS["macd_signal"] +
            ai_score[1] * self.WEIGHTS["ai_prediction"]
        )

        # Normalize to ensure they sum to 1
        total = buy_score + sell_score
        if total > 0:
            buy_score /= total
            sell_score /= total

        # Determine direction based on higher score
        if buy_score > sell_score + 0.1:  # 10% margin required
            direction = "BUY"
            probability_score = buy_score * 100
        elif sell_score > buy_score + 0.1:
            direction = "SELL"
            probability_score = sell_score * 100
        else:
            direction = "WAIT"
            probability_score = max(buy_score, sell_score) * 50  # Reduce score for WAIT

        return direction, probability_score

    def _build_reasoning(
        self,
        indicators: dict,
        direction: str,
        probability_score: float,
        trend_score: tuple[float, float],
        rsi_score: tuple[float, float],
        bollinger_score: tuple[float, float],
        macd_score: tuple[float, float],
        ai_score: tuple[float, float],
    ) -> str:
        """Build a human-readable reasoning string."""
        parts = []

        # Trend
        if indicators.get("above_ema20") and indicators.get("above_ema50"):
            parts.append("Strong uptrend (above EMAs)")
        elif not indicators.get("above_ema20") and not indicators.get("above_ema50"):
            parts.append("Strong downtrend (below EMAs)")
        else:
            parts.append("Mixed trend signals")

        # RSI
        rsi = indicators.get("rsi_14")
        if rsi:
            if rsi < 30:
                parts.append(f"RSI oversold ({rsi:.1f})")
            elif rsi > 70:
                parts.append(f"RSI overbought ({rsi:.1f})")
            else:
                parts.append(f"RSI neutral ({rsi:.1f})")

        # Bollinger
        bb_pos = indicators.get("bb_position")
        if bb_pos is not None:
            if bb_pos < 0.2:
                parts.append("Near lower Bollinger band")
            elif bb_pos > 0.8:
                parts.append("Near upper Bollinger band")

        # MACD
        macd_hist = indicators.get("macd_hist")
        if macd_hist is not None:
            if macd_hist > 0:
                parts.append("MACD bullish")
            else:
                parts.append("MACD bearish")

        # AI prediction
        if ai_score[0] > 0.6 or ai_score[1] > 0.6:
            parts.append("AI model confirms signal")

        return f"{direction} ({probability_score:.1f}%): " + "; ".join(parts)
