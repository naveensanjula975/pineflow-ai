import asyncio
from dataclasses import dataclass
from datetime import timedelta
from functools import lru_cache
from uuid import NAMESPACE_URL, UUID, uuid5

import jwt
from jwt.types import Options

from app.core.config import get_settings
from app.core.errors import AppError
from app.database.models import utcnow

DEMO_ISSUER = "pineflow-demo"
AUDIENCE = "authenticated"  # Supabase's audience for signed-in users.


@dataclass(frozen=True)
class Identity:
    user_id: UUID
    email: str
    name: str


@lru_cache
def _jwks_client(url: str) -> jwt.PyJWKClient:
    return jwt.PyJWKClient(url, cache_keys=True, lifespan=600, timeout=5)


def issue_demo_token(email: str) -> str:
    settings = get_settings()
    if not settings.demo_mode or settings.demo_jwt_secret is None:
        raise AppError("DEMO_DISABLED", "Demo sign-in is disabled", 404)
    now = utcnow()
    claims = {
        "iss": DEMO_ISSUER,
        "aud": AUDIENCE,
        "sub": str(uuid5(NAMESPACE_URL, f"pineflow-demo:{email}")),
        "email": email,
        "iat": now,
        "exp": now + timedelta(hours=12),
    }
    return jwt.encode(claims, settings.demo_jwt_secret.get_secret_value(), algorithm="HS256")


async def verify_token(token: str) -> Identity:
    settings = get_settings()
    options: Options = {"require": ["exp", "sub", "aud", "iss"]}
    try:
        # The algorithm in the header only routes; each branch pins its own key, algorithm and issuer.
        if jwt.get_unverified_header(token).get("alg") == "HS256":
            if not settings.demo_mode or settings.demo_jwt_secret is None:
                raise jwt.InvalidTokenError("HS256 tokens are not accepted")
            claims = jwt.decode(
                token,
                settings.demo_jwt_secret.get_secret_value(),
                algorithms=["HS256"],
                audience=AUDIENCE,
                issuer=DEMO_ISSUER,
                options=options,
            )
        else:
            if not settings.supabase_url:
                raise jwt.InvalidTokenError("Supabase is not configured")
            key = await asyncio.to_thread(_jwks_client(settings.jwks_url).get_signing_key_from_jwt, token)
            claims = jwt.decode(
                token,
                key.key,
                algorithms=["ES256", "RS256"],
                audience=AUDIENCE,
                issuer=f"{settings.supabase_url}/auth/v1",
                options=options,
            )
        user_id, email = UUID(claims["sub"]), str(claims["email"]).lower()
    except jwt.PyJWKClientConnectionError as error:
        raise AppError("AUTH_UNAVAILABLE", "Sign-in cannot be verified right now", 503) from error
    except (jwt.PyJWTError, KeyError, ValueError) as error:
        raise AppError("UNAUTHENTICATED", "Sign in to continue", 401) from error
    name = (claims.get("user_metadata") or {}).get("full_name") or email.split("@")[0]
    return Identity(user_id, email, str(name)[:80])
