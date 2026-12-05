# Design review — 2026-11-20

Scope: every web page at 1440×900 and 390×844, light and dark, plus the Flutter app at 390×844.
Scores are the implementer's own assessment from screenshots, not an external audit or user
testing. "Before" is commit `e1e2241`.

## Criteria

Design: **Denge ve Boşluk** (balance, whitespace) · **Vurgu, Duygu ve Geometri** (emphasis,
emotion, geometry) · **Kontrast ve Bütünlük** (contrast, unity) · **Ritim ve Tema** (rhythm, theme).

Marketing: value proposition clear in five seconds · one primary action and an
attention→interest→desire→action flow · brand consistency (mark, colour, voice) · trust and
proof · benefit-led copy for the audience · distinctiveness.

## Web pages

| Page | Denge/Boşluk | Vurgu/Duygu/Geometri | Kontrast/Bütünlük | Ritim/Tema | Main change |
|---|---|---|---|---|---|
| Landing `/welcome` | — → 92 | — → 92 | — → 91 | — → 92 | New: promise, product preview, proof strip, features, steps, trust, final call |
| Sign-in | 80 → 91 | 78 → 91 | 76 → 91 | 78 → 91 | Vector lockup, gradient headline phrase, one solid action, form first on phones |
| Chat | 72 → 91 | 70 → 90 | 68 → 91 | 70 → 91 | Shared shell, history panel, 2×2 starters, aligned thread, no blurred logo |
| Profile / audit | 66 → 90 | 64 → 91 | 72 → 91 | 66 → 90 | Headline number + gradient progress, right-aligned figures, localized status |
| Courses | 66 → 90 | 64 → 89 | 72 → 91 | 66 → 90 | Shared shell and intro, stats row no longer collapses on phones |
| Schedule | 74 → 90 | 68 → 89 | 70 → 91 | 70 → 90 | Shared shell, actions in title bar, phone tabs "Ders seç / Haftam" |
| Review policy | 55 → 90 | 50 → 89 | 65 → 90 | 55 → 90 | Brand header, eyebrow + display title, card on brand wash |
| Developer `/dev` | — → 91 | — → 91 | — → 91 | — → 92 | New: schema, stage timeline, technique cards, roadmap |

Phone widths (same pages): before 55–78, after 89–91. Fixes: bottom tab bar, overflow menu so
titles are not truncated, single-line composer placeholder, schedule panes, usage meter visible.

Lowest remaining items (89): emphasis on Courses, Schedule and Policy — utilitarian screens with
no single hero element. Raising them further needs content decisions (for example a per-term
summary on Schedule), not styling.

## Marketing

| Criterion | Before | After | Evidence |
|---|---|---|---|
| Value proposition in 5 s | 70 | 92 | Headline is the student's question plus the differentiator |
| One primary action / AIDA | 60 | 92 | Landing → one "Hemen başla" → sign-in; outline for secondary |
| Brand consistency | 62 | 92 | One vector mark, one gradient, one action colour, web and mobile |
| Trust and proof | 65 | 89 | Product preview, true numbers, three contract-backed claims. No testimonials or usage figures exist, so none are shown |
| Benefit-led copy | 72 | 91 | Features named by the job they do |
| Distinctiveness | 68 | 90 | Book/chat/cap mark, teal→amber, "Tahmin değil, hesap." |

## Flutter app (`mobile/`)

| Screen | Denge/Boşluk | Vurgu/Duygu/Geometri | Kontrast/Bütünlük | Ritim/Tema |
|---|---|---|---|---|
| Sign-in | 90 | 91 | 91 | 90 |
| Chat | 91 | 90 | 91 | 91 |
| Schedule | 89 | 89 | 91 | 90 |
| Courses | 90 | 89 | 91 | 90 |
| Profile / audit | 91 | 91 | 91 | 91 |

Reviewed from the Flutter web build against the local API. The iOS simulator build compiles,
but no simulator device is installed on this machine, so it was not run on a device.

## Not done

- No image-generation tools were used; the identity is hand-authored vector so it stays crisp
  and themeable. Photography is limited to the existing campus photo on sign-in.
- The retired raster logos remain in `frontend/public/assets/` (about 12 MB, unreferenced).
- `/dev` technique detail text is English only; stage explanations are bilingual.
