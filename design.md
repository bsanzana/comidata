# Comidata — Design System (Claymorphism)

> **Product in one line:** A Chilean supermarket comparator that ranks foods by **real cost per gram of protein**, flags **"Falso Fit"** products, and alerts only on **real price drops** (vs. 60-day average).
> **Audience:** Gym-goers, people in a calorie deficit, and budget-conscious shoppers in Chile (CLP).
> **Primary job:** Answer in two seconds: _"Which of these gives me the most real protein per peso, and is it actually a deal?"_

---

## 1. Style Direction

Friendly, tactile, and trustworthy. The interface borrows the visual language of a **Chilean supermarket shelf price tag ("fleje")**: a bold yellow label with dark, oversized numbers that you read from a distance. That yellow tag becomes the app's single accent and its signature KPI badge. Surfaces are calm warm white so dense numbers stay readable. **Claymorphism has one meaning: "you can press this."** Only buttons, filter tiles, and active chips are inflated clay; information (product rows, metrics, alerts) stays flat and quiet. Soft matte 3D clay illustrations appear only in the hero, onboarding, and empty states, never in product lists, where real product photos live.

**Spend boldness in one place:** the yellow clay "fleje" showing `$/g prot`. Everything else supports it.

---

## 2. Color

### Strict roles (never mix)

| Role              | Meaning                                                            | Rule                                                               |
| :---------------- | :----------------------------------------------------------------- | :----------------------------------------------------------------- |
| **Yellow**        | Brand + every action + the `$/g` price tag                         | The **only** accent. Always with dark ink text/icons, never white. |
| **Green**         | Positive outcome: good `$/g`, high protein efficiency, "Baja real" | Status only. Not used for primary buttons.                         |
| **Red**           | Warning: "Falso Fit", inflated discounts, expensive `$/g`          | Status only. Never a button or a fill behind large areas.          |
| **Warm neutrals** | Everything else                                                    | One warm grey family only (no cool/blue greys).                    |

No orange, no olive/brown, no purple, no gradients.

### Tokens

| Token                     | Hex                   | Usage                                                                       |
| :------------------------ | :-------------------- | :-------------------------------------------------------------------------- |
| `yellow-500` (accent)     | `#FFB800`             | Primary CTAs, active tab/chip, scanner button, `$/g` fleje badge            |
| `yellow-600` (clay shade) | `#E09600`             | Bottom inner shadow of yellow clay, pressed state                           |
| `yellow-100` (tint)       | `#FFF1C2`             | Selected row highlight, hero card background accent                         |
| `yellow-ink`              | `#7A5200`             | Small accent text on white (links like "Filtros", "Ver todo"): 7:1 contrast |
| `green-500`               | `#22C55E`             | Filter tile body (Déficit, Bajas reales), success icons                     |
| `green-50` / `green-700`  | `#E6F7EC` / `#146C35` | Positive badge background / text (≥ 4.5:1)                                  |
| `red-50` / `red-700`      | `#FDECEA` / `#B42318` | Warning badge or strip background / text (≥ 4.5:1)                          |
| `paper`                   | `#FFFFFF`             | Screen background, cards                                                    |
| `cream`                   | `#FFF8E7`             | Hero card surface, illustration backdrop                                    |
| `sand-100`                | `#F5F1EA`             | Search field, inactive chips, utility icon buttons (bell, profile)          |
| `sand-200`                | `#E8E2D8`             | Hairline borders and dividers                                               |
| `stone-500`               | `#6E675D`             | Secondary text, units, metadata (5.5:1 on white)                            |
| `ink`                     | `#1F1C17`             | Primary text, numbers, icons on yellow/green clay                           |

**Contrast rules:** white text is never placed on yellow or green (fails WCAG). Badges use tinted backgrounds + dark text of the same hue, never saturated fills with white text.

---

## 3. Typography

- **Family:** `Plus Jakarta Sans` only (geometric, softly rounded; closest Google Font to the reference's Gilroy-style shapes). One family; hierarchy comes from size and weight.
- **Numbers:** always enable tabular figures (`font-feature-settings: "tnum"`) so prices and `$/g` align in columns.
- **Case:** sentence case everywhere. No ALL-CAPS labels or eyebrows.
- **Locale:** Chilean format: `$1.890`, `2,8 huevos`, `−18 %`, `$42/g`.

| Style       | Size / Line | Weight | Usage                                 |
| :---------- | :---------- | :----- | :------------------------------------ |
| KPI XL      | 36 / 40     | 800    | The hero `$/g` number on the fleje    |
| Title L     | 24 / 30     | 700    | Screen titles ("Comparar")            |
| Title M     | 18 / 24     | 700    | Section titles ("Comparativa de hoy") |
| Body strong | 16 / 22     | 600    | Product names, prices                 |
| Body        | 15 / 22     | 400    | Descriptions, equivalence text        |
| Label       | 13 / 18     | 600    | Buttons, chips, tile labels, badges   |
| Caption     | 12 / 16     | 500    | Units, store name, data freshness     |

Emphasis stays within the family (weight only). Never color a single word in a headline.

---

## 4. Shape Lock (one radius scale, never violated)

| Radius          | Applies to                                                                 |
| :-------------- | :------------------------------------------------------------------------- |
| **Pill (9999)** | All buttons, chips, tabs, badges, search field                             |
| **28**          | Hero card                                                                  |
| **20**          | Product cards, filter tiles (squircles 64×64), bottom sheets (top corners) |
| **12**          | Elements nested inside cards: thumbnails, equivalence strip                |

Nested radius rule: inner radius = outer radius − padding (20 card − 8 inset = 12).

---

## 5. Elevation (three levels only)

| Level          | Used for                                                      | Spec                                                          |
| :------------- | :------------------------------------------------------------ | :------------------------------------------------------------ |
| **L0 flat**    | Text, metrics, badges, list content                           | No shadow                                                     |
| **L1 ambient** | Cards, hero, sheets                                           | `0 1px 2px rgba(31,28,23,.06), 0 8px 24px rgba(31,28,23,.06)` |
| **L2 clay**    | Pressables only (buttons, filter tiles, active chip, scanner) | See below                                                     |

**Yellow clay (rest):**
`0 8px 16px rgba(224,150,0,.30), inset 0 3px 4px rgba(255,255,255,.55), inset 0 -4px 6px rgba(160,100,0,.25)`
**Green clay (rest):** same structure with `rgba(34,197,94,.28)` outer and `rgba(20,108,53,.25)` bottom inner.
**Pressed:** translateY(2px), scale 0.97, outer shadow halves, inner highlight drops to `.35`. Feels squished, not sunken.
**Disabled:** flat `sand-100`, `stone-500` text, no clay.

If it is not pressable, it is not clay.

---

## 6. Iconography

- **UI Controls & Navigation:** **Material Symbols Rounded**, weight 500, 24px (20px inside chips). Outline at rest, filled when active/selected. Used for `warning`, `trending_down`, `bolt`, `local_fire_department`, `barcode_scanner`, `tune`, `schedule`, `expand_more`.
- **Food & Category 3D Icons:** **Microsoft Fluent Emoji 3D** (high-res PNGs from `microsoft/fluentui-emoji` `3D/` assets, MIT license) for food categories, hero comparison, and real-food equivalents (e.g., egg, poultry leg, glass of milk, chocolate bar, avocado).
- **No raw text/Unicode emojis in UI chrome or badges** (never render system text emojis like ⚠️ or 🥚; always use Material Symbols or Fluent Emoji 3D PNG assets).
- UI icons on yellow/green clay are `ink`, never white.

---

## 7. Domain Vocabulary (one label per intent)

| Concept                  | Always write                   | Never                                              |
| :----------------------- | :----------------------------- | :------------------------------------------------- |
| Cost per gram of protein | `$42/g prot`                   | "precio proteína", "$/g proteína real"             |
| Protein efficiency       | `12 g prot / 100 kcal`         | "15g/320kcal", "ratio"                             |
| Real 60-day drop         | `Baja real −18 %`              | "Oferta real", "Alertas 60d", "Bajas reales" mixed |
| Inflated discount        | `Descuento inflado`            | "Falsa oferta"                                     |
| Poor-quality protein     | `Falso Fit` + specific reason  | Generic "Alerta"                                   |
| Real-food reference      | `Equivale a 2,8 huevos ($620)` | "= 2.5 huevos"                                     |
| Main action on a product | `Comparar`                     | "Ver", "Analizar"                                  |

**Why one efficiency number:** "g of protein per 100 kcal" makes a whey (≈18), egg whites (≈21), and a candy-like bar (≈5) comparable at a glance, which supports the calorie-deficit filter directly.

---

## 8. Core Components

### Fleje KPI badge (signature)

Yellow clay pill-shaped tag with an `ink` number in tabular figures: `$42` large + `/g prot` small. Appears once per product (top-right of card) and large in the hero. Only the cheapest-in-category product gets the clay version; others get a flat yellow-100 version, so the "winner" pops.

### Search + scanner

Pill search field (`sand-100`, placeholder "Busca leche proteica, pollo, barritas…") and a 48×48 yellow clay circular scanner button beside it.

### Category chips

Horizontal scroll. Active: yellow clay pill, `ink` label. Inactive: `paper` with `sand-200` border, `stone-500` label. Order: `Mejor $/g`, `Lácteos`, `Carnes y huevos`, `Barritas`, `Suplementos`.

### Hero card ("Mejor $/g de hoy")

`cream` surface, radius 28, L1. Clay 3D illustration of the winning food. Product name (Body strong), price per kg/unit (Caption), large fleje badge, and one positive green badge (`Baja real −12 %` or `21 g prot / 100 kcal`). Single yellow clay `Comparar` button. No extra labels above the title.

### Filter tiles (3 squircles, 64×64, radius 20, clay)

| Tile         | Color  | Icon                    | Label        | Sub-label             |
| :----------- | :----- | :---------------------- | :----------- | :-------------------- |
| Mejor $/g    | yellow | `bolt`                  | Mejor $/g    | Más proteína por peso |
| Déficit      | green  | `local_fire_department` | Déficit      | ≥ 10 g / 100 kcal     |
| Bajas reales | green  | `trending_down`         | Bajas reales | vs. 60 días           |

Recorded exception to the "one accent" rule: filter tiles take the color of the outcome they filter (yellow = price, green = positive health/savings). Selected state adds a 2px `ink` ring.

### Product card (radius 20, L1, padding 16)

Structure, top to bottom. No middle-dot meta strings; metrics live in a grid.

1. **Row:** store chip (`Jumbo`, `Lider`; sand-100, Caption) · price `$1.890` (Body strong) · fleje badge right-aligned.
2. **Row:** 56×56 product photo (radius 12, white background) + product name (2 lines max) + size (`45 g`, Caption).
3. **Metric grid (3 columns, tabular):** `15 g` proteína · `290 kcal` energía · `5,2 g / 100 kcal` eficiencia. Efficiency value colored green-700 (≥ 10), ink (5–10), or red-700 (< 5).
4. **Conditional strip (radius 12):**
   - Warning: `red-50` + `red-700`, `warning` icon: `Falso Fit: proteína principal es colágeno hidrolizado` or `Falso Fit: 18 g de azúcar añadida`.
   - Positive: `green-50` + `green-700`, `trending_down` icon: `Baja real −18 % vs. promedio 60 días`.
5. **Footer:** equivalence (`egg` icon, Body, stone-500): `Equivale a 2,8 huevos ($620)`, plus a yellow clay `Comparar` pill button on the right.

### `$/g` price bands (relative to category median, not absolute)

| Band        | Rule                        | Badge                    |
| :---------- | :-------------------------- | :----------------------- |
| Buen precio | ≤ percentile 25 of category | Green text/tint          |
| Normal      | p25–p75                     | Neutral (sand-100 + ink) |
| Caro        | ≥ p75                       | Red text/tint            |

### Bottom navigation

4 tabs: `Comparar` · `Escanear` · `Alertas` · `Perfil`. Active: filled icon + `ink` label + small yellow pill indicator behind the icon. Inactive: outline icon, `stone-500`. Tabs don't slide; each keeps its own stack.

---

## 9. States (ship the full cycle, not only the happy path)

| State                      | Treatment                                                                                                                                           |
| :------------------------- | :-------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Loading**                | Skeletons in the exact shape of product cards (sand-100 blocks, radius 12/20), no spinners in lists.                                                |
| **Empty search**           | Small clay illustration + "No encontramos «barrita keto». Prueba con otro nombre o escanea el código." + `Escanear código` yellow button.           |
| **No deals**               | "Hoy no hay bajas reales en tus productos. Te avisaremos cuando un precio baje de su promedio de 60 días."                                          |
| **Stale price**            | Caption badge on the card: `Precio de hace 3 días` (stone-500 + `schedule` icon). Prices are never shown without a freshness hint.                  |
| **Error / offline**        | Inline banner at top of list: "No pudimos actualizar los precios de Jumbo. Mostramos los últimos guardados." + `Reintentar`. Content stays visible. |
| **Missing nutrition data** | Metric shows `—` with Caption "Sin tabla nutricional"; the product is excluded from `$/g` ranking, never shown as $0.                               |
| **Selected / comparing**   | Card gets `yellow-100` background + 2px yellow-500 border; sticky bottom bar "Comparar 2 productos" (yellow clay).                                  |

---

## 10. Motion

- Press feedback: on press-in, 120 ms, scale 0.97 + clay "squish" (Section 5). List rows use background highlight, not scale.
- Sheets (filters, product detail) and modals: platform default transitions. Scanner opens full screen with an explicit Close.
- Easing for custom timing: `cubic-bezier(0.23, 1, 0.32, 1)`, under 300 ms. No ease-in on entrances.
- One delight moment only: when a "Baja real" is first detected for a saved product, the fleje badge does a single soft bounce.
- No fade-in or slide-up on list items or sections. Prices never animate while the user reads them. Respect Reduce Motion (cross-fade only).

---

## 11. Imagery

- **3D Clay Food Assets:** Use **Microsoft Fluent Emoji 3D** (`3D/` high-res transparent PNGs) for hero illustrations, onboarding, empty states, and food category visuals (milk, egg, chicken, meat, snacks) so the 3D style stays 100% consistent and free for commercial use.
- **Product photos:** real packaging cut out on white, 56×56 (list) / 160×160 (detail), radius 12, consistent padding.
- No stock photos of people, no glossy/metallic renders.

---

## 12. Spacing & Layout

- 4-pt base grid. Scale: 4, 8, 12, 16, 20, 24, 32.
- Screen padding 20; card padding 16; gap between cards 12; between sections 24.
- Content is left-aligned. Numbers are right-aligned in columns.
- Touch targets ≥ 44×44 (clay buttons ≥ 48 high).

---

## 13. Pre-flight Checklist (mechanical, run on every screen)

- [ ] Accent hues used for actions: **1** (yellow).
- [ ] Orange, brown, purple, or gradients present: **0**.
- [ ] White text on yellow or green: **0**.
- [ ] Radii outside {pill, 28, 20, 12}: **0**.
- [ ] Clay applied to a non-pressable element: **0**.
- [ ] Emoji in UI chrome or badges: **0**.
- [ ] ALL-CAPS labels or `A · B · C` meta strings: **0**.
- [ ] Different labels for the same intent (see Section 7): **0**.
- [ ] Prices shown without freshness or with US number format: **0**.
