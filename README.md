# GlobeFare

![Python](https://img.shields.io/badge/Python-3776AB?style=flat-square&logo=python&logoColor=white) ![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white) ![SQLite](https://img.shields.io/badge/SQLite-003B57?style=flat-square&logo=sqlite&logoColor=white) [![Licença MIT](https://img.shields.io/badge/licen%C3%A7a-MIT-blue.svg?style=flat-square)](LICENSE)

Visualização interativa de custos de passagens aéreas em um **globo terrestre 3D**.
Backend em **Python (FastAPI + SQLAlchemy + Pydantic)**, banco **SQLite** local (ou PostgreSQL gratuito via `DATABASE_URL`) e frontend com **globe.gl** (open-source, MIT).

**Custo zero:** nenhuma chave de API, cartão ou serviço pago. O banco já vem populado com dados simulados realistas.

> As tarifas são **simuladas** para demonstração (geradas a partir da distância, perfil da companhia, escalas e sazonalidade). Não são preços reais de venda.

## Demo

![Demo do GlobeFare: globo girando, rota GRU → Lisboa, rota por companhia e troca de origem para Tóquio](docs/demo.gif)

| Visão geral — origem São Paulo | Rota GRU → Lisboa, por companhia |
|---|---|
| ![Visão geral](docs/overview.png) | ![Rota GRU para Lisboa](docs/route.png) |

![Rota JFK → Tóquio com escalas destacadas](docs/route-jfk-nrt.png)

Para regenerar as imagens (com o servidor rodando): `pip install -r requirements-dev.txt` e `python scripts/capture_demo.py`.
Usa o Edge/Chrome já instalado via Playwright.

---

## Estrutura

```
globefare/
├── LICENSE
├── requirements.txt
├── .env.example             # DATABASE_URL opcional (Neon/Supabase)
├── data/
│   └── sample_offers.csv    # exemplo de importação de tarifas via CSV
├── backend/
│   ├── globefare.db         # criado automaticamente (SQLite)
│   └── app/
│       ├── main.py          # FastAPI: endpoints REST + serve o frontend
│       ├── database.py      # engine/sessão SQLAlchemy (SQLite ou PostgreSQL)
│       ├── models.py        # tabelas: currencies, countries, airports, airlines, flight_offers
│       ├── schemas.py       # modelos Pydantic de entrada/saída
│       ├── seed.py          # população inicial + importação CSV
│       └── geo.py           # distância haversine
├── frontend/
│   ├── index.html
│   ├── styles.css
│   └── app.js               # globo 3D, arcos, filtros, painel de companhias
├── docs/                    # screenshots e GIF da demo
└── scripts/
    └── capture_demo.py      # gera as imagens de docs/ (Playwright + Pillow)
```

## Como rodar

Precisa de Python 3.10+ e Git.

**Windows (PowerShell)**

```powershell
git clone https://github.com/Igorpy16/globefare.git
cd globefare
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
cd backend
uvicorn app.main:app --reload --port 8000
```

**Linux / macOS**

```bash
git clone https://github.com/Igorpy16/globefare.git
cd globefare
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cd backend
uvicorn app.main:app --reload --port 8000
```

Abra **http://localhost:8000** — o frontend é servido pelo próprio FastAPI.
Documentação interativa da API: **http://localhost:8000/docs**.

No primeiro start o banco `backend/globefare.db` é criado e populado automaticamente
(15 países de origem, 50 aeroportos, 31 companhias, ~129 mil tarifas em 12 meses de 2027).

### Comandos do banco

```powershell
python -m app.seed --reset                              # apaga e recria todos os dados
python -m app.seed --import-csv ..\data\sample_offers.csv   # importa/atualiza tarifas de um CSV
```

(rodar dentro de `backend/` com o ambiente virtual ativo)

### PostgreSQL gratuito na nuvem (opcional)

1. Crie um banco no tier gratuito do [Neon](https://neon.tech) ou [Supabase](https://supabase.com).
2. `pip install "psycopg[binary]"`
3. Copie `.env.example` para `.env` e preencha `DATABASE_URL=postgresql://...`
4. Inicie normalmente — tabelas e seed são criados no primeiro start.

## API

| Método | Rota | Descrição |
|---|---|---|
| GET | `/api/origins` | Países e aeroportos de origem |
| GET | `/api/meta` | Moedas, meses disponíveis e companhias |
| GET | `/api/routes` | Destinos a partir de `origin_iata` **ou** `origin_country`, com filtros `max_price`, `stops` (máx. escalas), `departure_month` (`YYYY-MM`), `currency`. Retorna coordenadas, menor preço, faixa (`band`: low/mid/high/top), `intensity` e resumo de companhias |
| GET | `/api/routes/{destination_iata}/airlines` | Melhor opção por companhia, com escalas (coordenadas), duração e flags `is_cheapest` / `is_fastest` |
| POST | `/api/offers` | Cadastra ou atualiza uma tarifa (201 = criada, 200 = atualizada) |

Exemplos:

```powershell
curl "http://localhost:8000/api/routes?origin_iata=GRU&currency=BRL&stops=1&departure_month=2027-05"
curl "http://localhost:8000/api/routes/LIS/airlines?origin_country=BR&currency=EUR"
curl -X POST http://localhost:8000/api/offers -H "Content-Type: application/json" -d '{\"origin_iata\":\"GRU\",\"destination_iata\":\"LIS\",\"airline_iata\":\"TP\",\"price\":2999,\"currency\":\"BRL\",\"duration_min\":610,\"departure_month\":\"2027-05\",\"fare_family\":\"promo\"}'
```

Preços são armazenados na moeda informada e normalizados em `price_usd`; a conversão usa a tabela `currencies` (cotações fixas de demonstração, editáveis no banco).

## Uso do globo

Visual monocromático: o país de origem fica **totalmente branco**, os demais em tons escuros; países com destinos são um pouco mais claros que os sem rotas.

- **Arrastar** gira, **scroll/pinça** dá zoom; o globo gira sozinho até a primeira interação.
- Arcos em escala de cinza por faixa de preço (branco = barato → cinza escuro = premium); traço mais grosso = mais barato.
- **Hover** em arco, marcador ou país: destino, menor preço, companhia mais barata, duração.
- **Clique em um país**: se for uma origem cadastrada, vira a nova origem; senão abre o destino mais barato dele.
- **Clique em destino** (globo ou quadro): câmera voa até a rota; o painel direito mostra preço por mês (clicável) e as opções por companhia.
- **Clique em uma companhia**: desenha a rota dela com as escalas no globo.
- Filtros: orçamento, escalas, mês (grade jan–dez) e moeda. **Resetar visão** limpa a seleção.
- Link direto: `http://localhost:8000/?origin=JFK` (ou `?origin=BR`), e com destino aberto: `?origin=GRU&dest=LIS`.

## Fontes gratuitas

- [globe.gl](https://github.com/vasturiano/globe.gl) via CDN unpkg e contornos de países Natural Earth 1:110m (domínio público) via jsDelivr — sem chave.
- Fontes IBM Plex Mono e Instrument Serif (Google Fonts, licença OFL).
- Para usar dados próprios: importe CSV (`--import-csv`) ou envie via `POST /api/offers`.
  Coordenadas de aeroportos podem vir do dataset aberto [OurAirports](https://ourairports.com/data/).

## Licença

Código sob a licença [MIT](LICENSE). As bibliotecas, fontes e mapas usados mantêm as licenças próprias listadas acima.
