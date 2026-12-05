**Tenant Ledger** (needs only Docker). Run: `docker compose up --build`, then open http://localhost:8000/docs (port busy? prefix `PORT=8010`).
Create a firm and its writer/reader/support keys: `docker compose exec api python -m app.seed "Northbridge Advisory"`; send one as `X-API-Key`.
Import a file: `curl -H "X-API-Key: $KEY" -H "Content-Type: text/csv" --data-binary @sample.csv http://localhost:8000/imports`
Tests (separate throwaway database): `docker compose run --rm --build test`
