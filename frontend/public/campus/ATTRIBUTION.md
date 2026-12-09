# Campus photo attribution

The campus photos in this folder come from Wikimedia Commons
(<https://commons.wikimedia.org/wiki/Category:Sabanc%C4%B1_University>). Each is shown on the
landing and sign-in pages with its author, licence and a link to its Commons page
(`frontend/src/components/brand/CampusPhoto.tsx`, `CAMPUS_CREDITS`).

| File | Commons title | Author | Licence | Taken |
|---|---|---|---|---|
| `campus-1*.{jpg,webp}` | [Sabancı Üniversitesi Giriş.jpg](https://commons.wikimedia.org/wiki/File:Sabanc%C4%B1_%C3%9Cniversitesi_Giri%C5%9F.jpg) | [Kadı](https://commons.wikimedia.org/wiki/User:Kad%C4%B1) (own work) | [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) | 2022-12-16 |
| `campus-2*.{jpg,webp}` | [Yurtlardan göl manzarası.jpg](https://commons.wikimedia.org/wiki/File:Yurtlardan_g%C3%B6l_manzaras%C4%B1.jpg) | Retropandy (own work) | [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) | 2016-07-18 |
| `campus-3*.{jpg,webp}` | [SabanciUniversity DormView.jpg](https://commons.wikimedia.org/wiki/File:SabanciUniversity_DormView.jpg) | [Cerian](https://commons.wikimedia.org/wiki/User:Cerian) (own work) | [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/) | 2012-03-25 |

Licence, author and the attribution requirement were read from the Commons API (`imageinfo`,
`extmetadata`: `LicenseShortName`, `Artist`, `AttributionRequired=true`) on 2026-12-08. The
downloaded originals matched the Commons SHA-1 values:

- campus-1: `c8873af0137c0d7d002f79c77dab7713d5873069`
- campus-2: `a92a0363cbeb8947d3d1bf6b2d5f7ba4c390dfda`
- campus-3: `c49e1c934f5e87125e9134ea1666e02dee295286`

Changes: technical only. Each original was converted to sRGB, resized to 1200 px and 600 px
tall (`campus-N` and `campus-N-800`), re-encoded as JPEG (quality 80) and WebP (quality 76), and
stripped of EXIF/GPS metadata. No cropping, retouching or compositing; the pages crop to their
frame with CSS `object-fit: cover`. These files remain under the same CC BY-SA licence as their
originals.

Sabancı Üniversitesi'nin resmî bir hizmeti değildir. The photos do not imply endorsement by the
university or by the photographers.
