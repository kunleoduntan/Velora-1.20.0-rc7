# Print branding, bundled content and chart packs

## How print formats are branded (logo and colour)

Branding is **one setting per company**: *Settings → Branding → Print letterhead and colours* (System Manager). It stores the company name, tagline, address, phone, email, website, TIN, RC number, logo, brand colour, accent colour, font, header style, footer text and an optional watermark. Anything left empty falls back to the application branding (name, logo) and then to the theme brand colour, so a company that never opens the screen still prints in its own colours.

It reaches paper in four places:

| Where | What happens |
|---|---|
| Standard page and every saved print format | The letterhead is added at the top and the footer at the bottom automatically. |
| Print format templates | A template can place the pieces itself: `{{ brand.header }}`, `{{ brand.footer }}`, `{{ brand.logo_html }}`, or use values such as `{{ brand.primary }}`, `{{ brand.company_name }}`, `{{ brand.tax_id }}`. A template that places `brand.header` itself gets no second letterhead. |
| CSS | `--brand`, `--brand-accent`, `--brand-soft` and `--brand-dark` are defined on every print page, and headings and table headers use them. |
| PDF | Headings, table header text and shading use the brand colour. |

The logo is stored with the setting (PNG, JPEG, WebP or GIF, up to 150 KB) or can be an HTTPS link. SVG is refused on purpose, because it can carry script.

API: `GET/PUT /api/print-branding` (read for any signed-in user, write for System Manager).

## What an app can ship

An app declares these in `hooks.py`. All are optional, idempotent and run on install and on every migrate.

```python
app_roles     = [{"name": "Estate Manager", "description": "..."}]          # missing roles are created
print_formats = [{"name": "Rent Invoice - Branded", "doctype": "Rent Invoice", "file": "print_formats/rent_invoice.html"}]
fixtures      = ["fixtures/starter_masters.json"]   # [{"doctype": "...", "key": "field", "records": [{...}]}]
erp_chart_packs = ["chart_packs/chart_pack.json"]   # never applied at install, see below
```

* A bundled print format that the company has not edited is refreshed to the app's newer version; one it has edited is never touched.
* A starter record that the company deletes is not brought back (a ledger of what was seeded is kept in the settings).
* A failing starter record or format is logged and skipped. It never stops an install or a migrate.

## Chart of accounts packs

Packs are applied only from **Migration Centre → Industry chart of accounts packs** (System Manager). Preview shows every account with its status; applying is add-only, skips codes already in use, and reports a parent that is missing. Codes are five digits (class digit, two-digit pack id, sequence) so they never collide with the four-digit standard chart.
