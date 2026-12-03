# KeshaKHL backend

## Run on your VPS
1. Install Docker Engine and Docker Compose plugin.
2. Copy `.env.example` to `.env`.
3. Set `ADMIN_TOKEN` to a long random secret. Never commit the real value.
4. Run `docker compose up -d --build`.
5. Check `http://YOUR_SERVER:8000/health`.

## API
- `GET /health` — health check.
- `GET /api/today` — matches for Asia/Yekaterinburg date.
- `GET /api/matches` — stored schedule.
- `GET /api/prediction/latest` — latest reviewed daily pick, or `empty: true`.
- `GET /api/predictions` — prediction history.
- `GET /api/stats` — settled record, ROI and Brier score where enough data exists.
- `POST /api/refresh` — fetch and store KHL Webcaster schedule; requires header `X-Admin-Token`.
- `POST /api/admin/matches`, `/odds`, `/evidence`, `/predictions`, `/results/{match_id}` — protected write endpoints.

## Important limits
The public KHL Webcaster feed supplies schedule/game data. It does not supply a complete live Winline prematch odds board, reliable injury reporting or guaranteed starting goalies. Those are not fabricated. A licensed odds feed or verified bookmaker integration must be configured, and injury/lineup evidence must be corroborated before the engine can publish an automated bet. The current backend intentionally accepts reviewed odds/evidence and refuses predictions with odds outside >1.58 and <=5.00 or non-positive EV.

The current result endpoint records explicit final outcomes; do not mark a pick won merely because the match ended. Use the actual market settlement.
