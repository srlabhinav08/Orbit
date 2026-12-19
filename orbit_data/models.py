"""Canonical, source-aware data classes shared by acquisition and display layers."""
from datetime import date, datetime
from enum import StrEnum
from typing import Any
from pydantic import BaseModel, ConfigDict, Field


class Dataset(StrEnum):
    INSTRUMENTS = "instruments"
    MARKET_DAILY = "market_daily"
    FINANCIALS = "financials"
    OWNERSHIP = "ownership"
    EVENTS = "events"
    DERIVED = "derived"
    MACRO_CONTEXT = "macro_context"


class DataStatus(StrEnum):
    AVAILABLE = "available"
    PARTIAL = "partial"
    UNAVAILABLE = "unavailable"
    NOT_AUTHORISED = "not_authorised"
    NOT_CONFIGURED = "not_configured"


class Provenance(BaseModel):
    source: str
    source_url: str | None = None
    retrieved_at: datetime
    published_at: datetime | None = None
    licence_reference: str | None = None
    permitted_use: str = "internal_research_only"
    checksum: str | None = None


class DataEnvelope(BaseModel):
    model_config = ConfigDict(extra="allow")
    dataset: Dataset
    status: DataStatus
    symbol: str | None = None
    as_of: date | None = None
    provenance: list[Provenance] = Field(default_factory=list)
    records: list[dict[str, Any]] = Field(default_factory=list)
    missing_fields: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class Instrument(BaseModel):
    symbol: str
    exchange: str = "NSE"
    company_name: str | None = None
    isin: str | None = None
    sector: str | None = None
    industry: str | None = None


class DailyBar(BaseModel):
    symbol: str
    session_date: date
    open: float | None = None
    high: float | None = None
    low: float | None = None
    close: float | None = None
    volume: int | None = None
    traded_value: float | None = None
    delivery_quantity: int | None = None
    delivery_pct: float | None = None


class FinancialPeriod(BaseModel):
    symbol: str
    period_end: date
    period_type: str
    consolidated: bool | None = None
    revenue: float | None = None
    operating_profit: float | None = None
    net_profit: float | None = None
    total_debt: float | None = None
    operating_cash_flow: float | None = None
    source_filing_id: str | None = None


class OwnershipSnapshot(BaseModel):
    symbol: str
    quarter_end: date
    promoter_pct: float | None = None
    fpi_pct: float | None = None
    dii_pct: float | None = None
    public_pct: float | None = None
    pledged_promoter_pct: float | None = None


class CorporateEvent(BaseModel):
    symbol: str
    event_date: date | None = None
    event_type: str
    title: str
    filing_url: str | None = None
    published_at: datetime | None = None


class DerivedMetric(BaseModel):
    symbol: str
    metric: str
    value: float | None
    window: str
    as_of: date
    formula_version: str
    inputs: list[str]
    interpretation: str | None = None
    quality_flags: list[str] = Field(default_factory=list)


class MacroObservation(BaseModel):
    country_code: str
    country: str
    indicator_code: str
    indicator: str
    year: int
    value: float | None
    unit: str | None = None
    decimal_places: int | None = None


class AcquisitionRequest(BaseModel):
    tenant_id: str
    symbols: list[str] = Field(min_length=1)
    datasets: list[Dataset] = Field(default_factory=lambda: list(Dataset))
    lookback_days: int = Field(default=365, ge=1, le=3650)
    frequency: str = "1d"
