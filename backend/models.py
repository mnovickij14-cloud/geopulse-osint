from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool

EventType = Literal["air_alert", "movement", "explosion", "infrastructure", "info"]
Severity = Literal["high", "medium", "low"]
Mode = Literal["live", "demo"]
Category = Literal['transport', 'infrastructure', 'emergency', 'environment', 'monitoring']



class Analysis(BaseModel):
    model_config = ConfigDict(extra="forbid")
    is_relevant: StrictBool
    summary: str = Field(max_length=600)
    event_type: EventType
    severity: Severity
    location_name: str | None = Field(max_length=180)
    region_name: str | None = Field(max_length=100)
    category: Category | None = None


class ScanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Mode = "demo"


class BriefRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Mode = "demo"
    hours: Literal[1, 6, 24] = 6

Quality = Literal['high', 'medium', 'approximate']


class DocumentAnalysis(BaseModel):
    model_config = ConfigDict(extra='forbid')
    summary: str = Field(min_length=1, max_length=600)
    category: Category
    severity: Severity
    location_name: str | None = Field(max_length=180)
    region_name: str | None = Field(max_length=100)
    coordinate_text: str | None = Field(max_length=250)
    uncertainty: str = Field(min_length=1, max_length=600)


class IngestRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    action: Literal['preview', 'confirm'] = 'preview'
    mode: Mode = 'demo'
    text: str = Field(default='', max_length=12000)
    image_base64: str | None = Field(default=None, max_length=5592408, repr=False)
    media_type: Literal['image/png', 'image/jpeg', 'image/webp'] | None = None
    source_name: str = Field(default='Ручний звіт', min_length=1, max_length=120)
    preview_token: str | None = Field(default=None, min_length=32, max_length=128)
    source_confidence: Quality = 'approximate'
    source_note: str = Field(default='', max_length=300)


class AskRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    mode: Mode = 'demo'
    question: str = Field(min_length=3, max_length=1000)
    hours: Literal[1, 6, 24] = 24


class AnswerFinding(BaseModel):
    model_config = ConfigDict(extra='forbid')
    text: str = Field(min_length=1, max_length=600)
    event_ids: list[int] = Field(min_length=1, max_length=15)


class MapAnswer(BaseModel):
    model_config = ConfigDict(extra='forbid')
    answer: str = Field(min_length=1, max_length=1800)
    findings: list[AnswerFinding] = Field(max_length=8)
    uncertainty: str = Field(min_length=1, max_length=700)


class GeoPoint(BaseModel):
    model_config = ConfigDict(extra='forbid')
    lat: float = Field(ge=-80, le=84, allow_inf_nan=False)
    lon: float = Field(ge=-180, le=180, allow_inf_nan=False)


class MeasureRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    points: list[GeoPoint] = Field(min_length=2, max_length=100)


class BufferRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    center: GeoPoint
    radii_km: list[float] = Field(min_length=1, max_length=6)


class ElevationRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    mode: Mode = 'demo'
    start: GeoPoint
    end: GeoPoint
    samples: int = Field(default=28, ge=22, le=32)
    height_a_m: float = Field(default=10, ge=0, le=500, allow_inf_nan=False)
    height_b_m: float = Field(default=10, ge=0, le=500, allow_inf_nan=False)


class PolygonRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    mode: Mode = 'demo'
    coordinates: list = Field(min_length=1, max_length=8)
    hours: int = Field(default=24, ge=1, le=168)


class GISImportRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    format: Literal['geojson', 'kml']
    content: str = Field(min_length=1, max_length=1_000_000)


class GISExportRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    format: Literal['geojson', 'kml'] = 'geojson'
    feature_collection: dict
