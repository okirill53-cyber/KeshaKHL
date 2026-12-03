# KeshaKHL public data

This site is a static, read-only data endpoint hosted by GitHub Pages.

- `/api/today.json` — today's KHL matches (Asia/Yekaterinburg).
- `/api/matches.json` — collected schedule.
- `/api/prediction-latest.json` — latest published pick; empty until a verified pick exists.
- `/api/stats.json` — recorded prediction statistics.

The scheduled GitHub Actions workflow refreshes the schedule every three hours. GitHub Pages is not a persistent server and does not provide a writable database or protected API endpoints. No bookmaker odds, injuries, confirmed goalies, or AI-generated prediction are claimed to be connected by this static deployment.
