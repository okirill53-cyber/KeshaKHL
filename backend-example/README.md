# Backend API contract

- GET /api/today -> {"matches":[{"name":"Team A — Team B"}]}
- GET /api/prediction/latest -> prediction JSON, or {"empty":true}
- POST /api/refresh -> starts or requests the daily pipeline

This is only an API contract. It does not scrape KHL or bookmaker sites and does not generate predictions. Build and connect a backend before expecting live forecasts. Keep API keys on the server.
