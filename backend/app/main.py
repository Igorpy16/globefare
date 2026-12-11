"""GlobeFare — API FastAPI + frontend estático com globo 3D."""
from __future__ import annotations

from collections import defaultdict
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from statistics import quantiles

from fastapi import Depends, FastAPI, HTTPException, Query, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import models as m
from . import schemas as s
from .database import BASE_DIR, SessionLocal, get_db, init_db
from .geo import haversine_km

FRONTEND_DIR = BASE_DIR.parent / "frontend"


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    # Popula o banco automaticamente na primeira execução.
    with SessionLocal() as db:
        if db.scalar(select(func.count()).select_from(m.Airport)) == 0:
            from .seed import seed

            seed(db)
    yield


app = FastAPI(
    title="GlobeFare API",
    version="1.0.0",
    description="Custos de passagens aéreas para visualização em um globo 3D.",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"]
)


# ---------------------------------------------------------------- helpers
def _currency(db: Session, code: str) -> m.Currency:
    cur = db.get(m.Currency, code.upper())
    if not cur:
        raise HTTPException(400, f"Moeda desconhecida: {code}")
    return cur


def _resolve_origins(
    db: Session, origin_iata: str | None, origin_country: str | None
) -> list[m.Airport]:
    if origin_iata:
        ap = db.get(m.Airport, origin_iata.upper())
        if not ap:
            raise HTTPException(404, f"Aeroporto de origem não encontrado: {origin_iata}")
        return [ap]
    if origin_country:
        aps = db.scalars(
            select(m.Airport).where(
                m.Airport.country_code == origin_country.upper(), m.Airport.is_origin.is_(True)
            )
        ).all()
        if not aps:
            raise HTTPException(404, f"Nenhuma origem cadastrada para o país: {origin_country}")
        return list(aps)
    raise HTTPException(400, "Informe origin_iata ou origin_country")


def _airline_mini(a: m.Airline) -> s.AirlineMini:
    return s.AirlineMini(iata=a.iata, name=a.name, color=a.color)


def _money(v: float) -> float:
    return round(v, 2)


def _band(price: float, limits: list[float]) -> str:
    if not limits or price <= limits[0]:
        return "low"
    if price <= limits[1]:
        return "mid"
    if price <= limits[2]:
        return "high"
    return "top"


# ---------------------------------------------------------------- endpoints
@app.get("/api/health")
def health():
    return {"status": "ok", "time": datetime.now(timezone.utc).isoformat()}


@app.get("/api/meta", response_model=s.MetaOut)
def meta(db: Session = Depends(get_db)):
    """Moedas, meses com tarifas e companhias aéreas cadastradas."""
    months = db.scalars(
        select(m.FlightOffer.departure_month).distinct().order_by(m.FlightOffer.departure_month)
    ).all()
    return s.MetaOut(
        currencies=[s.CurrencyOut.model_validate(c) for c in db.scalars(select(m.Currency).order_by(m.Currency.code))],
        months=list(months),
        airlines=[_airline_mini(a) for a in db.scalars(select(m.Airline).order_by(m.Airline.name))],
    )


@app.get("/api/origins", response_model=list[s.OriginCountryOut])
def origins(db: Session = Depends(get_db)):
    """Países e aeroportos de origem cadastrados."""
    rows = db.scalars(
        select(m.Airport).where(m.Airport.is_origin.is_(True)).order_by(m.Airport.city)
    ).all()
    by_country: dict[str, list[m.Airport]] = defaultdict(list)
    for ap in rows:
        by_country[ap.country_code].append(ap)
    out = []
    for code, aps in by_country.items():
        c = db.get(m.Country, code)
        out.append(
            s.OriginCountryOut(
                code=c.code,
                name=c.name,
                currency=c.currency_code,
                airports=[s.AirportOut.model_validate(a) for a in aps],
            )
        )
    return sorted(out, key=lambda x: x.name)


@app.get("/api/routes", response_model=s.RoutesOut)
def routes(
    origin_iata: str | None = Query(None, description="IATA do aeroporto de origem, ex.: GRU"),
    origin_country: str | None = Query(None, description="ISO-2 do país de origem, ex.: BR"),
    max_price: float | None = Query(None, gt=0, description="Orçamento máximo (na moeda escolhida)"),
    stops: int | None = Query(None, ge=0, le=3, description="Número máximo de escalas"),
    departure_month: str | None = Query(None, pattern=r"^\d{4}-\d{2}$"),
    currency: str = Query("USD", min_length=3, max_length=3),
    db: Session = Depends(get_db),
):
    """Destinos a partir da origem, com menor preço, faixa de custo e resumo de companhias."""
    cur = _currency(db, currency)
    origin_aps = _resolve_origins(db, origin_iata, origin_country)
    origin_codes = [a.iata for a in origin_aps]

    q = select(
        m.FlightOffer.origin_iata,
        m.FlightOffer.destination_iata,
        m.FlightOffer.airline_iata,
        m.FlightOffer.price_usd,
        m.FlightOffer.stops,
        m.FlightOffer.duration_min,
        m.FlightOffer.departure_month,
    ).where(
        m.FlightOffer.origin_iata.in_(origin_codes),
        m.FlightOffer.destination_iata.not_in(origin_codes),
        m.FlightOffer.cabin == "economy",
    )
    if departure_month:
        q = q.where(m.FlightOffer.departure_month == departure_month)
    if stops is not None:
        q = q.where(m.FlightOffer.stops <= stops)

    grouped: dict[str, list] = defaultdict(list)
    for row in db.execute(q):
        grouped[row.destination_iata].append(row)

    airports = {a.iata: a for a in db.scalars(select(m.Airport))}
    airlines = {a.iata: a for a in db.scalars(select(m.Airline))}
    countries = {c.code: c.name for c in db.scalars(select(m.Country))}
    rate = cur.rate_per_usd

    dests: list[dict] = []
    for dest_code, rows in grouped.items():
        best = min(rows, key=lambda r: r.price_usd)
        fastest = min(rows, key=lambda r: r.duration_min)
        airline_codes = sorted({r.airline_iata for r in rows}, key=lambda c: min(r.price_usd for r in rows if r.airline_iata == c))
        dest = airports[dest_code]
        o = airports[best.origin_iata]
        dests.append(
            dict(
                destination=s.AirportOut.model_validate(dest),
                country_name=countries.get(dest.country_code, dest.country_code),
                origin_iata=best.origin_iata,
                min_price=_money(best.price_usd * rate),
                currency=cur.code,
                cheapest_airline=_airline_mini(airlines[best.airline_iata]),
                cheapest_duration_min=best.duration_min,
                cheapest_stops=best.stops,
                cheapest_month=best.departure_month,
                fastest_duration_min=fastest.duration_min,
                min_stops=min(r.stops for r in rows),
                airlines=[_airline_mini(airlines[c]) for c in airline_codes],
                distance_km=round(haversine_km(o.lat, o.lon, dest.lat, dest.lon)),
            )
        )

    ceiling = max((d["min_price"] for d in dests), default=None)
    if max_price is not None:
        dests = [d for d in dests if d["min_price"] <= max_price]

    prices = sorted(d["min_price"] for d in dests)
    limits = quantiles(prices, n=4, method="inclusive") if len(prices) >= 2 else []
    lo, hi = (prices[0], prices[-1]) if prices else (0, 0)
    span = (hi - lo) or 1
    for d in dests:
        d["band"] = _band(d["min_price"], limits)
        d["intensity"] = round((d["min_price"] - lo) / span, 4)

    dests.sort(key=lambda d: d["min_price"])
    return s.RoutesOut(
        origins=[s.AirportOut.model_validate(a) for a in origin_aps],
        currency=cur.code,
        departure_month=departure_month,
        stats=s.RouteStats(
            count=len(dests),
            min_price=lo if prices else None,
            max_price=hi if prices else None,
            price_ceiling=ceiling,
            band_limits=[_money(x) for x in limits],
        ),
        destinations=[s.DestinationOut(**d) for d in dests],
    )


@app.get("/api/routes/{destination_iata}/airlines", response_model=s.AirlineOptionsOut)
def route_airlines(
    destination_iata: str,
    origin_iata: str | None = Query(None),
    origin_country: str | None = Query(None),
    stops: int | None = Query(None, ge=0, le=3),
    departure_month: str | None = Query(None, pattern=r"^\d{4}-\d{2}$"),
    currency: str = Query("USD", min_length=3, max_length=3),
    db: Session = Depends(get_db),
):
    """Melhor opção por companhia aérea para o destino, destacando menor tarifa e rota mais rápida."""
    cur = _currency(db, currency)
    dest = db.get(m.Airport, destination_iata.upper())
    if not dest:
        raise HTTPException(404, f"Destino não encontrado: {destination_iata}")
    origin_aps = _resolve_origins(db, origin_iata, origin_country)
    origin_map = {a.iata: a for a in origin_aps}

    q = select(m.FlightOffer).where(
        m.FlightOffer.origin_iata.in_(list(origin_map)),
        m.FlightOffer.destination_iata == dest.iata,
        m.FlightOffer.cabin == "economy",
    )
    if stops is not None:
        q = q.where(m.FlightOffer.stops <= stops)

    by_airline: dict[str, list[m.FlightOffer]] = defaultdict(list)
    month_best: dict[str, m.FlightOffer] = {}
    for off in db.scalars(q):
        cur_best = month_best.get(off.departure_month)
        if cur_best is None or off.price_usd < cur_best.price_usd:
            month_best[off.departure_month] = off
        if departure_month and off.departure_month != departure_month:
            continue
        by_airline[off.airline_iata].append(off)

    airports = {a.iata: a for a in db.scalars(select(m.Airport))}
    rate = cur.rate_per_usd
    options: list[s.AirlineOption] = []
    for offers in by_airline.values():
        best = min(offers, key=lambda o: (o.price_usd, o.duration_min))
        options.append(
            s.AirlineOption(
                airline=_airline_mini(best.airline),
                origin_iata=best.origin_iata,
                price=_money(best.price_usd * rate),
                currency=cur.code,
                stops=best.stops,
                via=[s.AirportOut.model_validate(airports[v]) for v in best.via.split(",") if v in airports],
                duration_min=best.duration_min,
                cabin=best.cabin,
                fare_family=best.fare_family,
                baggage=best.baggage,
                departure_month=best.departure_month,
                other_fares=len(offers) - 1,
            )
        )

    options.sort(key=lambda o: (o.price, o.duration_min))
    if options:
        options[0].is_cheapest = True
        min(options, key=lambda o: (o.duration_min, o.price)).is_fastest = True

    main_origin = origin_map[options[0].origin_iata] if options else origin_aps[0]
    return s.AirlineOptionsOut(
        origin=s.AirportOut.model_validate(main_origin),
        destination=s.AirportOut.model_validate(dest),
        country_name=dest.country.name,
        currency=cur.code,
        departure_month=departure_month,
        distance_km=round(haversine_km(main_origin.lat, main_origin.lon, dest.lat, dest.lon)),
        options=options,
        month_prices=[
            s.MonthPrice(month=k, price=_money(v.price_usd * rate), airline_iata=v.airline_iata)
            for k, v in sorted(month_best.items())
        ],
    )


@app.post("/api/offers", response_model=s.OfferOut)
def upsert_offer(payload: s.OfferIn, response: Response, db: Session = Depends(get_db)):
    """Cadastra ou atualiza uma tarifa (chave: origem, destino, companhia, mês, cabine, família)."""
    if payload.origin_iata == payload.destination_iata:
        raise HTTPException(422, "Origem e destino devem ser diferentes")
    for code in [payload.origin_iata, payload.destination_iata, *payload.via]:
        if not db.get(m.Airport, code):
            raise HTTPException(404, f"Aeroporto não cadastrado: {code}")
    if not db.get(m.Airline, payload.airline_iata):
        raise HTTPException(404, f"Companhia não cadastrada: {payload.airline_iata}")
    cur = _currency(db, payload.currency)

    stops = payload.stops if payload.stops is not None else len(payload.via)
    values = dict(
        price=payload.price,
        currency=cur.code,
        price_usd=round(payload.price / cur.rate_per_usd, 2),
        stops=stops,
        via=",".join(payload.via),
        duration_min=payload.duration_min,
        baggage=payload.baggage,
        updated_at=datetime.now(timezone.utc),
    )
    offer = db.scalar(
        select(m.FlightOffer).where(
            m.FlightOffer.origin_iata == payload.origin_iata,
            m.FlightOffer.destination_iata == payload.destination_iata,
            m.FlightOffer.airline_iata == payload.airline_iata,
            m.FlightOffer.departure_month == payload.departure_month,
            m.FlightOffer.cabin == payload.cabin,
            m.FlightOffer.fare_family == payload.fare_family,
        )
    )
    created = offer is None
    if created:
        offer = m.FlightOffer(
            origin_iata=payload.origin_iata,
            destination_iata=payload.destination_iata,
            airline_iata=payload.airline_iata,
            departure_month=payload.departure_month,
            cabin=payload.cabin,
            fare_family=payload.fare_family,
            **values,
        )
        db.add(offer)
    else:
        for k, v in values.items():
            setattr(offer, k, v)
    db.commit()
    db.refresh(offer)
    response.status_code = 201 if created else 200
    out = s.OfferOut.model_validate(offer)
    out.created = created
    return out


# Frontend estático (montado por último para não sobrepor /api)
if FRONTEND_DIR.exists():
    app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
