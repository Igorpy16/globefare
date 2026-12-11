"""Schemas Pydantic (entrada/saída da API)."""
from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

Band = Literal["low", "mid", "high", "top"]


class AirportOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    iata: str
    name: str
    city: str
    country_code: str
    lat: float
    lon: float


class OriginCountryOut(BaseModel):
    code: str
    name: str
    currency: str
    airports: list[AirportOut]


class AirlineMini(BaseModel):
    iata: str
    name: str
    color: str


class CurrencyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    code: str
    name: str
    symbol: str
    rate_per_usd: float


class MetaOut(BaseModel):
    currencies: list[CurrencyOut]
    months: list[str]
    airlines: list[AirlineMini]


class DestinationOut(BaseModel):
    destination: AirportOut
    country_name: str
    origin_iata: str  # aeroporto de origem que oferece o menor preço
    min_price: float
    currency: str
    cheapest_airline: AirlineMini
    cheapest_duration_min: int
    cheapest_stops: int
    cheapest_month: str
    fastest_duration_min: int
    min_stops: int
    airlines: list[AirlineMini]
    distance_km: int
    band: Band
    intensity: float = Field(description="0..1, posição do preço na faixa (cor/espessura)")


class RouteStats(BaseModel):
    count: int
    min_price: float | None
    max_price: float | None
    price_ceiling: float | None  # maior preço sem o filtro de orçamento (escala do slider)
    band_limits: list[float]


class RoutesOut(BaseModel):
    origins: list[AirportOut]
    currency: str
    departure_month: str | None
    stats: RouteStats
    destinations: list[DestinationOut]


class AirlineOption(BaseModel):
    airline: AirlineMini
    origin_iata: str
    price: float
    currency: str
    stops: int
    via: list[AirportOut]
    duration_min: int
    cabin: str
    fare_family: str
    baggage: str
    departure_month: str
    is_cheapest: bool = False
    is_fastest: bool = False
    other_fares: int = 0


class MonthPrice(BaseModel):
    month: str
    price: float
    airline_iata: str


class AirlineOptionsOut(BaseModel):
    origin: AirportOut
    destination: AirportOut
    country_name: str
    currency: str
    departure_month: str | None
    distance_km: int
    options: list[AirlineOption]
    month_prices: list[MonthPrice] = []  # menor tarifa por mês (ignora o filtro de mês)


class OfferIn(BaseModel):
    origin_iata: str = Field(min_length=3, max_length=3)
    destination_iata: str = Field(min_length=3, max_length=3)
    airline_iata: str = Field(min_length=2, max_length=2)
    price: float = Field(gt=0)
    currency: str = Field(default="USD", min_length=3, max_length=3)
    stops: int | None = Field(default=None, ge=0, le=3)
    via: list[str] = Field(default_factory=list, max_length=3)
    duration_min: int = Field(gt=0, le=4000)
    cabin: Literal["economy", "premium_economy", "business", "first"] = "economy"
    fare_family: str = Field(default="standard", max_length=20)
    baggage: str = Field(default="1 mala de 23 kg", max_length=60)
    departure_month: str

    @field_validator("origin_iata", "destination_iata", "airline_iata", "currency")
    @classmethod
    def _upper(cls, v: str) -> str:
        return v.strip().upper()

    @field_validator("via")
    @classmethod
    def _via_upper(cls, v: list[str]) -> list[str]:
        return [x.strip().upper() for x in v if x.strip()]

    @field_validator("departure_month")
    @classmethod
    def _month(cls, v: str) -> str:
        if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", v):
            raise ValueError("departure_month deve estar no formato YYYY-MM")
        return v


class OfferOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    origin_iata: str
    destination_iata: str
    airline_iata: str
    price: float
    currency: str
    price_usd: float
    stops: int
    via: str
    duration_min: int
    cabin: str
    fare_family: str
    baggage: str
    departure_month: str
    created: bool = False
