# Fantasy Baseball Helper

Works out the moves that score the most points in a Yahoo fantasy baseball league: today's best lineup, the week's best pickups, matchup odds and draft values.

Yahoo does not give third-party apps write access, so the app never changes your roster. It shows (and can alert you to) the moves, and you make them in Yahoo.

## Run it locally

```bash
# API: http://localhost:8000 (Python 3.11+)
cd backend && pip install -r requirements.txt && uvicorn app.main:app --reload

# UI: http://localhost:5173
cd frontend && npm install && npm run dev
```

In development, "Connect with Yahoo" opens a demo league. For your real league, open http://localhost:8000/auth/yahoo instead; the Yahoo app must list that server's callback URL.

Run the tests with `cd backend && python -m pytest tests`.

## Each season

1. Settings > Upload Projections: add the new hitter and pitcher CSVs.
2. Settings > Copy from Yahoo: pull in your league's point values.

## Deploy

See [docs/DEPLOY_LINODE.md](docs/DEPLOY_LINODE.md). All server settings are described in [.env.example](.env.example).
