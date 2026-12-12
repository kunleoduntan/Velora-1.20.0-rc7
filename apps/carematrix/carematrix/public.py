"""The one public page: anyone holding a medical certificate can check it is genuine (number + verification code). It reveals nothing about the patient.

Registered as a Velora portal public action, `carematrix-verify`. Verification attempts are throttled per certificate number and globally, because the
code is the only secret and must not be guessable by trial."""
from __future__ import annotations

import time
from collections import defaultdict, deque
from html import escape

PER_NUMBER, GLOBAL, WINDOW = 5, 60, 60.0
_seen: dict[str, deque] = defaultdict(deque)


def _allow(key: str, limit: int) -> bool:
    now = time.monotonic()
    q = _seen[key]
    while q and now - q[0] > WINDOW:
        q.popleft()
    if len(q) >= limit:
        return False
    q.append(now)
    return True


def _page(body: str) -> str:
    return f"<!doctype html><meta charset=utf-8><title>Verify certificate</title><body style='font-family:sans-serif;max-width:32rem;margin:3rem auto'>{body}</body>"


def handler(params: dict, method: str = "GET") -> str:
    form = ("<h2>Verify a medical certificate</h2><form method=get><p><input name=number placeholder='Certificate number' required></p>"
            "<p><input name=code placeholder='Verification code' required></p><button>Check</button></form>")
    number, code = (params.get("number") or "").strip(), (params.get("code") or "").strip()
    if not number or not code:
        return _page(form)
    if not (_allow("global", GLOBAL) and _allow("n:" + number.upper(), PER_NUMBER)):
        return _page("<p>Too many attempts. Please wait a minute and try again.</p>")
    from carematrix.carematrix.doctype.medical_certificate.medical_certificate import verify_certificate
    r = verify_certificate(number, code)
    if not r.get("valid"):
        why = "This certificate has been cancelled." if r.get("cancelled") else "This certificate has expired." if r.get("expired") else "No certificate matches that number and code."
        return _page(f"<h2>Not valid</h2><p>{escape(why)}</p>" + form)
    return _page(f"<h2>Valid certificate</h2><p>Type: {escape(str(r['type']))}<br>Issued: {escape(str(r['issued']))}<br>Valid: {escape(str(r['valid_from']))} to {escape(str(r['valid_to']))}<br>Issued by: {escape(str(r['issued_by']))}</p>")


def register():
    from velora.portal import register_public_action
    register_public_action("carematrix-verify", handler)
