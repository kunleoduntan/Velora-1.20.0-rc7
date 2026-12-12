"""Batch 50: mobile device identity, token hashing and policy validation."""
from datetime import datetime, timezone
from hashlib import sha256
import hmac
import secrets

DEVICE_STATES={"Pending","Active","Suspended","Revoked","Expired"}
TOKEN_PREFIX="e1d_"

def issue_device_token():
    raw=TOKEN_PREFIX+secrets.token_urlsafe(36)
    return raw, token_digest(raw)

def token_digest(token):
    return sha256(str(token).encode("utf-8")).hexdigest()

def verify_device_token(token, stored_digest):
    if not token or not stored_digest or not str(token).startswith(TOKEN_PREFIX):
        return False
    return hmac.compare_digest(token_digest(token),str(stored_digest))

def validate_device(device, now=None):
    errors=[]
    if not device.get("device_id"): errors.append("device id required")
    if device.get("status") not in DEVICE_STATES: errors.append("invalid device status")
    if device.get("status") in {"Suspended","Revoked","Expired"}: errors.append("device is not active")
    expires=device.get("expires_at")
    if expires:
        try:
            dt=datetime.fromisoformat(str(expires).replace("Z","+00:00"))
            current=now or datetime.now(timezone.utc)
            if dt.tzinfo is None: dt=dt.replace(tzinfo=timezone.utc)
            if current.tzinfo is None: current=current.replace(tzinfo=timezone.utc)
            if dt<=current: errors.append("device credential expired")
        except Exception: errors.append("invalid credential expiry")
    return not errors,errors

def validate_sync_request(device, token, stored_digest, package, payload, max_payload_bytes=2_000_000):
    errors=[]
    valid,device_errors=validate_device(device)
    errors.extend(device_errors)
    if not verify_device_token(token,stored_digest): errors.append("invalid device credential")
    if not isinstance(payload,(dict,list)): errors.append("sync payload must be object or array")
    else:
        import json
        size=len(json.dumps(payload,ensure_ascii=False,separators=(",",":" )).encode())
        if size>max_payload_bytes: errors.append("sync payload exceeds configured limit")
    if package.get("device_id")!=device.get("device_id"): errors.append("package/device mismatch")
    return not errors,errors


def validate_device_user(device_user, session_user, allow_admin=True):
    """Bind a registered mobile credential to its owning authenticated Framework user."""
    if not device_user or not session_user: return False, "device owner and authenticated user are required"
    if allow_admin and str(session_user)=="Administrator": return True, None
    if str(device_user).strip().lower()!=str(session_user).strip().lower(): return False, "device credential is bound to another user"
    return True, None
