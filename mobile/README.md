# adviSU mobile

Flutter client for the adviSU API. The web app in `frontend/` is the primary surface; this app
talks to the same FastAPI endpoints and adds no server code.

## Run

```bash
flutter pub get
flutter run --dart-define=API_URL=http://127.0.0.1:8000
```

- iOS simulator reaches the host at `127.0.0.1`. Android emulator: use `http://10.0.2.2:8000`.
- The server address can also be changed on the sign-in screen.
- A physical device needs the machine's LAN address and that origin allowed by the API.

## Screens

Sign-in (animated mark, hero illustration, demo fill) · Chat (streamed answers over
`/ask/stream`, starters, history, daily-allowance ring, verified badge, CRN copy, sources) ·
Schedule (asks the deterministic planner) · Courses (search, add, remove, GPA) · Profile
(curriculum, degree audit, theme, language, sign-out).

## Design system

- **Tokens** come from `frontend/src/design/tokens.json` (read-only here). Regenerate the Dart
  layer after a token change:

  ```bash
  dart run tool/gen_tokens.dart          # writes lib/design/tokens.dart
  dart run tool/gen_tokens.dart --check  # exits 1 if the checked-in file is stale
  ```

  `test/design_test.dart` fails if `lib/design/tokens.dart` drifts from the JSON.
- `lib/design/theme.dart` builds light and dark `ThemeData` plus the `AdvisuTheme` extension
  (`context.advisu`, `context.colors`); `lib/design/motion.dart` applies the reduced-motion rule.
- `lib/design/icons.dart` is the web icon set, drawn from the same SVG path strings
  (`lib/design/svg_path.dart`); `lib/widgets/logo.dart` is the mark with its motion states.
- Brand illustrations live in `assets/brand/` (see `assets/README.md`).
- Rules and the per-principle review: `docs/mobile_design_202612.md` and `docs/design_system.md`.

## Rules

- Academic numbers are displayed exactly as the API returns them; the app only derives progress
  fractions for bars.
- Interface strings live in `lib/l10n.dart`; Turkish and English keys must stay symmetric. The
  interface locale never changes the answer language (the server answers in the question's).
- No hard-coded colours, sizes or durations in screens: use the token classes.

## Verify

```bash
flutter analyze
flutter test
flutter build web --release
# Documentation screenshots (opt-in; uses Roboto from the Flutter SDK):
ADVISU_SCREENSHOTS=1 FLUTTER_ROOT=$(dirname $(dirname $(which flutter))) \
  flutter test test/screenshots --update-goldens
```
