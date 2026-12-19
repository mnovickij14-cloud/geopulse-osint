from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool

EventType = Literal["air_alert", "movement", "explosion", "infrastructure", "info"]
Severity = Literal["high", "medium", "low"]
Mode = Literal["live", "demo"]


class Analysis(BaseModel):
    model_config = ConfigDict(extra="forbid")
    is_relevant: StrictBool
    summary: str = Field(max_length=600)
    event_type: EventType
    severity: Severity
    location_name: str | None = Field(max_length=180)
    region_name: str | None = Field(max_length=100)


class ScanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Mode = "demo"


class BriefRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Mode = "demo"
    hours: Literal[1, 6, 24] = 6
