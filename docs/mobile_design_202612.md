# adviSU mobile redesign (December 2026)

Scope: the Flutter client in `mobile/` only. The backend contract (`mobile/lib/api.dart`
endpoints, request fields and response parsing) is unchanged; the one addition is that chat now
reads the existing `/ask/stream` NDJSON endpoint, which returns the same answer contract as
`/ask/`. The values come from `frontend/src/design/tokens.json`, and the rules follow
`docs/design_system.md` (§10, "Notes for the Flutter port").

## 1. What changed

| Area | Before | After |
|---|---|---|
| Tokens | Hand-copied hex values in `lib/theme.dart` (older teal→amber palette) | `lib/design/tokens.dart` is generated from `tokens.json` by `tool/gen_tokens.dart`. A test fails if the file drifts from the JSON |
| Theme | One `buildTheme` with ad-hoc sizes | `lib/design/theme.dart`: light and dark `ThemeData` built from the semantic roles, plus an `AdvisuTheme` extension (subtle/emphasis pairs, shell, mark colours, shadows) read with `context.advisu` / `context.colors` |
| Motion | Literal durations and `Curves.easeOut` | `AdvisuMotion` token durations and `Cubic` easings. `lib/design/motion.dart` applies the reduced-motion rule (moves become 0, fades drop to `fast`, ambient and scroll-linked motion stop) |
| Icons | Material icons | `lib/design/icons.dart` draws the web icon set from the same SVG path strings, using a small SVG path parser (`lib/design/svg_path.dart`). Same rules as the web: 24 grid, 1.75 stroke, round caps, decorative unless labelled |
| Mark | Old book mark with a teal→amber leaf | `BrandMark` (`lib/widgets/logo.dart`) uses the current web geometry and its motion states: `intro` (leaves open from the spine, cap drops in), `thinking` (pages turn, cap bobs, tassel swings), scroll lift, and on press the mark squashes to 0.9 and the cap is tossed |
| Login | Gradient wash, text form | Navy-safe brand wash and dot grid, animated lockup, framed hero illustration, two-line promise (second line in `primary-emphasis`), elevated form card with icon fields, password reveal, primary button with the `primary` shadow, a "fill demo account" shortcut, and the server address. On tablets the brand panel and the form sit side by side. On a 390×844 phone the sign-in button is above the fold (tested) |
| Chat | Request/response on `/ask/`, outlined count pill | Answers stream in token by token over `/ask/stream`. The usage meter is a ring plus `remaining/limit` (teal, amber at ≤25 %, red at 0), and its semantics state the full sentence. The empty state has the spot illustration, a greeting, four starter cards, and a note that answers follow the question's language. The assistant card shows the thinking mark while pending, then a verified chip, tables as cards (schedule rows carry the categorical colour), CRN copy, and a collapsible "Sources (n)" list. The mark in the title bar lifts with scroll speed and settles with the spring curve |
| Profile | Card list | Headline "Profil", then the curriculum form (program, entry term, year) and the settings (theme with icons, language, signed-in-as, sign-out, footer). No degree audit: as on the web, graduation status is asked in the chat ("Mezuniyete ne kaldı?"), so nothing is duplicated (HCI polish, December 2026) |
| Courses | Title + list | Page intro, a stat strip (courses · SU credits · GPA), search with a clear button, result and saved lists with mono course codes and 48 dp actions, and an empty state |
| Schedule | Card + button | Page intro, empty state, answer card with the mark and the verified chip, a primary build/rebuild button, and a "deterministic" note |
| Shell | Material `NavigationBar` with outlined icons | Navy tab bar ("night frames, day works") with the brand icons. The active tab is marked by an amber tick above the icon (`TabTickBorder`), not a pill |
| Assets | `assets/icon.png` | `assets/brand/hero-path-crop.webp` and `assets/brand/spot-chat.webp`, copied unchanged from the web and registered in `pubspec.yaml`. Shown through `PrintFrame`: a white print frame in light mode; in dark mode a `blue-100` frame with the image dimmed to 86 % (design system §9) |
| Localization | `lib/l10n.dart` | The same single catalogue. 32 symmetric keys added (TR/EN), `dailyLimit` removed, and the footer now says it is not an official Sabancı University publication. `upperFor` upper-cases by locale, so Turkish keeps the dotted İ (now used for the greeting initial only: the mono upper-case eyebrow was retired for a sentence-case `Kicker` in the December HCI polish, as on the web) |

The interface locale and the answer language are still separate. The app sends the question
exactly as typed and never adds a language parameter. The empty state and the settings say
"Answers follow the language of your question."

## 2. Token pipeline

```text
frontend/src/design/tokens.json            (platform-neutral source of truth, read-only here)
   │  dart run tool/gen_tokens.dart        (mobile/tool/gen_tokens.dart, pure Dart, no deps)
   ▼
mobile/lib/design/tokens.dart              (GENERATED, checked in)
   AdvisuPalette   raw ramps (blue50…blue950, amber, teal, ink, red, green)
   AdvisuColors    semantic roles; const light/dark instances + lerp
   AdvisuInverse   night-tile mark/type colours
   AdvisuCategorical  six course fills + conflict + on-fill (same order as web)
   AdvisuType      15 TextStyles: height = lineHeight/size, letterSpacing = tracking × size,
                   tabular figures where the token says numeric: tabular
   AdvisuSpace     s0, s0Half, s1 … s32   (4-px base)
   AdvisuRadius, AdvisuBorder, AdvisuShadows (#RRGGBBAA → Color(0xAARRGGBB), List<BoxShadow>)
   AdvisuMotion    Duration constants + Cubic easings (spring overshoot preserved)
   AdvisuLayout    breakpoints, containers, phone/tablet/desktop grid, rail/titleBar/tabBar/touchTarget
   AdvisuIconMetrics grid, live area, stroke, corner radius, sizes
   ▼
mobile/lib/design/theme.dart               ThemeData(light/dark) + AdvisuTheme extension
```

- Regenerate: `cd mobile && dart run tool/gen_tokens.dart`. Check only: `--check` exits 1 if the
  file is stale.
- Guard: `test/design_test.dart` regenerates the file in memory and compares it byte for byte
  with the checked-in copy, so a token change in the web PR fails mobile CI until the file is
  regenerated.
- Font families are generated with their fallbacks. No font files are bundled (as in
  `docs/brand.md`), so phones use the platform face at the token size, weight and tracking.

## 3. Principle-by-principle self-assessment

Scores are my own judgement (1–10) after reviewing the generated screenshots in §5. They are not
a user study.

| Principle | Score | Evidence | What keeps it from 10 |
|---|---|---|---|
| Balance | 8 | Working screens are left-aligned on one column capped at the 680 prose width. Greeting/empty states are centred and symmetric. The tablet login splits brand and form | Tablet layouts beyond login only cap the width; they don't use the extra columns |
| Whitespace | 8 | All layout gaps are token steps (8/16/24/32). Cards use 20-px padding, sections 24–32 px, page margin 16 (phone) / 24 (tablet) from the grid tokens | Chat answer cards stay dense to keep long answers readable on 360-px phones |
| Emphasis | 8 | One filled primary per region (sign-in, send, build, save). The audit number is the only `numeral-xl` on its screen. Amber appears only as the active-tab tick, eyebrow squares, the cap and warning states | The usage ring and the verified chip both pull the eye in the chat header |
| Emotion | 7 | Commissioned illustrations, a mark that opens like a book and tosses its cap, second-person copy ("Merhaba, Student") | No bundled display face; Bricolage Grotesque is only used where the platform has it, which weakens the voice |
| Geometry | 8 | Radius hierarchy control 12 → card 20 → sheet 28 → hero 36, with nested radii shrinking by the padding. Icons on the 24-unit grid with 2.5 corners. The mark is drawn from the exact web SVG paths | Some component insets use the "inside components only" 2-px steps (10, 14) |
| Contrast | 8 | Every text pair is ≥ 4.5:1 in both themes (tested numerically, table below). Flutter's `textContrastGuideline` passes on login and chat (light and dark). Primary in dark (3.25:1) and teal in light (3.7:1) are used only for graphics or fills, never text | Input borders (`border-strong`, 1.7:1) don't meet the 3:1 non-text minimum by themselves. Fields are identified by visible labels and the fill, but a stricter border token would be better |
| Unity | 9 | One token source with the web. The same mark, icon set, illustrations, eyebrow → headline → lede rhythm, four destinations in the same order, and the same usage-meter thresholds | Some web components (utility capsule, help) have no mobile counterpart yet |
| Hierarchy | 8 | `PageIntro` (overline with amber square → `headline` → `body` lede) on every tab. Cards have a mono section eyebrow (both replaced by the sentence-case `Kicker` in the December HCI polish). Headers are marked as `Semantics(header: true)` | The chat thread relies on card vs bubble contrast, with no time grouping |
| Rhythm | 8 | Spacing only from `AdvisuSpace`. A test checks that every layout step is a multiple of 4. Type uses the token line heights (24-px body baseline) | Line heights of mixed styles (data 20 vs body 24) in one row are not baseline-aligned |
| Theme | 8 | Light and dark are generated from the same roles. Dark uses its own shadows, a brightened mark, a dimmed print frame and emphasis colours for text. Theme switching interpolates through `AdvisuColors.lerp` | No high-contrast variant; the system "increase contrast" setting is not read |

Measured contrast for the main pairs (WCAG 2.x; the test asserts ≥ 4.5 for text):

| Pair | Light | Dark |
|---|---|---|
| foreground / background | 16.27 | 16.98 |
| foreground-muted / surface | 7.11 | 8.67 |
| foreground-muted / surface-sunken | 6.20 | 7.84 |
| on-primary / primary (buttons, user bubble) | 8.65 | 5.38 |
| primary-emphasis / background (links, selected tab text on light surfaces) | 8.05 | 9.52 |
| primary-emphasis / primary-subtle | 7.87 | 7.92 |
| secondary-emphasis / secondary-subtle (verified chip) | 6.98 | 8.67 |
| accent-emphasis / accent-subtle (in-progress chip) | 5.83 | 10.05 |
| danger-emphasis / surface | 5.46 | 8.30 |
| on-shell / shell (tab bar, selected) | 17.41 | 19.60 |
| on-shell-muted / shell (tab bar, unselected) | 7.88 | 8.87 |
| white on categorical schedule fills | 5.99–7.18 | same |

## 4. Accessibility and motion

- **Tap targets:** buttons, icon buttons, segmented buttons, the usage meter, the sources toggle
  and list rows are at least 48 dp (Material's minimum; the shared 44 token is the iOS/web
  minimum). `androidTapTargetGuideline` and `labeledTapTargetGuideline` pass on login and chat.
- **Semantics:** the lockup is one node, "adviSU — Sabancı University academic advisor".
  Illustrations and decorative icons are excluded. The usage meter exposes label + value
  ("Daily question allowance", "199 of 200 questions left today"). Progress bars expose a
  percentage. Errors are live regions. The sources toggle reports its expanded state. Icon-only
  buttons have tooltips.
- **Text scaling:** every screen is exercised at 1.3× on a 360×740 phone in light and dark
  (login, chat with an answer, schedule with a result, courses, profile, then a locale switch),
  with no overflow.
- **Reduced motion:** with `MediaQuery.disableAnimations` the mark is drawn at rest (a test
  checks that no animation is scheduled after the first frame). Scroll lift, thinking loops and
  the press toss are off. Bar, ring and scroll animations take zero time. Cross-fades keep the
  150 ms `fast` fade.
- **Dark mode:** follows the system by default; Settings offers System / Light / Dark.

## 5. Screenshots

Rendered by `test/screenshots/screenshots_test.dart` (opt-in; 390×844 logical px at 2×, Roboto
from the Flutter SDK standing in for the platform face, fake backend data). They live in
`mobile/test/screenshots/goldens/`:

| Screen | Light | Dark |
|---|---|---|
| Sign-in | ![](../mobile/test/screenshots/goldens/01_login_light.png) | ![](../mobile/test/screenshots/goldens/01_login_dark.png) |
| Chat, empty | ![](../mobile/test/screenshots/goldens/02_chat_empty_light.png) | ![](../mobile/test/screenshots/goldens/02_chat_empty_dark.png) |
| Chat, answer + sources | ![](../mobile/test/screenshots/goldens/03_chat_answer_light.png) | ![](../mobile/test/screenshots/goldens/03_chat_answer_dark.png) |
| Schedule | ![](../mobile/test/screenshots/goldens/04_schedule_light.png) | ![](../mobile/test/screenshots/goldens/04_schedule_dark.png) |
| Courses | ![](../mobile/test/screenshots/goldens/05_courses_light.png) | ![](../mobile/test/screenshots/goldens/05_courses_dark.png) |
| Profile | ![](../mobile/test/screenshots/goldens/06_profile_light.png) | ![](../mobile/test/screenshots/goldens/06_profile_dark.png) |

Regenerate: `cd mobile && ADVISU_SCREENSHOTS=1 FLUTTER_ROOT=<sdk> flutter test test/screenshots --update-goldens`.
They are documentation, not regression goldens: they are skipped in the normal test run because
the pixels depend on local fonts.

## 6. Verification (this change)

| Gate | Result |
|---|---|
| `flutter analyze` | No issues found |
| `flutter test` | 67 passed, 12 skipped (the opt-in screenshot tests). Before the change there were 16 tests |
| `flutter build web --release` | Built `build/web` (Wasm dry run succeeded) |
| `flutter build ios --no-codesign --release` | Built `build/ios/iphoneos/Runner.app` (18.0 MB), unsigned |

New tests: the token file stays in sync with the JSON; generated values; the 4-pt grid; 28
contrast pairs plus categorical and non-text checks; the theme mapping and 48-dp button minimums;
the SVG parser (absolute, relative, arc, compact numbers); every icon within the grid;
icon semantics; the login branding, above-the-fold button, password toggle, locale switch, and
intro animation settling and being skipped under reduced motion; the chat empty state
(illustration, starters, usage meter semantics); streamed answers with the verified chip, CRN
copy and sources; the 429 message; usage-meter levels and the hidden exempt meter; 1.3× text in
light and dark; Flutter's tap-target, labelled-target and text-contrast guidelines; and
Turkish-aware upper-casing.

## 7. Known limitations and future work

- **Fonts:** Bricolage Grotesque, Inter and IBM Plex Mono are not bundled (no TTFs in the repo;
  `docs/brand.md` chose platform fonts). Bundling the OFL fonts would close most of the gap in
  "emotion". It is a licence/asset decision for a human.
- **Input border contrast:** `border-strong` is 1.7:1 against the surface. Proposing a stronger
  `input` token belongs in `tokens.json`, which is owned by the web side.
- **Streaming on Flutter web:** `package:http`'s browser client buffers the response, so on the
  web build the answer appears at once. iOS and Android stream token by token.
- **Ambient `breathe`:** the idle cap float from the web is deliberately not used on mobile. A
  continuous animation on the sign-in form costs battery and repaints for no state information.
  The intro, thinking, scroll and press states are implemented.
- **Tablet layouts:** only sign-in has a two-column layout. Other tabs cap at the prose width; a
  navigation rail at ≥ 1024 px (token `rail` 88) is future work.
- **Native launch screens and app icon:** regenerated on 2026-12-06 from the brand tile
  (`frontend/public/brand/advisu-icon-1024.png`) by `mobile/tool/gen_icons.py`: opaque full-bleed
  iOS AppIcon set, Android legacy and adaptive icons (night background, mark inside the 66 dp
  safe circle), and night launch screens with the centred tile on both platforms. The resource
  files are validated as XML; they have not been seen on a device or through a native build.
- **Screen readers:** semantics are unit-tested, but nobody has done a manual VoiceOver/TalkBack
  pass. That needs a human on a device.
- **iOS signing / device runs:** builds here are unsigned. Running on a physical iPhone needs a
  development team and a provisioning profile in Xcode (a human step).

## 8. Chat onboarding (parity with the web)

A student whose profile has no program or entry term sees a guided conversation instead of the
chat empty state (`mobile/lib/widgets/onboarding.dart`, mirroring
`frontend/src/components/chat/Onboarding.tsx`). It is deterministic UI over existing endpoints:
no model call and nothing counted against the daily allowance (tests assert that no `/ask`
request is made and usage is read once).

1. "Hangi programdasın?" with the programs from `GET /curricula/` (student-facing names, the same
   table as the web) plus "Programım listede yok".
2. Entry terms of that program, newest first ("Güz 2024-2025"), saved with
   `PUT /users/{u}/profile` (program, degree code, curriculum term; the academic year is left
   untouched).
3. Optional transcript: `POST /users/{u}/transcript` (multipart `file`, `application/pdf`), or
   "Şimdilik geç".
4. A closing turn with three starter questions that send through the normal chat path.

A subtle three-segment progress bar shows "Adım n/3". "Sonra yaparım" shows the regular empty
state, and sending any typed question ends onboarding. Options sit in a two-column grid, and an
odd last option spans the full row. Turns rise in over `slow`; under reduced motion they only
fade for `fast`. Options are at least 48 dp tall, labelled buttons. The header wraps instead of
overflowing at 1.3× text. Copy lives in `mobile/lib/l10n.dart` (`onboarding*`, `programName.*`,
`season*`), symmetric in TR and EN. After a save or an upload, `AppState.academicDataChanged()`
makes the Profile and Courses tabs reload.

**New dependency: `file_picker` (^13.4.1).** The app had no document picker. The system picker
is the only way for a phone user to choose the PDF transcript they downloaded from SUIS, and
writing platform channels for iOS `UIDocumentPicker` and Android SAF ourselves would be more
code to maintain than this federated, widely used plugin. Its iOS implementation needs iOS 14 or
later; the app targets 15. It is used only behind `PdfPicker` (`mobile/lib/pdf_picker.dart`,
restricted to `.pdf`), which tests replace with a fake. `http_parser` moved from a transitive to
a direct dependency to set the part's `application/pdf` content type, which the server checks.

Differences from the web: program options stack the code badge above the name, so long Turkish
names wrap in a phone-width column. On phones (< 640 px) options are not indented to the bubble
text. After a failed upload, the copy points to adding courses on the Courses page, because the
mobile Courses page has no transcript upload.

Limitations: the native picker was not exercised on a device or simulator (no device runs here),
so the iOS/Android plugin build and the picker UI are unverified. `07_onboarding_*.png` is
rendered by the opt-in screenshot test but not committed: the one allowed run happened before a
badge-width fix, so regenerate it with the command in §5 (`--plain-name "chat onboarding"`).
