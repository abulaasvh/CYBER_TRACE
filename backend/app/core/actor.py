"""Prototype actor attribution & role checks (analyst, supervisor, admin) with no external auth."""

from dataclasses import dataclass
import os

from fastapi import Header, HTTPException


@dataclass(frozen=True)
class ActorContext:
    """Current investigator, supervisor, or admin context for RBAC and audit logging."""

    name: str
    role: str  # "analyst" | "supervisor" | "admin"
    authenticated: bool = False


ALLOWED_ROLES = {"analyst", "supervisor", "admin"}


async def get_actor(
    x_actor_name: str = Header(default="", alias="X-Actor-Name"),
    x_actor_role: str = Header(default="analyst", alias="X-Actor-Role"),
    authorization: str = Header(default="", alias="Authorization"),
) -> ActorContext:
    """Resolve current actor name and role from demo headers or bearer token."""
    token_map = {
        os.getenv("DEMO_ANALYST_TOKEN", "demo-analyst-token"): (
            os.getenv("DEMO_ANALYST_NAME", "Inspector Analyst"),
            "analyst",
        ),
        os.getenv("DEMO_SUPERVISOR_TOKEN", "demo-supervisor-token"): (
            os.getenv("DEMO_SUPERVISOR_NAME", "DSP Supervisor"),
            "supervisor",
        ),
        os.getenv("DEMO_ADMIN_TOKEN", "demo-admin-token"): (
            os.getenv("DEMO_ADMIN_NAME", "SP Admin"),
            "admin",
        ),
    }

    if authorization.lower().startswith("bearer "):
        tok = authorization.split(" ", 1)[1].strip()
        if tok in token_map:
            t_name, t_role = token_map[tok]
            return ActorContext(name=t_name, role=t_role, authenticated=True)

    raw_role = (x_actor_role or "analyst").strip().lower()
    clean_role = raw_role if raw_role in ALLOWED_ROLES else "analyst"
    clean_name = (x_actor_name or "").strip()[:80]
    has_explicit_auth = bool(x_actor_name.strip())
    if not clean_name:
        clean_name = f"Demo {clean_role.title()}"
    return ActorContext(name=clean_name, role=clean_role, authenticated=has_explicit_auth)


def require_authenticated(actor: ActorContext) -> ActorContext:
    """Require an identified local session/header or bearer token to access evidence files."""
    if not actor.authenticated:
        raise HTTPException(
            status_code=401,
            detail="Authentication required to access evidence vault files (provide X-Actor-Name or Authorization Bearer token).",
        )
    return actor
