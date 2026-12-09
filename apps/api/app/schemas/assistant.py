from pydantic import BaseModel, Field


class AssistantChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    symbol: str | None = None
    timeframe: str = "M5"


class AssistantContextOut(BaseModel):
    symbol: str | None = None
    timeframe: str | None = None
    candle_count: int = 0
    has_stored_signal: bool = False


class AssistantChatOut(BaseModel):
    reply: str
    provider: str | None = None
    model: str | None = None
    context: AssistantContextOut | None = None
