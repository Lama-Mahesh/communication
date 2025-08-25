# app/auth.py  — accept UUID *or* Mongo ObjectId in JWT `sub`
import os
from uuid import UUID
from fastapi import Header, HTTPException
from jose import jwt, JWTError
from bson import ObjectId
from fastapi import HTTPException
ALGO = "RS256"
# Accept both multiline PEM and single-line with \n escapes
PUBKEY = os.getenv("PUBLIC_KEY_PEM", "").replace("\\n", "\n").strip()

def _is_uuid(s: str) -> bool:
    try:
        UUID(str(s))
        return True
    except Exception:
        return False

def _is_objectid(s: str) -> bool:
    try:
        ObjectId(str(s))
        return True
    except Exception:
        return False

class UserCtx:
    """
    We keep user_id as a string to support both UUID and ObjectId transparently.
    - user_id: str (either UUID string or 24-hex ObjectId string)
    - id_kind: 'uuid' | 'objectid'
    - role:    'customer' | 'service_provider' (or other roles you define)
    """
    def __init__(self, user_id: str, id_kind: str, role: str):
        self.user_id = user_id
        self.id_kind = id_kind
        self.role = role

def _decode_jwt(token: str) -> dict:
    if not PUBKEY:
        raise HTTPException(500, "PUBLIC_KEY_PEM not configured")
    try:
        return jwt.decode(token, PUBKEY, algorithms=[ALGO])
    except JWTError:
        raise HTTPException(401, "Invalid JWT")

def _parse_user(claims: dict) -> UserCtx:
    sub  = claims.get("sub")
    role = claims.get("role")
    if not sub or not role:
        raise HTTPException(401, "JWT missing required claims (sub, role)")

    sub_str = str(sub).strip()
    if _is_uuid(sub_str):
        id_kind = "uuid"
    elif _is_objectid(sub_str):
        id_kind = "objectid"
    else:
        raise HTTPException(401, "JWT 'sub' must be a UUID or Mongo ObjectId")

    # tighten roles as needed
    # if you only allow these two:
    # if role not in {"customer", "service_provider"}:
    #     raise HTTPException(403, "Invalid role")

    return UserCtx(sub_str, id_kind, role)

def current_user(authorization: str = Header(None)) -> UserCtx:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "Missing Bearer token")
    token = authorization.removeprefix("Bearer ").strip()
    claims = _decode_jwt(token)
    return _parse_user(claims)

def user_from_query_token(token: str | None) -> UserCtx:
    """
    Accept a REAL JWT (RS256) coming from a query param (e.g. ws://...?token=...).
    Handles tokens with or without the 'Bearer ' prefix.
    """
    if not token:
        raise HTTPException(401, "Missing token")
    tok = token.removeprefix("Bearer ").strip()
    claims = _decode_jwt(tok)        # uses PUBLIC_KEY_PEM and RS256
    return _parse_user(claims)       # returns UserCtx (supports UUID/ObjectId if you added that logic)
