"""Authentication and tenant checks used at every public API boundary."""
from datetime import datetime, timedelta, timezone
from typing import Callable
import uuid
import jwt
import bcrypt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session
from .config import signing_key
from .models import User

ISSUER = "optiroute-auth"
AUDIENCE = "optiroute-api"
TOKEN_MINUTES = 15
MANAGERS = frozenset({"owner", "coordinator"})
VALID_ROLES = MANAGERS | {"driver", "user"}
hasher = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1)
bearer = HTTPBearer(auto_error=False)

def password_hash(password):
    return hasher.hash(password)

def password_valid(password, stored):
    try:
        # Legacy bcrypt is accepted only for an explicitly migrated account;
        # new passwords use Argon2id.
        if stored.startswith(("$2a$", "$2b$", "$2y$")):
            return len(password.encode()) <= 72 and bcrypt.checkpw(password.encode(), stored.encode())
        return hasher.verify(stored, password)
    except (ValueError, TypeError, VerificationError, InvalidHashError):
        return False

def create_token(user):
    if user.organization_id is None or user.role not in VALID_ROLES:
        raise HTTPException(403, "Konto wymaga migracji do firmy")
    now = datetime.now(timezone.utc)
    return jwt.encode({
        "sub": str(user.id), "org": str(user.organization_id), "ver": user.token_version,
        "iat": now, "exp": now+timedelta(minutes=TOKEN_MINUTES), "iss": ISSUER,
        "aud": AUDIENCE
    }, signing_key(), algorithm="HS256")

def unauthorized():
    return HTTPException(401, "Zaloguj się ponownie", headers={"WWW-Authenticate": "Bearer"})

def current_user_dependency(get_db: Callable):
    def current_user(credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
                     db: Session = Depends(get_db)):
        if credentials is None or credentials.scheme.lower() != "bearer":
            raise unauthorized()
        try:
            payload = jwt.decode(credentials.credentials, signing_key(), algorithms=["HS256"],
                                 issuer=ISSUER, audience=AUDIENCE,
                                 options={"require": ["sub","org","ver","iat","exp","iss","aud"]})
            uid, org = int(payload["sub"]), uuid.UUID(payload["org"])
            version = payload["ver"]
            if type(version) is not int:
                raise ValueError("invalid version")
        except (jwt.PyJWTError, ValueError, TypeError, KeyError):
            raise unauthorized()
        user = db.get(User, uid)
        if (user is None or user.organization_id != org or user.token_version != version
                or user.role not in VALID_ROLES):
            raise unauthorized()
        return user
    return current_user

def require_manager(user):
    if user.role not in MANAGERS:
        raise HTTPException(403, "Dostęp wyłącznie dla zarządzających firmą")
    return user

def require_owner(user):
    if user.role != "owner":
        raise HTTPException(403, "Dostęp wyłącznie dla właściciela firmy")
    return user
