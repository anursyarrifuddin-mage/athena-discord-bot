# Athenaa v1.6 Design System & Visual Direction (Obsidian Amethyst)

Dial: ENERGY 2 / RHYTHM 2 / MOTION 2
Design Read: Reading this as a multi-surface Discord audio engine landing page, command catalog, real-time server console, and multi-stage cryptography workbench for Discord server admins and university cryptography students, in an Obsidian Amethyst studio visual language, dial ENERGY 2 / RHYTHM 2 / MOTION 2.

## 1. Core Brand Palette (R-01, R-21, R-29)
- Deep Royal Plum (`#4C2365`) : Primary action fills and active tab surfaces.
- Muted Amethyst (`#7F5D99`) : Secondary brand elevation accent.
- Soft Lavender (`#9E7EB5`) : Hairline structural borders (`rgba(158, 126, 181, 0.2)`).
- Pastel Lilac Mist (`#C4A4DA`) : Active states, focus rings, and primary workbench execution CTA.
- Dark Studio Surfaces (`#070609` / `#08060C` canvas, `#100E15` / `#110D18` panel, `#15121C` card, `#09080D` input) : Permanent dark theme chosen deliberately for an audio studio monitor, real-time Discord voice console, and cryptography code/ciphertext workbench to reduce eye fatigue during voice sessions and hex/PEM inspection.
- Text Hierarchy (`#F7F2FC` primary, `#B7AAC4` / `#ABA0B8` secondary, `#9D8FB0` tertiary) : Every text token maintains >= 4.5:1 WCAG AA contrast across all dark surfaces (R-25).

## 2. Typography Decisions (R-06, R-31)
- `Outfit` : Geometric display headings (`h1`, `h2`, brand title) for crisp hierarchy between studio panels.
- `Plus Jakarta Sans` : High-legibility Indonesian UI copy, form labels, and navigation controls.
- `JetBrains Mono` : Reserved strictly for technical data (ciphertext, cryptographic keys, byte counters, slash command syntax, and latency readouts).

## 3. Purpose-Gate Rationale Log (R-01 to R-31)
- **Subtle Top Radial Atmosphere & CTA Gradient (`home.html`, `commands.html` - R-01):** Separates the hero header plane from the dark canvas and distinguishes the primary Discord bot invite CTA from secondary ghost buttons.
- **Sticky Topbar Translucent Backdrop (`home.html`, `commands.html`, `404.html`, `/crypto` - R-10):** Applied solely to the single sticky `<header>` (1 element per page, well within the 1-2 element dose cap) to keep page navigation legible over scrolled content.
- **Hero Live Status Pill (`.eyebrow` in `home.html` - R-09, R-31):** Displays real-time bot availability hydrated from `GET /api/public/stats` (`Audio Engine Online` vs `Standby`) rather than static marketing ornament; decorative dot glow removed.
- **Directional Arrow on Hero Console CTA (`home.html` - R-08):** Used on a single secondary hero link (`Buka Web Console ->`) to indicate cross-surface transition into the interactive console app.
- **Preview Monitor Elevation Shadow (`home.html`, `commands.html` modal - R-12):** Used selectively on the floating audio monitor card and modal dialog to separate foreground overlays from flat data cards.
- **Section & Card Hierarchy (`home.html`, `/crypto`, `404.html` - R-05, R-11, R-14):** `/home` alternates asymmetric 2-column hero + live monitor, 4-metric live strip, 2x2 architecture cards, 3-column command examples, and full-width closing CTA (`RHYTHM 2`); `/crypto` pairs a side-by-side 2-column real-time Input/Output row (`grid-cols-1 lg:grid-cols-2`) above a full-width multi-stage pipeline & interactive cipher visualizer workspace inside the shared `min(1160px, 92vw)` public container (`C-3`, `R-20`).
- **Collapsible Advanced Parameters & Per-Stage Cipher Visualizers (`/crypto` - R-04, R-19, R-26, R-31):** Collapses Cryptii custom parameters behind an explicit `Advanced` disclosure button per stage so key entry and real-time visualization remain primary, while directional SVG substitution arrows and alphabet jump arcs render mathematical character mappings on user hover/focus/click rather than decorative icons.
- **Motion, Cross-Document View Transitions & Visualizer Pause Control (`home.html`, `commands.html`, `404.html`, `/crypto` - R-19, R-31, R-39):** Public pages share an identical `1160px` / `68px` topbar with `scrollbar-gutter: stable` and native `@view-transition { navigation: auto; }` (`site-topbar` locked, `page-stage` cross-fade glide; `/console` excluded due to Discord OAuth2 flow), Lenis smooth-wheel scrolling, inertial listbox wheel scrolling + scroll-reveal option staggers, `prefers-reduced-motion: reduce` disables, and an explicit `Jeda Visualizer` / `Putar Visualizer` pause button.
- **Custom Obsidian Amethyst Listbox Select & Cryptii Parameter Sub-Cards (`/crypto`, `/console`, `/commands` - R-01, R-20, R-32, R-39):** Replaces OS-native blue `<select>` popups with keyboard-navigable (`ArrowUp`/`ArrowDown`/`Enter`/`Escape`) custom listboxes using surface `#120F18`, border `rgba(196, 164, 218, 0.38)`, Royal Plum `#4C2365` hover/active highlight, unified `::selection` + 6px Chromium `::-webkit-scrollbar` pills (`@supports not selector(::-webkit-scrollbar)` fallback for Firefox), and `#0C0A12` per-stage Cryptii parameter sub-cards (custom `Alphabet`, `Case Strategy`, `Foreign Chars`, matrix/padding/encoding controls).
