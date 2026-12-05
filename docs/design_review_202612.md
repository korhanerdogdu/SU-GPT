# Design review — December 2026 redesign

Scope: every web route at 1440×900 and 390×844, light and dark (Turkish), plus the landing and
sign-in pages in English. Before = working tree at `e1e2241` (the November redesign). After =
this redesign. Scores are the implementer's own assessment from the screenshots below, against
the explicit rubric in §1 — not user testing or an external audit.

Companion documents: `docs/design_system.md` (tokens, type, grid, icons, motion, logo usage) and
`frontend/src/design/tokens.json` (the values).

## 1. Rubric

Each principle is scored 0–100 with these anchors:

| Band | Meaning |
|---|---|
| 95–100 | Exemplary: deliberate in every region, nothing to remove or add |
| 90–94 | Strong: deliberate, consistent; only nit-level issues |
| 80–89 | Good: one visible weakness a careful reviewer would name |
| 70–79 | Functional but generic, or inconsistent with the rest of the product |
| < 70 | Broken, unbalanced or confusing |

| Principle | What is checked |
|---|---|
| **Balance** | Visual weight distributed across the grid; no empty quadrant or crowded corner |
| **Whitespace** | Consistent 8 px rhythm; breathing room scales with importance; no dead zones |
| **Emphasis** | Exactly one focal point per view; the primary action is unmistakable |
| **Emotion** | The page feels like adviSU (calm confidence, warmth from amber, the living mark) rather than a template |
| **Geometry** | Radii, strokes, icon grid and alignment follow one system; nested radii are coherent |
| **Contrast** | WCAG AA text contrast (tested), clear figure/ground, visible focus |
| **Unity** | Same shell, same components, same voice across routes and themes |
| **Hierarchy** | Eyebrow → title → body → data is legible at a glance; numbers read as numbers |
| **Rhythm** | Repetition of section patterns, spacing and stagger; scrolling has a beat |
| **Theme** | Light and dark are both designed (not inverted); brand colours keep their roles in both |

## 2. Scores

`Bal · Wsp · Emp · Emo · Geo · Con · Uni · Hie · Rhy · The` — before → after. "Before" scores are
re-assessed against this stricter rubric, so they are lower than the November review's numbers.

| Page | Bal | Wsp | Emp | Emo | Geo | Con | Uni | Hie | Rhy | The | Mean |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Landing `/welcome` | 84→93 | 82→92 | 80→94 | 72→93 | 80→92 | 86→93 | 78→93 | 84→94 | 80→92 | 78→93 | 80→**93** |
| Sign-in `/login` | 84→92 | 84→93 | 84→92 | 70→91 | 80→92 | 86→94 | 78→93 | 84→93 | 80→91 | 78→93 | 81→**92** |
| Chat, empty | 80→92 | 78→93 | 76→93 | 66→92 | 78→91 | 84→93 | 76→93 | 78→93 | 76→91 | 74→93 | 77→**92** |
| Chat, conversation | 82→90 | 82→91 | 78→90 | 68→87 | 80→91 | 86→93 | 78→92 | 80→90 | 80→90 | 78→91 | 79→**91** |
| Profile / audit | 72→92 | 70→92 | 72→91 | 62→88 | 78→92 | 84→93 | 76→93 | 76→92 | 74→91 | 74→92 | 74→**92** |
| Courses | 76→90 | 74→90 | 72→90 | 62→87 | 78→91 | 84→93 | 76→93 | 76→91 | 74→90 | 74→91 | 75→**90** |
| Schedule | 80→90 | 74→90 | 74→90 | 64→87 | 78→91 | 82→92 | 74→93 | 76→91 | 82→92 | 70→91 | 75→**91** |
| Review policy | 80→91 | 82→91 | 74→89 | 62→86 | 78→91 | 84→93 | 76→93 | 80→91 | 78→90 | 76→92 | 77→**91** |
| Developer `/dev` | 82→89 | 76→88 | 80→90 | 70→87 | 80→90 | 84→92 | 76→92 | 82→91 | 82→91 | 78→91 | 79→**90** |
| Phone shell (all routes) | 80→91 | 78→91 | 78→91 | 70→90 | 78→91 | 84→93 | 78→93 | 78→91 | 78→91 | 76→92 | 78→**91** |

### One-line justifications (after)

**Landing.** Bal 93: copy column and navy stage weigh equally; proof strip anchors the fold. ·
Wsp 92: 96–112 px section spacing, generous hero; the 100 px gap under the hero CTA rows is the one
loose area. · Emp 94: one filled "Hemen başla", swashed second headline line, everything else
quiet. · Emo 93: the mark opens, breathes, follows scroll and tosses its cap on press; amber
warmth against navy. · Geo 92: hero radius 36, card 20, control 12 used consistently; orbit chips
align to the ring. · Con 93: AA everywhere (tested); navy stage text is white/blue-200. · Uni 93:
same tokens, icons and mark as the app. · Hie 94: eyebrow → display headline → lede → CTA →
trust rows. · Rhy 92: alternating light / card / navy / light bands with a repeated
eyebrow + headline head. · The 93: dark mode has its own surfaces and brighter primary-emphasis.

**Sign-in.** Bal 92: story panel with illustration vs. quiet form panel. · Wsp 93: form on a
4 px grid, 24 px between fields. · Emp 92: one solid action; demo accounts are secondary
outlines. · Emo 91: the mark thinks while signing in; illustration gives warmth (white print on
a wash is the one slightly foreign texture). · Geo 92 · Con 94 · Uni 93 · Hie 93 · Rhy 91 · The
93: dark panel is designed, illustration dimmed on a blue-100 frame.

**Chat, empty.** Bal 92: centred stack on halo rings; history panel balances the left. · Wsp 93
· Emp 93: the composer is the hero, with focus halo. · Emo 92: spot illustration + breathing
mark badge, greeting by name. · Geo 91: the illustration plate is circular while starters are
20 px cards — intentional but the only round plate in the app. · Con 93 · Uni 93 · Hie 93 ·
Rhy 91 · The 93.

**Chat, conversation.** Bal 90 · Wsp 91 · Emp 90: user bubbles in primary, answers on cards.
· Emo 87: once the thread starts, the only brand moment is the thinking mark; a plain abstention
answer looks austere. · Geo 91 · Con 93 · Uni 92 · Hie 90 · Rhy 90 · The 91.

**Profile / audit.** Bal 92: 22 rem curriculum column vs. audit card. · Wsp 92 · Emp 91:
"Denetimi çalıştır" is the only filled action. · Emo 88: before an audit runs the page is
forms plus an empty state; the progress ring hero only appears with data. · Geo 92 · Con 93 ·
Uni 93 · Hie 92 · Rhy 91 · The 92.

**Courses.** Bal 90: metrics card balances the intro; left column ends early when empty. · Wsp
90 · Emp 90: save action fixed at the bottom of the picker. · Emo 87: utilitarian list screen,
warmth only from the empty-state chip. · Geo 91 · Con 93 · Uni 93 · Hie 91 · Rhy 90 · The 91.

**Schedule.** Bal 90 · Wsp 90 · Emp 90: empty-state card over the week grid tells the student
where to start; "CRN'leri kopyala" is the filled action. · Emo 87: categorical colours carry the
page once courses are added; empty it is a grid. · Geo 91 · Con 92 · Uni 93 · Hie 91 · Rhy 92:
hour lines and day columns give a strong beat. · The 91.

**Review policy.** Bal 91 · Wsp 91 · Emp 89: the page has no action while the feature is off,
so the notice is the focal point. · Emo 86: a policy page; warmth limited to brand header and
wash. · Geo 91 · Con 93 · Uni 93 · Hie 91 · Rhy 90 · The 92.

**Developer guide.** Bal 89: the schema is wide and dense by nature. · Wsp 88: stage cards in
the schema are tight at 1440 px. · Emp 90: summary numbers lead. · Emo 87 · Geo 90 · Con 92 ·
Uni 92 · Hie 91 · Rhy 91 · The 91.

**Phone shell.** Navy tab bar with amber active tick mirrors the desktop rail; long titles were
shortened ("Profil ve mezuniyet"), the chat title bar drops the duplicate mark below 400 px and
the usage meter shows only the number, so nothing is clipped. No route scrolls horizontally at
360 or 390 px in either language (automated check).

### Where the target is not met

Every page mean is ≥ 90, but **Emotion is below 90 on six views** (chat conversation 87,
profile 88, courses 87, schedule 87, policy 86, developer 87) and the developer guide is 88 on
whitespace and 89 on balance. These are working screens whose content is forms, lists and
grids; adding decoration to raise the score would hurt hierarchy. Raising them honestly needs
product content — a per-term summary card on Schedule, a completed-audit hero on Profile for
the demo account, richer answer cards (tables, sources) in typical conversations — not more
styling. The populated audit (progress ring, category bars) and a schedule with courses were
not captured, because that would require saving data into the shared demo account.

## 2a. Follow-up: trust copy, unified sign-in, chat onboarding (December 2026)

Student feedback on the redesign: the interface explained its machinery ("AI does this, code
does that"), the slogan "Tahmin değil, hesap." sounded forced, the hero checklist was plain and
left one item alone on its own row, and sign-up was a separate, heavier flow. Changes:

- **Copy.** Student surfaces no longer describe AI vs. code vs. documents, benchmark numbers or
  data-file paths. Trust is said in a student's words (official curriculum, your own course
  history, says so when unsure, private chats) plus one calm fallibility line — "adviSU hata
  yapabilir. Önemli kararlardan önce akademik danışmanınla teyit et." — under every chat composer
  and once on the landing page. `/dev` keeps the technical content and stays admin-only in
  navigation.
- **Hero.** "Mezuniyete ne kaldı? **Birlikte bakalım.**" / "How far to graduation? **Let's take a
  look.**" The three trust items are now three equal cells (icon over label) in one bordered row
  that keeps its shape at 390 px; no orphan.
- **Sign-in.** One "continue" screen (e-mail + password, `/auth/continue`); `/signup` redirects
  to it. Demo shortcuts render only in development builds. See `docs/auth_flow.md`.
- **Onboarding.** A first sign-in with no program/entry term starts a three-step guided chat
  (program chips, entry-term chips, optional transcript) that ends with three starters. No model
  call; it uses the existing curricula, profile and transcript endpoints.
- **Orphans.** Onboarding grids span an odd last option across the row; the course-review
  aggregate grid does the same; starters are 4 (2×2) or 3 (one row of three).

Scores for the changed views (same rubric; previous after → now):

| Page | Bal | Wsp | Emp | Emo | Geo | Con | Uni | Hie | Rhy | The | Mean |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Landing `/welcome` | 93→94 | 92→93 | 94→94 | 93→93 | 92→93 | 93→93 | 93→94 | 94→94 | 92→92 | 93→93 | 93→**93** |
| Continue `/login` | 92→92 | 93→93 | 92→94 | 91→90 | 92→92 | 94→94 | 93→93 | 93→94 | 91→91 | 93→93 | 92→**93** |
| Chat, onboarding (new) | — | — | — | — | — | — | — | — | — | — | **90** |

Justifications. **Landing:** Bal 94 — the hero copy column now ends in a solid three-cell block
that matches the weight of the navy stage, instead of a ragged checklist; Wsp 93 — the loose gap
under the CTA is filled by that block; Uni 94 — the trust band and hero speak the same plain
language, and the fallibility callout uses the accent role correctly (amber fill, navy glyph).
Emotion is unchanged at 93: warmer words, but the visual moments are the same.
**Continue:** Emp 94 — one form, one filled button, and the demo block no longer competes in
production; Hie 94 — title → one-line promise → two fields → action → consent; Emo 90 (−1) — the
quieter form panel has more empty space below the consent line at 1440×900.
**Chat onboarding (Bal 91 · Wsp 90 · Emp 91 · Emo 90 · Geo 91 · Con 93 · Uni 92 · Hie 90 ·
Rhy 89 · The 91):** the chip grid is even (11 programs + "not listed" = 6×2) and the progress
segments give a clear focal line; Rhy 89 because assistant turns and chip blocks alternate in
two different widths; Hie 90 because the twelve program chips are visually equal (by design,
no program is favoured).

Screenshots (one capture run, reduced motion, `docs/screenshots/202612/after/`):
`welcome-{light,dark}-{d,m}[-full].webp`, `en/welcome-*-en[-full].webp`,
`login-{light,dark}-{d,m}.webp`, `chat-onboarding-{light,dark}-{d,m}.webp`,
`chat-onboarding-term-light-d.webp`, `chat-onboarding-transcript-light-{d,m}.webp`. The
onboarding captures use a throwaway local account that was deleted after the run (its greeting
name, "Onboarding", comes from that address). In `chat-onboarding-transcript-light-m` the
transcript choices sit just below the fold.

## 3. What changed

- **Tokens:** one `tokens.json` (palette ramps, semantic light/dark roles, inverse mark colours,
  categorical palette, type scale, spacing, radii, layered shadows, motion, layout, icon spec,
  z-index) compiled to CSS variables at build time and read by Tailwind. Contrast is unit-tested.
- **Mark:** redrawn as one vector (book leaves with a speech-bubble tail, amber cap) with brand,
  inverse and mono tones and CSS-driven states: intro, breathe, thinking, scroll-linked spread,
  press toss. App icon and favicon regenerated from the same geometry.
- **Icons:** 63 custom icons on a 24-unit grid with 1.75 stroke; `lucide-react` removed.
- **Shell:** navy rail and phone tab bar, amber active tick, skip link, utility capsule, single
  title bar; preferences and sign-out in a phone overflow menu.
- **Landing:** promise + swash, navy stage with the living mark and orbiting jobs, honest proof
  strip (11 programmes, 17 minors, 4 curriculum years, TR·EN, with source line), product preview
  labelled as example data, bento features, illustrated three-step path, measured-claims trust
  band with its limits stated, final call.
- **Sign-in:** story panel with illustration, quiet form, demo accounts that fill the form,
  thinking mark while signing in.
- **App pages:** shared kit (section headers, metrics, empty states, progress ring, bars, pills),
  custom selects, conflict-aware schedule header, timetable colours from the categorical tokens.
- **Performance:** every route is `React.lazy`; React, KaTeX and SheetJS are separate chunks
  and spreadsheet export is loaded on demand. Entry chunk: **135 kB** (43 kB gzip), down from a
  single bundle above 1 MB; the Vite large-chunk warning is gone.
- **Accessibility:** global `:focus-visible` ring, skip links, labelled icon buttons,
  `role=meter` usage, `role=progressbar` rings, `aria-pressed` toggles, reduced-motion handling
  in CSS and JS.

## 4. Screenshots

All in `docs/screenshots/202612/` as WebP. Naming: `<route>-<theme>-<d|m>[-full].webp`, where
`d` = 1440×900 desktop, `m` = 390×844 phone, `-full` = full-page capture.

- `before/` — 48 captures of the November implementation (routes: welcome, login, policy, chat,
  chat-admin, schedule, courses, profile, dev).
- `after/` — the same 48 captures of this redesign, plus `chat-convo-light-d` and
  `chat-convo-dark-m` (a streamed answer) and `en/` with the English landing page.

Key pairs:

| View | Before | After |
|---|---|---|
| Landing, light desktop | `before/welcome-light-d-full.webp` | `after/welcome-light-d-full.webp` |
| Landing, dark phone | `before/welcome-dark-m.webp` | `after/welcome-dark-m.webp` |
| Sign-in | `before/login-light-d.webp` | `after/login-light-d.webp` |
| Chat empty, dark | `before/chat-dark-d.webp` | `after/chat-dark-d.webp` |
| Profile | `before/profile-light-d.webp` | `after/profile-light-d.webp` |
| Schedule, dark | `before/schedule-dark-d.webp` | `after/schedule-dark-d.webp` |
| Courses, phone | `before/courses-light-m.webp` | `after/courses-light-m.webp` |
| Developer guide | `before/dev-dark-d.webp` | `after/dev-dark-d.webp` |

## 5. Verification

- `cd frontend && npm test` — 57 tests (shell, routing with lazy routes, landing, developer
  guide, tokens and WCAG AA pairs in both themes, icon grid/stroke/accessibility, logo states,
  usage meter).
- `cd frontend && npm run build` — TypeScript and Vite production build, no chunk warning.
- `.venv/bin/pytest -q server/tests/test_frontend_localization.py` — passing.
- Automated horizontal-overflow check on every route at 360 and 390 px, TR and EN.
