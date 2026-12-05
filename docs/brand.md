# adviSU brand system

One source for web (`frontend/`) and mobile (`mobile/`). Tokens live in
`frontend/src/index.css` and `mobile/lib/theme.dart`; change both together.

## Mark and wordmark

- **Mark:** an open book. The left leaf carries the teal→amber gradient, the right leaf is the
  brand ink; the tail under the left leaf turns the book into a chat bubble; the cap is the
  outcome. Vector only: `frontend/src/components/brand/Logo.tsx` (`LogoMark`), the same geometry
  in `mobile/lib/widgets/logo.dart`, and the static tile `frontend/public/brand/advisu-mark.svg`
  (favicon / app icon source; PNG exports beside it).
- **Wordmark:** `advi` in ink + `SU` in the gradient, Bricolage Grotesque 800, tracking −3.5%.
  Always written **adviSU** in running text.
- **Clear space:** at least half the mark's width on every side. **Minimum size:** 16 px mark,
  20 px lockup height.
- **Do not:** add glows or drop shadows, recolour the leaves, stretch, place on a busy photo
  without the navy tile, or use the retired raster logos in `frontend/public/assets/`.

## Colour

| Token | Light | Dark | Use |
|---|---|---|---|
| Ink | `#0F2242` | `#F1F5FA` | Text, right leaf |
| Night | `#081A33` | — | Icon tile, final call-to-action band |
| Primary (Sabancı blue) | `#004B93` | `#0E66DC` | The one action colour: buttons, links, active state |
| Teal | `#27A7A0` | `#4CC3BC` | Gradient start, "verified" |
| Amber | `#F6A823` | `#FBB53D` | Gradient end, emphasis numerals |
| Canvas | `#F5F8FC` | `#07101F` | Page background |

Rules: one solid primary button per view. The gradient is for the wordmark, one headline phrase,
progress fills and step numerals — never for body text or large surfaces. Status colours
(success / warning / destructive) are semantic only.

## Type

- Display: **Bricolage Grotesque** 600–800 for h1/h2 and numerals, tight tracking.
- Text: **Inter** 400–600. Data and eyebrows: **IBM Plex Mono**, uppercase eyebrows at 0.18em.
- Mobile uses the platform font at the same weights (no runtime font download).

## Layout

- 8 px spacing grid; cards 16–18 px radius, controls 12–14 px, pills fully round.
- Every signed-in page sits in `AppShell`: navigation rail (desktop) or bottom tab bar (phone),
  one title bar, the same four destinations in the same order on web and mobile.
- Page rhythm: eyebrow → display headline → one-sentence lede → content (`PageIntro`).

## Voice and marketing

- Promise: **"Mezuniyete ne kaldı? Birlikte bakalım."** / "How far to graduation? Let's take a
  look." Lead with the student's question, then answer it like a person would. No forced
  antithesis, no overclaiming ("kesin", "hatasız").
- Second person, short sentences, no hype. Every claim must be something the product contract
  enforces, said in a student's words: official curriculum, your own course history, says so when
  it is unsure, private chats stay private.
- Student-facing surfaces never explain the machinery (AI vs. code vs. documents, pipelines,
  benchmark numbers). That belongs on `/dev`, which is reachable by URL for administrators only.
- Fallibility is stated calmly and visibly: "adviSU hata yapabilir. Önemli kararlardan önce
  akademik danışmanınla teyit et." under every chat composer and once on the landing page.
- Lists and grids never leave a single item alone in the last row: use equal cells (three across,
  stacking evenly), or let an odd last item span the row.
- Numbers only when true and checkable (programs, curriculum years). No invented testimonials,
  user counts or ratings.
- One primary call to action per screen ("Hemen başla" → sign-in); secondary actions are outline.
- Always state that this is a course project, not an official Sabancı University publication.
