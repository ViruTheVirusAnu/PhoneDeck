# PhoneDeck website

This is the public landing page for PhoneDeck, served with GitHub Pages at:

**https://viruthevirusanu.github.io/PhoneDeck/**

It is plain, dependency-free HTML/CSS/JS with no build step:

- `index.html` — page content
- `styles.css` — design tokens extended from PhoneDeck's own dark theme
- `app.js` — mobile nav, copy buttons, screenshot filters and lightbox
- `favicon.svg` — PhoneDeck mark
- `assets/` — screenshots copied from `docs/screenshots/` (captured by the smoke test with simulated data), plus the labelled UI preview video and poster from `marketing/demo/`
- `robots.txt`, `sitemap.xml` — crawler and search-engine discovery files
- `404.html` — branded not-found page (marked `noindex`)

No external fonts, images, scripts, analytics or cookies are loaded. `index.html` carries canonical,
Open Graph, Twitter Card and JSON-LD metadata (WebSite, SoftwareApplication, FAQPage).

## Updating the site

Edit the files on the `gh-pages` branch (or in a checkout of it), then push. GitHub Pages
rebuilds automatically. Keep links relative so the site works under `/PhoneDeck/`.

When the screenshots in `docs/screenshots/` are refreshed on `main`, copy the new PNGs into
`assets/` here and update any dimensions in `index.html` if sizes changed.

## Publishing

GitHub Pages serves the root of the `gh-pages` branch. The `main` branch holds the app code
and the source of the screenshots/assets.
