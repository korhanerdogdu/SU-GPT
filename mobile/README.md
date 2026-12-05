# adviSU mobile

Flutter client for the adviSU API. The web app in `frontend/` is unchanged and remains the
primary surface; this app talks to the same FastAPI endpoints and adds no server code.

## Run

```bash
flutter pub get
flutter run --dart-define=API_URL=http://127.0.0.1:8000
```

- iOS simulator reaches the host at `127.0.0.1`. Android emulator: use `http://10.0.2.2:8000`.
- The server address can also be changed on the sign-in screen.
- A physical device needs the machine's LAN address and that origin allowed by the API.

## Screens

Sign-in · Chat (starters, history, usage allowance, structured answers) · Schedule (asks the
deterministic planner, CRN copy) · Courses (search, add, remove, GPA) · Profile (curriculum,
degree audit, theme, language, sign-out).

## Rules

- Academic numbers are displayed exactly as the API returns them; the app only derives progress
  fractions for bars.
- Brand tokens mirror `frontend/src/index.css` (`lib/theme.dart`, see `docs/brand.md`).
- Interface strings live in `lib/l10n.dart`; Turkish and English keys must stay symmetric.

## Verify

```bash
flutter analyze
flutter test
```
