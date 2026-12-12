# Vardinal Frontend — Brand Integration

## Directory contract
- `templates/`: all Vardinal HTML templates. Existing authentication templates are unchanged.
- `static/css/vardinal/`: Vardinal workspace stylesheet.
- `static/js/vardinal/`: page modules and shared API/shell modules.
- `static/assets/brand/`: complete supplied brand identity kit, preserving its original subfolders.

## Brand implementation
- Approved folded-paper compass artwork is used unchanged. The SVG files are the supplied wrappers around the approved raster artwork.
- Dark workspace uses `svg/vardinal-emblem-white.svg`; the black emblem and light wordmarks remain available for light surfaces.
- The supplied horizontal/stacked wordmarks, master artwork, PNG exports, favicons, iOS icons, previews, and guidelines are retained under `static/assets/brand/`.
- The favicon in each new template points to the official white emblem SVG.
- Interface tokens now use the official Obsidian `#08080A`, Porcelain `#F5F5F2`, Silver `#C9C9C7`, and Graphite `#28282B` palette. Violet accent tokens were removed in favour of restrained silver.
- No redraw, rotation, stretch, sharpening, outlining, or simplification of the emblem was performed.

## Templates added
`index.html`, `briefing.html`, `explore.html`, `opportunity.html`, `applications.html`, `application-studio.html`, `correspondence.html`, `profile.html`, `settings.html`.

The previous `static/v24/` staging folder has been removed. No `v23` or `v24` versioned frontend folder remains. The new pages are placed directly in the frontend's `templates/` and `static/` directories.

## Integration note
The templates reference `/static/css/vardinal/app.css`, `/static/js/vardinal/*.js`, and `/static/assets/brand/...`. Their navigation expects the corresponding application routes (`/briefing`, `/explore`, `/opportunity`, `/applications`, `/application-studio`, `/correspondence`, `/profile`, `/settings`). Ensure these paths are registered to render the corresponding templates in the host FastAPI application. Existing `/auth` handling is not modified.
