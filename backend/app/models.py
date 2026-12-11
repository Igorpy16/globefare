"""Modelos relacionais do GlobeFare."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


class Currency(Base):
    __tablename__ = "currencies"

    code: Mapped[str] = mapped_column(String(3), primary_key=True)
    name: Mapped[str] = mapped_column(String(64))
    symbol: Mapped[str] = mapped_column(String(8))
    rate_per_usd: Mapped[float] = mapped_column(Float)  # quantas unidades valem 1 USD


class Country(Base):
    __tablename__ = "countries"

    code: Mapped[str] = mapped_column(String(2), primary_key=True)  # ISO 3166-1 alpha-2
    name: Mapped[str] = mapped_column(String(80))
    currency_code: Mapped[str] = mapped_column(ForeignKey("currencies.code"))

    airports: Mapped[list["Airport"]] = relationship(back_populates="country")


class Airport(Base):
    __tablename__ = "airports"

    iata: Mapped[str] = mapped_column(String(3), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    city: Mapped[str] = mapped_column(String(80))
    country_code: Mapped[str] = mapped_column(ForeignKey("countries.code"), index=True)
    lat: Mapped[float] = mapped_column(Float)
    lon: Mapped[float] = mapped_column(Float)
    is_origin: Mapped[bool] = mapped_column(Boolean, default=False)

    country: Mapped[Country] = relationship(back_populates="airports")


class Airline(Base):
    __tablename__ = "airlines"

    iata: Mapped[str] = mapped_column(String(2), primary_key=True)
    icao: Mapped[str] = mapped_column(String(3))
    name: Mapped[str] = mapped_column(String(80))
    country_code: Mapped[str] = mapped_column(ForeignKey("countries.code"))
    color: Mapped[str] = mapped_column(String(9))  # cor de destaque no globo
    hubs: Mapped[str] = mapped_column(String(64), default="")  # IATA separados por vírgula


class FlightOffer(Base):
    __tablename__ = "flight_offers"
    __table_args__ = (
        UniqueConstraint(
            "origin_iata",
            "destination_iata",
            "airline_iata",
            "departure_month",
            "cabin",
            "fare_family",
            name="uq_offer",
        ),
        Index("ix_offer_origin_month", "origin_iata", "departure_month"),
        Index("ix_offer_origin_dest", "origin_iata", "destination_iata"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    origin_iata: Mapped[str] = mapped_column(ForeignKey("airports.iata"))
    destination_iata: Mapped[str] = mapped_column(ForeignKey("airports.iata"))
    airline_iata: Mapped[str] = mapped_column(ForeignKey("airlines.iata"))
    price: Mapped[float] = mapped_column(Float)
    currency: Mapped[str] = mapped_column(ForeignKey("currencies.code"))
    price_usd: Mapped[float] = mapped_column(Float, index=True)  # normalizado p/ ordenar e filtrar
    stops: Mapped[int] = mapped_column(Integer, default=0)
    via: Mapped[str] = mapped_column(String(32), default="")  # escalas, IATA separados por vírgula
    duration_min: Mapped[int] = mapped_column(Integer)
    cabin: Mapped[str] = mapped_column(String(20), default="economy")
    fare_family: Mapped[str] = mapped_column(String(20), default="standard")
    baggage: Mapped[str] = mapped_column(String(60), default="")
    departure_month: Mapped[str] = mapped_column(String(7))  # "YYYY-MM"
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )

    origin: Mapped[Airport] = relationship(foreign_keys=[origin_iata])
    destination: Mapped[Airport] = relationship(foreign_keys=[destination_iata])
    airline: Mapped[Airline] = relationship()
