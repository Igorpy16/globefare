"""Popula o banco com países, aeroportos, companhias e tarifas realistas (dados simulados).

Uso:
    python -m app.seed               # popula se estiver vazio
    python -m app.seed --reset       # apaga tudo e recria
    python -m app.seed --import-csv ../data/sample_offers.csv   # importa tarifas de um CSV
"""
from __future__ import annotations

import argparse
import csv
import random
from pathlib import Path

from sqlalchemy import delete, func, insert, select
from sqlalchemy.orm import Session

from . import models as m
from .database import SessionLocal, init_db
from .geo import haversine_km

YEAR = 2027
MONTHS = [f"{YEAR}-{i:02d}" for i in range(1, 13)]

# code, nome, símbolo, unidades por 1 USD (cotações aproximadas, apenas para demonstração)
CURRENCIES = [
    ("USD", "Dólar americano", "$", 1.0),
    ("BRL", "Real brasileiro", "R$", 5.45),
    ("EUR", "Euro", "€", 0.92),
    ("GBP", "Libra esterlina", "£", 0.79),
    ("JPY", "Iene japonês", "¥", 151.0),
    ("CAD", "Dólar canadense", "C$", 1.37),
    ("MXN", "Peso mexicano", "MX$", 18.2),
    ("ARS", "Peso argentino", "AR$", 1050.0),
    ("CLP", "Peso chileno", "CLP$", 940.0),
    ("COP", "Peso colombiano", "COL$", 4050.0),
    ("PEN", "Sol peruano", "S/", 3.75),
    ("UYU", "Peso uruguaio", "$U", 40.5),
    ("AUD", "Dólar australiano", "A$", 1.52),
    ("NZD", "Dólar neozelandês", "NZ$", 1.66),
    ("AED", "Dirham dos EAU", "AED", 3.67),
    ("QAR", "Rial catariano", "QAR", 3.64),
    ("ZAR", "Rand sul-africano", "R", 18.1),
    ("INR", "Rupia indiana", "₹", 84.0),
    ("CHF", "Franco suíço", "CHF", 0.88),
    ("TRY", "Lira turca", "₺", 34.5),
    ("SGD", "Dólar de Singapura", "S$", 1.34),
    ("HKD", "Dólar de Hong Kong", "HK$", 7.8),
    ("KRW", "Won sul-coreano", "₩", 1380.0),
    ("CNY", "Yuan chinês", "¥", 7.2),
    ("THB", "Baht tailandês", "฿", 35.5),
    ("EGP", "Libra egípcia", "E£", 49.0),
    ("KES", "Xelim queniano", "KSh", 129.0),
    ("MAD", "Dirham marroquino", "MAD", 9.9),
    ("PAB", "Balboa panamenho", "B/.", 1.0),
]

COUNTRIES = [
    ("BR", "Brasil", "BRL"), ("US", "Estados Unidos", "USD"), ("CA", "Canadá", "CAD"),
    ("MX", "México", "MXN"), ("PA", "Panamá", "PAB"), ("CO", "Colômbia", "COP"),
    ("PE", "Peru", "PEN"), ("CL", "Chile", "CLP"), ("AR", "Argentina", "ARS"),
    ("UY", "Uruguai", "UYU"), ("GB", "Reino Unido", "GBP"), ("FR", "França", "EUR"),
    ("NL", "Países Baixos", "EUR"), ("DE", "Alemanha", "EUR"), ("ES", "Espanha", "EUR"),
    ("PT", "Portugal", "EUR"), ("IT", "Itália", "EUR"), ("CH", "Suíça", "CHF"),
    ("TR", "Turquia", "TRY"), ("GR", "Grécia", "EUR"), ("AE", "Emirados Árabes Unidos", "AED"),
    ("QA", "Catar", "QAR"), ("EG", "Egito", "EGP"), ("ZA", "África do Sul", "ZAR"),
    ("KE", "Quênia", "KES"), ("MA", "Marrocos", "MAD"), ("IN", "Índia", "INR"),
    ("SG", "Singapura", "SGD"), ("TH", "Tailândia", "THB"), ("HK", "Hong Kong", "HKD"),
    ("JP", "Japão", "JPY"), ("KR", "Coreia do Sul", "KRW"), ("CN", "China", "CNY"),
    ("AU", "Austrália", "AUD"), ("NZ", "Nova Zelândia", "NZD"),
]

# iata, nome, cidade, país, lat, lon, é origem?
AIRPORTS = [
    ("GRU", "Aeroporto Internacional de Guarulhos", "São Paulo", "BR", -23.4356, -46.4731, True),
    ("GIG", "Aeroporto Internacional do Galeão", "Rio de Janeiro", "BR", -22.8090, -43.2506, True),
    ("BSB", "Aeroporto Internacional de Brasília", "Brasília", "BR", -15.8711, -47.9186, False),
    ("SSA", "Aeroporto Internacional de Salvador", "Salvador", "BR", -12.9086, -38.3225, False),
    ("JFK", "John F. Kennedy International", "Nova York", "US", 40.6413, -73.7781, True),
    ("LAX", "Los Angeles International", "Los Angeles", "US", 33.9416, -118.4085, True),
    ("MIA", "Miami International", "Miami", "US", 25.7959, -80.2870, False),
    ("ORD", "O'Hare International", "Chicago", "US", 41.9742, -87.9073, False),
    ("ATL", "Hartsfield-Jackson Atlanta", "Atlanta", "US", 33.6407, -84.4277, False),
    ("DFW", "Dallas/Fort Worth International", "Dallas", "US", 32.8998, -97.0403, False),
    ("SFO", "San Francisco International", "São Francisco", "US", 37.6213, -122.3790, False),
    ("HNL", "Daniel K. Inouye International", "Honolulu", "US", 21.3187, -157.9225, False),
    ("YYZ", "Toronto Pearson International", "Toronto", "CA", 43.6777, -79.6248, True),
    ("MEX", "Aeropuerto Internacional Benito Juárez", "Cidade do México", "MX", 19.4361, -99.0719, True),
    ("CUN", "Aeropuerto Internacional de Cancún", "Cancún", "MX", 21.0365, -86.8771, False),
    ("PTY", "Aeropuerto Internacional de Tocumen", "Cidade do Panamá", "PA", 9.0714, -79.3835, False),
    ("BOG", "Aeropuerto Internacional El Dorado", "Bogotá", "CO", 4.7016, -74.1469, False),
    ("LIM", "Aeropuerto Internacional Jorge Chávez", "Lima", "PE", -12.0219, -77.1143, False),
    ("SCL", "Aeropuerto Internacional Arturo Merino Benítez", "Santiago", "CL", -33.3930, -70.7858, True),
    ("EZE", "Aeropuerto Internacional Ministro Pistarini", "Buenos Aires", "AR", -34.8222, -58.5358, True),
    ("MVD", "Aeropuerto Internacional de Carrasco", "Montevidéu", "UY", -34.8384, -56.0308, False),
    ("LHR", "London Heathrow", "Londres", "GB", 51.4700, -0.4543, True),
    ("CDG", "Paris-Charles de Gaulle", "Paris", "FR", 49.0097, 2.5479, True),
    ("AMS", "Amsterdam Schiphol", "Amsterdã", "NL", 52.3105, 4.7683, False),
    ("FRA", "Frankfurt am Main", "Frankfurt", "DE", 50.0379, 8.5622, True),
    ("MAD", "Adolfo Suárez Madrid-Barajas", "Madri", "ES", 40.4983, -3.5676, True),
    ("BCN", "Josep Tarradellas Barcelona-El Prat", "Barcelona", "ES", 41.2974, 2.0833, False),
    ("LIS", "Aeroporto Humberto Delgado", "Lisboa", "PT", 38.7742, -9.1342, True),
    ("FCO", "Roma Fiumicino", "Roma", "IT", 41.8003, 12.2389, False),
    ("ZRH", "Zürich Airport", "Zurique", "CH", 47.4582, 8.5555, False),
    ("IST", "İstanbul Havalimanı", "Istambul", "TR", 41.2753, 28.7519, False),
    ("ATH", "Athens International", "Atenas", "GR", 37.9364, 23.9445, False),
    ("DXB", "Dubai International", "Dubai", "AE", 25.2532, 55.3657, True),
    ("DOH", "Hamad International", "Doha", "QA", 25.2731, 51.6081, False),
    ("CAI", "Cairo International", "Cairo", "EG", 30.1219, 31.4056, False),
    ("JNB", "O. R. Tambo International", "Joanesburgo", "ZA", -26.1367, 28.2411, True),
    ("CPT", "Cape Town International", "Cidade do Cabo", "ZA", -33.9715, 18.6021, False),
    ("NBO", "Jomo Kenyatta International", "Nairóbi", "KE", -1.3192, 36.9278, False),
    ("CMN", "Mohammed V International", "Casablanca", "MA", 33.3675, -7.5898, False),
    ("DEL", "Indira Gandhi International", "Nova Délhi", "IN", 28.5562, 77.1000, False),
    ("BOM", "Chhatrapati Shivaji Maharaj International", "Mumbai", "IN", 19.0896, 72.8656, False),
    ("SIN", "Singapore Changi", "Singapura", "SG", 1.3644, 103.9915, False),
    ("BKK", "Suvarnabhumi", "Bangkok", "TH", 13.6900, 100.7501, False),
    ("HKG", "Hong Kong International", "Hong Kong", "HK", 22.3080, 113.9185, False),
    ("NRT", "Narita International", "Tóquio", "JP", 35.7720, 140.3929, True),
    ("ICN", "Incheon International", "Seul", "KR", 37.4602, 126.4407, False),
    ("PVG", "Shanghai Pudong International", "Xangai", "CN", 31.1443, 121.8083, False),
    ("SYD", "Sydney Kingsford Smith", "Sydney", "AU", -33.9399, 151.1753, True),
    ("MEL", "Melbourne Airport", "Melbourne", "AU", -37.6690, 144.8410, False),
    ("AKL", "Auckland Airport", "Auckland", "NZ", -37.0082, 174.7850, False),
]

# iata, icao, nome, país, cor, hubs, fator de preço (premium > 1)
# Alcance máximo de voo direto (km) para companhias regionais; demais: 15.500 km
NONSTOP_RANGE = {"G3": 6600, "AD": 9500, "AM": 9000, "CM": 7000, "AV": 9000, "AR": 11000, "AT": 9000, "MS": 9000, "KQ": 9000}
AIRLINES = [
    ("LA", "LAN", "LATAM Airlines", "CL", "#e8114b", "GRU,SCL,LIM", 1.00),
    ("G3", "GLO", "GOL Linhas Aéreas", "BR", "#ff7a1a", "GRU,GIG", 0.88),
    ("AD", "AZU", "Azul Linhas Aéreas", "BR", "#3d8bfd", "GRU", 0.93),
    ("AA", "AAL", "American Airlines", "US", "#7aa7d9", "DFW,MIA", 1.04),
    ("UA", "UAL", "United Airlines", "US", "#5b8def", "ORD,SFO", 1.05),
    ("DL", "DAL", "Delta Air Lines", "US", "#e03a4e", "ATL,JFK", 1.06),
    ("AC", "ACA", "Air Canada", "CA", "#f4505f", "YYZ", 1.02),
    ("AM", "AMX", "Aeroméxico", "MX", "#6c8fe6", "MEX", 0.95),
    ("CM", "CMP", "Copa Airlines", "PA", "#4c79c7", "PTY", 0.92),
    ("AV", "AVA", "Avianca", "CO", "#ff4d5e", "BOG", 0.90),
    ("AR", "ARG", "Aerolíneas Argentinas", "AR", "#6cc3f0", "EZE", 0.91),
    ("BA", "BAW", "British Airways", "GB", "#4f7cc0", "LHR", 1.12),
    ("AF", "AFR", "Air France", "FR", "#ff4f45", "CDG", 1.08),
    ("KL", "KLM", "KLM", "NL", "#20b5f0", "AMS", 1.04),
    ("LH", "DLH", "Lufthansa", "DE", "#f9ba00", "FRA", 1.10),
    ("IB", "IBE", "Iberia", "ES", "#ef3e50", "MAD", 0.97),
    ("TP", "TAP", "TAP Air Portugal", "PT", "#3bb54a", "LIS", 0.94),
    ("TK", "THY", "Turkish Airlines", "TR", "#e0303e", "IST", 0.93),
    ("EK", "UAE", "Emirates", "AE", "#d4a017", "DXB", 1.12),
    ("QR", "QTR", "Qatar Airways", "QA", "#b8457f", "DOH", 1.09),
    ("SQ", "SIA", "Singapore Airlines", "SG", "#f6b13c", "SIN", 1.15),
    ("CX", "CPA", "Cathay Pacific", "HK", "#1fb39b", "HKG", 1.10),
    ("JL", "JAL", "Japan Airlines", "JP", "#ff5252", "NRT", 1.11),
    ("KE", "KAL", "Korean Air", "KR", "#2ab0e6", "ICN", 1.03),
    ("QF", "QFA", "Qantas", "AU", "#ff3b30", "SYD", 1.10),
    ("NZ", "ANZ", "Air New Zealand", "NZ", "#b9c2cc", "AKL", 1.06),
    ("AI", "AIC", "Air India", "IN", "#ff8a3d", "DEL,BOM", 0.89),
    ("MS", "MSR", "EgyptAir", "EG", "#6f8fd6", "CAI", 0.86),
    ("SA", "SAA", "South African Airways", "ZA", "#28a7e0", "JNB", 0.95),
    ("KQ", "KQA", "Kenya Airways", "KE", "#e64040", "NBO", 0.90),
    ("AT", "RAM", "Royal Air Maroc", "MA", "#d6343f", "CMN", 0.87),
]

# Sazonalidade (alta temporada em dez/jan/jul)
SEASON = {1: 1.22, 2: 1.08, 3: 0.95, 4: 0.92, 5: 0.88, 6: 1.0, 7: 1.24, 8: 1.08, 9: 0.9, 10: 0.92, 11: 0.97, 12: 1.32}

FARE_FAMILIES = [
    ("light", 0.86, "Somente bagagem de mão (10 kg)"),
    ("standard", 1.0, "Bagagem de mão + 1 mala de 23 kg"),
]


def _dist(a, b) -> float:
    return haversine_km(a.lat, a.lon, b.lat, b.lon)


def _candidate_routings(o, d, airlines, ap, rng: random.Random):
    """Retorna [(airline, [via...])] plausíveis para o trecho o -> d."""
    direct = _dist(o, d)
    result: dict[str, list[str]] = {}

    for al in airlines:
        hubs = [h for h in al.hubs.split(",") if h in ap]
        local = al.country_code in (o.country_code, d.country_code) or o.iata in hubs or d.iata in hubs
        if not local:
            continue
        if (o.iata in hubs or d.iata in hubs) and direct < NONSTOP_RANGE.get(al.iata, 15500):
            result[al.iata] = []  # voo direto a partir/para o hub
        else:
            # conecta pelo hub com menor desvio
            best = min(hubs, key=lambda h: _dist(o, ap[h]) + _dist(ap[h], d))
            if best in (o.iata, d.iata):
                continue  # sem voo direto possível e o hub é a própria ponta do trecho
            rng_km = NONSTOP_RANGE.get(al.iata, 15500)
            legs_ok = max(_dist(o, ap[best]), _dist(ap[best], d)) < rng_km
            ratio = (_dist(o, ap[best]) + _dist(ap[best], d)) / direct
            if legs_ok and ratio < 1.9:
                result[al.iata] = [best]

    # Companhias de conexão (hubs globais) com desvio aceitável
    scored = []
    for al in airlines:
        if al.iata in result:
            continue
        for h in al.hubs.split(","):
            if h not in ap or h in (o.iata, d.iata):
                continue
            if max(_dist(o, ap[h]), _dist(ap[h], d)) > NONSTOP_RANGE.get(al.iata, 15500):
                continue
            ratio = (_dist(o, ap[h]) + _dist(ap[h], d)) / direct
            scored.append((ratio, al.iata, h))
    scored.sort()
    picked = 0
    seen = set()
    for ratio, code, hub in scored:
        if code in seen:
            continue
        if ratio > (1.25 if picked >= 3 else 1.6):
            break
        seen.add(code)
        result[code] = [hub]
        picked += 1
        if picked >= 6:
            break

    # Rotas muito longas: algumas conexões ganham uma 2ª escala em outro hub (trechos >= 2.000 km)
    if direct > 12000:
        all_hubs = {h for al in airlines for h in al.hubs.split(",") if h in ap}
        for code, via in list(result.items()):
            if len(via) != 1 or rng.random() > 0.35:
                continue
            hub = ap[via[0]]
            options = [
                ap[x] for x in all_hubs
                if x not in (o.iata, d.iata, hub.iata)
                and _dist(hub, ap[x]) >= 2000 and _dist(ap[x], d) >= 2000
            ]
            if not options:
                continue
            extra = min(options, key=lambda x: _dist(hub, x) + _dist(x, d))
            if (_dist(o, hub) + _dist(hub, extra) + _dist(extra, d)) / direct < 1.25:
                result[code] = [hub.iata, extra.iata]
    return result


def _flight_minutes(path, ap) -> int:
    total = 0.0
    for a, b in zip(path, path[1:]):
        km = _dist(ap[a], ap[b])
        total += km / 830 * 60 + 35  # cruzeiro + taxi/subida/descida
    return int(total)


def seed(db: Session, reset: bool = False) -> dict:
    init_db()
    if reset:
        for model in (m.FlightOffer, m.Airline, m.Airport, m.Country, m.Currency):
            db.execute(delete(model))
        db.commit()
    elif db.scalar(select(func.count()).select_from(m.Airport)):
        return {"skipped": True}

    rng = random.Random(42)
    db.add_all(m.Currency(code=c, name=n, symbol=sy, rate_per_usd=r) for c, n, sy, r in CURRENCIES)
    db.flush()
    db.add_all(m.Country(code=c, name=n, currency_code=cur) for c, n, cur in COUNTRIES)
    db.flush()
    db.add_all(
        m.Airport(iata=i, name=n, city=c, country_code=cc, lat=la, lon=lo, is_origin=orig)
        for i, n, c, cc, la, lo, orig in AIRPORTS
    )
    db.flush()
    factors = {}
    for i, icao, n, cc, color, hubs, f in AIRLINES:
        db.add(m.Airline(iata=i, icao=icao, name=n, country_code=cc, color=color, hubs=hubs))
        factors[i] = f
    db.commit()

    ap = {a.iata: a for a in db.scalars(select(m.Airport))}
    airlines = list(db.scalars(select(m.Airline)))
    origins = [a for a in ap.values() if a.is_origin]

    rows = []
    for o in origins:
        for d in ap.values():
            if d.iata == o.iata:
                continue
            direct = _dist(o, d)
            if direct < 250:
                continue
            routings = _candidate_routings(o, d, airlines, ap, rng)
            for code, via in routings.items():
                path = [o.iata, *via, d.iata]
                layovers = [rng.randint(70, 260) for _ in via]
                duration = _flight_minutes(path, ap) + sum(layovers)
                stops_factor = {0: 1.12, 1: 1.0, 2: 0.9}.get(len(via), 0.85)
                # ida e volta em classe econômica, USD
                base = (70 + 0.125 * direct) * factors[code] * stops_factor
                if direct < 2500:
                    base *= 1.15  # trechos curtos têm custo fixo proporcionalmente maior
                route_noise = rng.uniform(0.9, 1.12)
                for month in MONTHS:
                    season = SEASON[int(month[-2:])]
                    month_noise = rng.uniform(0.93, 1.08)
                    std_price = base * route_noise * season * month_noise
                    for family, mult, baggage in FARE_FAMILIES:
                        price = round(std_price * mult, 2)
                        rows.append(
                            dict(
                                origin_iata=o.iata,
                                destination_iata=d.iata,
                                airline_iata=code,
                                price=price,
                                currency="USD",
                                price_usd=price,
                                stops=len(via),
                                via=",".join(via),
                                duration_min=duration,
                                cabin="economy",
                                fare_family=family,
                                baggage=baggage,
                                departure_month=month,
                            )
                        )
    for i in range(0, len(rows), 5000):
        db.execute(insert(m.FlightOffer), rows[i : i + 5000])
    db.commit()
    return {
        "currencies": len(CURRENCIES),
        "countries": len(COUNTRIES),
        "airports": len(AIRPORTS),
        "airlines": len(AIRLINES),
        "offers": len(rows),
    }


def import_csv(db: Session, path: Path) -> int:
    """Importa/atualiza tarifas de um CSV (mesmas colunas do POST /api/offers; 'via' separado por '|')."""
    from .main import upsert_offer  # reaproveita a validação da API
    from .schemas import OfferIn
    from fastapi import Response

    count = 0
    with open(path, newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            payload = OfferIn(
                origin_iata=row["origin_iata"],
                destination_iata=row["destination_iata"],
                airline_iata=row["airline_iata"],
                price=float(row["price"]),
                currency=row.get("currency") or "USD",
                stops=int(row["stops"]) if row.get("stops") else None,
                via=[v for v in (row.get("via") or "").split("|") if v],
                duration_min=int(row["duration_min"]),
                cabin=row.get("cabin") or "economy",
                fare_family=row.get("fare_family") or "standard",
                baggage=row.get("baggage") or "1 mala de 23 kg",
                departure_month=row["departure_month"],
            )
            upsert_offer(payload, Response(), db)
            count += 1
    return count


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed do banco GlobeFare")
    parser.add_argument("--reset", action="store_true", help="apaga e recria todos os dados")
    parser.add_argument("--import-csv", type=Path, help="importa tarifas de um arquivo CSV")
    args = parser.parse_args()
    with SessionLocal() as db:
        if args.import_csv:
            seed(db)
            print(f"Tarifas importadas/atualizadas: {import_csv(db, args.import_csv)}")
        else:
            print(seed(db, reset=args.reset))


if __name__ == "__main__":
    main()
