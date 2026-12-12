"""Company print branding: logo, colours, company identity and footer for every printed document and PDF.

One setting per company (`print.branding`) feeds:
  * the built-in Standard page and every saved print format (a letterhead is added unless the template places `{{ brand.header }}` itself);
  * the print templates themselves, through the `brand` variable (`brand.company_name`, `brand.primary`, `brand.logo_html`, `brand.header`, `brand.footer`...);
  * the PDF (heading colour, table header colour, company line and footer).
Anything not set falls back to the application branding (name, logo) and the theme brand colour, so a company that never opens this screen
still prints in its own colours. Only a System Manager can change it; everyone signed in can read it (printing needs it).
"""

import html
import re

from .exceptions import PermissionDenied, ValidationError
from .permissions import get_session
from .settings import get_setting, set_setting

KEY = "print.branding"
HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
DATA_IMG = re.compile(r"^data:image/(png|jpeg|webp|gif);base64,[A-Za-z0-9+/=]+$")
HEADER_STYLES = ("classic", "band", "minimal")
FONTS = {"sans": "Arial, Helvetica, sans-serif", "serif": "Georgia, 'Times New Roman', serif", "mono": "'Courier New', monospace"}
LIMITS = {"company_name": 120, "legal_name": 160, "address": 400, "phone": 60, "email": 120, "website": 120, "tax_id": 60, "registration_no": 60,
          "footer_text": 300, "watermark_text": 30, "tagline": 120}
DEFAULTS = {"company_name": "", "legal_name": "", "address": "", "phone": "", "email": "", "website": "", "tax_id": "", "registration_no": "", "tagline": "",
            "logo_url": "", "primary_color": "", "accent_color": "", "font": "sans", "header_style": "classic", "show_logo": True, "show_footer": True,
            "footer_text": "", "watermark_text": ""}
FALLBACK_PRIMARY = "#1f4e79"


def _can_edit() -> bool:
    s = get_session()
    return s.user == "Administrator" or "System Manager" in s.roles


def clean(body: dict) -> dict:
    if not isinstance(body, dict):
        raise ValidationError("Print branding must be an object")
    extra = set(body) - set(DEFAULTS)
    if extra:
        raise ValidationError(f"Unsupported print branding property: {', '.join(sorted(extra))}")
    out = dict(DEFAULTS)
    for key, limit in LIMITS.items():
        v = body.get(key, "")
        if not isinstance(v, str) or len(v) > limit or any(ord(c) < 32 and c not in "\n" for c in v):
            raise ValidationError(f"{key} must be text of at most {limit} characters")
        out[key] = v.strip()
    logo = body.get("logo_url", "")
    if not isinstance(logo, str) or len(logo) > 220_000:
        raise ValidationError("The logo is too large; use an image under 150 KB")
    logo = logo.strip()
    if logo and not (logo.startswith("https://") or DATA_IMG.match(logo)):
        raise ValidationError("The logo must be an uploaded PNG, JPEG, WebP or GIF image, or an HTTPS link")
    out["logo_url"] = logo
    for key in ("primary_color", "accent_color"):
        v = str(body.get(key) or "").strip()
        if v and not HEX.match(v):
            raise ValidationError(f"{key} must be a colour such as #1f4e79")
        out[key] = v.lower()
    if body.get("font", "sans") not in FONTS:
        raise ValidationError(f"font must be one of: {', '.join(FONTS)}")
    out["font"] = body.get("font", "sans")
    if body.get("header_style", "classic") not in HEADER_STYLES:
        raise ValidationError(f"header_style must be one of: {', '.join(HEADER_STYLES)}")
    out["header_style"] = body.get("header_style", "classic")
    for key in ("show_logo", "show_footer"):
        out[key] = bool(body.get(key, True))
    return out


def _fallbacks() -> dict:
    app = get_setting("application.branding", {}) or {}
    theme = get_setting("theme", {}) or {}
    return {"name": app.get("app_name") if app.get("app_name") not in (None, "", "Velora") else "", "logo": app.get("logo_url") or "",
            "brand": theme.get("brand") if HEX.match(str(theme.get("brand") or "")) else ""}


def shade(color: str, amount: float) -> str:
    """Lighten (amount>0) or darken (<0) a #rrggbb colour."""
    c = color.lstrip("#")
    r, g, b = (int(c[i:i + 2], 16) for i in (0, 2, 4))
    f = (lambda v: round(v + (255 - v) * amount)) if amount > 0 else (lambda v: round(v * (1 + amount)))
    return "#%02x%02x%02x" % (f(r), f(g), f(b))


def resolve() -> dict:
    """The effective branding: the saved values with fallbacks filled in."""
    saved = {**DEFAULTS, **(get_setting(KEY, {}) or {})}
    fb = _fallbacks()
    primary = saved["primary_color"] or fb["brand"] or FALLBACK_PRIMARY
    accent = saved["accent_color"] or shade(primary, 0.35)
    logo = saved["logo_url"] or (fb["logo"] if fb["logo"].startswith(("https://", "data:image/")) else "")
    name = saved["company_name"] or fb["name"] or saved["legal_name"] or "Your organisation"
    return {**saved, "company_name": name, "logo_url": logo, "primary": primary, "accent": accent, "soft": shade(primary, 0.9), "dark": shade(primary, -0.25),
            "font_stack": FONTS.get(saved["font"], FONTS["sans"])}


def css(b: dict) -> str:
    return (f":root{{--brand:{b['primary']};--brand-accent:{b['accent']};--brand-soft:{b['soft']};--brand-dark:{b['dark']}}}"
            f"body{{font-family:{b['font_stack']}}}"
            ".vp-brand{margin-bottom:18px}.vp-brand .vp-name{font-size:20px;font-weight:700;color:var(--brand);margin:0}"
            ".vp-brand .vp-meta{font-size:11px;color:#555;line-height:1.5;white-space:pre-line}.vp-brand img{max-height:64px;max-width:200px;object-fit:contain}"
            ".vp-brand.classic{border-bottom:3px solid var(--brand);padding-bottom:10px}.vp-brand .vp-row{display:flex;align-items:center;gap:16px;justify-content:space-between}"
            ".vp-brand.band{background:var(--brand);color:#fff;padding:14px 18px;border-radius:6px}.vp-brand.band .vp-name,.vp-brand.band .vp-meta{color:#fff}"
            ".vp-brand.minimal{border-bottom:1px solid #ddd;padding-bottom:8px}.vp-brand .vp-tag{font-size:11px;color:var(--brand-accent);letter-spacing:.04em;text-transform:uppercase}"
            ".vp-foot{margin-top:24px;border-top:1px solid #ddd;padding-top:8px;font-size:10.5px;color:#666;text-align:center;white-space:pre-line}"
            "h1,h2{color:var(--brand)}th{background:var(--brand-soft)!important;color:var(--brand-dark)}.vp-head th{background:var(--brand-soft)!important}"
            ".vp-wm{position:fixed;top:42%;left:0;right:0;text-align:center;font-size:84px;color:rgba(0,0,0,.05);transform:rotate(-24deg);pointer-events:none}"
            ".vp-total{background:var(--brand-soft);font-weight:700}.vp-chip{display:inline-block;padding:2px 10px;border-radius:99px;background:var(--brand-soft);color:var(--brand-dark);font-size:11px;font-weight:700}")


def _markup(text):
    from markupsafe import Markup                                # comes with Jinja2; imported where used, as the packaging guard requires
    return Markup(text)


def header_html(b: dict):
    e = html.escape
    logo = f"<img src='{e(b['logo_url'], quote=True)}' alt=''>" if b["show_logo"] and b["logo_url"] else ""
    bits = [x for x in (b["address"], " · ".join(v for v in (b["phone"], b["email"], b["website"]) if v),
                        " · ".join(v for v in (f"TIN {b['tax_id']}" if b["tax_id"] else "", f"RC {b['registration_no']}" if b["registration_no"] else "") if v)) if x]
    meta = "\n".join(e(x) for x in bits)
    tag = f"<div class='vp-tag'>{e(b['tagline'])}</div>" if b["tagline"] else ""
    return _markup(f"<header class='vp-brand {e(b['header_style'])}' data-brand-header='1'><div class='vp-row'><div><p class='vp-name'>{e(b['company_name'])}</p>{tag}"
                  f"<div class='vp-meta'>{meta}</div></div>{logo}</div></header>")


def footer_html(b: dict):
    if not b["show_footer"] or not b["footer_text"]:
        return _markup("")
    return _markup(f"<footer class='vp-foot' data-brand-footer='1'>{html.escape(b['footer_text'])}</footer>")


def watermark_html(b: dict):
    return _markup(f"<div class='vp-wm'>{html.escape(b['watermark_text'])}</div>") if b["watermark_text"] else _markup("")


def for_template(b: dict) -> dict:
    """What a print template sees as `brand`: plain values plus ready, escaped `header`, `footer` and `logo_html`."""
    logo = _markup(f"<img src='{html.escape(b['logo_url'], quote=True)}' alt='' style='max-height:64px'>") if b["show_logo"] and b["logo_url"] else _markup("")
    return {**{k: v for k, v in b.items() if k != "logo_url"}, "logo": b["logo_url"], "logo_html": logo, "header": header_html(b), "footer": footer_html(b)}


def wrap_body(body: str, b: dict) -> str:
    """Add the letterhead and footer around a printed body unless the template already placed them."""
    head = "" if "data-brand-header" in body else str(header_html(b))
    foot = "" if "data-brand-footer" in body else str(footer_html(b))
    return str(watermark_html(b)) + head + body + foot


def install_routes(app, scope, run):
    from fastapi import Body, Request

    @app.get("/api/print-branding")
    def get_branding(request: Request):
        return run(request, lambda: {"branding": {**DEFAULTS, **(get_setting(KEY, {}) or {})}, "effective": {k: v for k, v in resolve().items() if k != "font_stack"},
                                     "can_edit": _can_edit(), "fonts": list(FONTS), "header_styles": list(HEADER_STYLES)})

    @app.put("/api/print-branding")
    def put_branding(request: Request, body: dict = Body(...)):
        def fn():
            if not _can_edit():
                raise PermissionDenied("Only a System Manager can change print branding")
            data = clean(body)
            set_setting(KEY, data)
            return {"branding": data, "saved": True}
        return run(request, fn)
