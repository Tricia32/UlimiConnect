# Ulimi Connect — Brand Identity & Logo Guidelines

## 1. The Mark: U·C Bridge

The Ulimi Connect mark interlocks a geometric **U** (*Ulimi*, agriculture) and **C** (*Connect*, direct market access) into a single continuous link, with the rising inner post forming a concentric seed inside the C. It replaces the legacy AgroChain branding with a clean, scalable identifier built to work from 16 px favicons and entry-level Android launcher tiles to print receipts and field signage.

## 2. Master Files

All SVG masters in `branding/svg/` use pure outlined vector paths (no live `<text>`, no rasters, no filters) so they render identically across every platform and print tool.

| Variant | SVG Master | Use when |
|---|---|---|
| Symbol (colour) | `svg/ulimi-connect-symbol-color.svg` | Light / white backgrounds |
| Symbol (on dark) | `svg/ulimi-connect-symbol-on-dark.svg` | Forest green `#1B6B2A` or dark surfaces |
| Symbol (black / white / mono) | `svg/ulimi-connect-symbol-{black,white,mono-green}.svg` | Receipts, farmer ID cards, single-colour print |
| Symbol (small-size cut) | `svg/ulimi-connect-symbol-small.svg` | 16–32 px favicons & tiny badges (widened 19-unit gap) |
| App tile (rounded) | `svg/ulimi-connect-app-tile-rounded.svg` | Android launcher, marketing, store badges |
| App tile (full-bleed square) | `svg/ulimi-connect-app-tile-square.svg` | iOS AppIcon (Apple applies corner mask) |
| App tile (maskable) | `svg/ulimi-connect-app-tile-maskable.svg` | Android adaptive icons / PWA maskable safe zone |
| Horizontal lockup | `svg/ulimi-connect-horizontal-{color,on-dark,black,white}.svg` | Headers, web navbars, documents, README |
| Stacked lockup | `svg/ulimi-connect-stacked-{color,on-dark}.svg` | Splash screens, posters, square cards |

High-resolution PNG exports are stored in `branding/png/`.

## 3. Colour Palette

Aligned directly with `AgroColors` in `mobile/ulimi_connect/lib/core/theme.dart`:

| Swatch | Name | HEX | RGB | Usage |
|---|---|---|---|---|
| Primary | Forest Green | `#1B6B2A` | `27, 107, 42` | U symbol on light, primary app tile fill, primary UI |
| Deep | Deep Canopy | `#145520` | `20, 85, 32` | Dark green containers & pressed states |
| Accent (Light BG) | Harvest Gold | `#D4A017` | `212, 160, 23` | C symbol on white/light backgrounds |
| Accent (Dark BG) | Bright Harvest Gold | `#E8B930` | `232, 185, 48` | C symbol on `#1B6B2A` tiles & dark backgrounds |
| Neutral | Charcoal Ink | `#161E18` | `22, 30, 24` | `ULIMI` wordmark on light backgrounds |
| Surface | Pure White | `#FFFFFF` | `255, 255, 255` | U symbol & `ULIMI` on dark green backgrounds |

## 4. Clear Space & Minimum Size

- **Clear space:** Maintain a minimum clear margin equal to **1× stroke width** (`34` units on the 256-unit canvas, ≈ 13% of symbol height) around all sides of the mark or lockup.
- **Minimum sizes:**
  - Symbol / App tile: **16 px** digital (use `small` cut below 32 px), **8 mm** print.
  - Horizontal lockup: **120 px** wide digital, **28 mm** print.
  - Stacked lockup: **80 px** wide digital, **20 mm** print.

## 5. Approved Usage & Misuse

- **Do** use the `on-dark` variant (white U + `#E8B930` gold C) whenever placing the mark on `#1B6B2A` Forest Green or darker backgrounds.
- **Do** use the `white` variant (optically thinned for irradiation) on solid dark photography or single-colour dark print.
- **Do not** stretch, skew, rotate, add drop shadows, outline strokes, or re-colour the U and C outside the approved palette.
- **Do not** place the dark-green `symbol-color` directly on `#1B6B2A` green backgrounds.

## 6. Legal Note

Run an independent trademark search in Zambia (PACRA) and target app stores before public commercial launch.
