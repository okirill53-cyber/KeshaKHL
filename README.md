# KeshaKHL — Android app

Native Android client for the KHL forecast backend.

## Build
GitHub Actions builds a debug APK on every push to main and on manual workflow dispatch. Download it from the workflow run's Artifacts section.

## Backend requirement
This APK is a client shell. It does not independently collect KHL data or generate predictions. A backend must provide:
- GET /api/today
- GET /api/prediction/latest
- POST /api/refresh

Do not put AI provider keys in the APK.
