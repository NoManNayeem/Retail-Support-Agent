from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field

# Claude's structured output can change the capitalisation of enum values, so compare in lower case.
lower = BeforeValidator(lambda v: v.lower() if isinstance(v, str) else v)
Language = Annotated[Literal["bn", "en", "banglish"], lower]
IntentType = Annotated[Literal["order_status", "cancel", "do_not_cancel", "address_change", "refund_request", "policy_question",
                     "human_handover", "other_persons_data", "greeting", "out_of_scope"], lower]
Reason = Annotated[Literal["damaged", "expired", "dead_on_arrival", "changed_mind", "not_received", "unspecified"], lower]


class Attachment(BaseModel):
    type: Literal["image", "audio"]
    mime: str = Field(max_length=60)
    data_b64: str = Field(max_length=6_000_000)  # sent inline: we never fetch a customer-supplied URL


class EventIn(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    event_id: str = Field(min_length=1, max_length=120)
    tenant: Literal["aurora", "bytekart", "greenleaf"]
    from_: str = Field(alias="from", max_length=30)
    seq: int = Field(ge=0, le=2**53)
    sent_at: datetime
    text: str = Field(default="", max_length=20_000)
    attachments: list[Attachment] = Field(default_factory=list, max_length=2)


class Intent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: IntentType
    order_id: str | None = None
    item: str | None = None
    new_address: str | None = None
    reason: Reason | None = None


class Understanding(BaseModel):
    """All the model may tell us. It has no field for a customer, a brand, an amount or an approval."""
    model_config = ConfigDict(extra="forbid")
    language: Language
    intents: list[Intent]


class PhotoCheck(BaseModel):
    model_config = ConfigDict(extra="forbid")
    damage_visible: bool
    item_matches: bool
    looks_edited_or_not_a_photo: bool
    confidence: Annotated[Literal["low", "medium", "high"], lower]
    damage_kind: Annotated[Literal["tear", "stain", "crack", "broken_part", "spoiled", "wrong_item", "other", "none"], lower]
