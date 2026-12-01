"""Sign-up, sign-in, sign-out and the profile (docs/spec.md, API → Auth and profile; Roles and
access control → Sign-up and sign-in)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth import (
    TOO_MANY,
    CurrentUser,
    client_ip,
    current_user,
    delete_expired_sessions,
    end_session,
    require_role,
    start_session,
)
from app.db import get_session
from app.demo import demo_usernames
from app.errors import error_response
from app.models import User
from app.schemas.auth import (
    Credentials,
    DeclaredProgramsIn,
    DemoAccount,
    DemoAccounts,
    Me,
    ProgramName,
)
from app.users import (
    demo_password,
    get_by_username,
    hash_password,
    normalize_username,
    password_problem,
    program_names,
    username_problem,
    utcnow,
    verify_password,
)

router = APIRouter()
Db = Annotated[Session, Depends(get_session)]
WRONG = "Wrong username or password."


def me(user: User) -> Me:
    return Me(id=user.id, username=user.username, role=user.role,  # type: ignore[arg-type]
              declared_programs=list(user.declared_programs or []), is_demo=user.is_demo)


def _invalid(fields: dict[str, str]) -> JSONResponse:
    return error_response(422, "validation_error", "Some fields are not valid.", fields)


# --- anonymous ------------------------------------------------------------------------------


@router.post("/api/auth/signup", status_code=201, response_model=Me)
def signup(body: Credentials, request: Request, response: Response, db: Db):
    limits = request.app.state.limits
    ip = client_ip(request)
    if limits.signups.full(ip):
        return error_response(429, "rate_limited", TOO_MANY)
    limits.signups.hit(ip)

    username = normalize_username(body.username)
    fields = {}
    if problem := username_problem(username):
        fields["username"] = problem
    if problem := password_problem(body.password, username):
        fields["password"] = problem
    if fields:
        return _invalid(fields)
    if get_by_username(db, username) is not None:
        return error_response(409, "username_taken", "That username is taken.")

    user = User(username=username, password_hash=hash_password(body.password), role="student",
                declared_programs=[], is_demo=False, created_at=utcnow())
    db.add(user)
    try:
        db.commit()
    except IntegrityError:  # two sign-ups raced for the same name
        db.rollback()
        return error_response(409, "username_taken", "That username is taken.")
    start_session(db, user, response, request.app.state.settings)
    return me(user)


@router.get("/api/demo-accounts", response_model=DemoAccounts)
def demo_accounts(db: Db) -> DemoAccounts:
    """Deliberately public (docs/spec.md, Data model → Seed data): demo students can see only
    their own synthetic data."""
    return DemoAccounts(password=demo_password(),
                        accounts=[DemoAccount(username=u) for u in demo_usernames(db)])


@router.post("/api/auth/signin", response_model=Me)
def signin(body: Credentials, request: Request, response: Response, db: Db):
    limits = request.app.state.limits
    ip = client_ip(request)
    username = normalize_username(body.username)
    if limits.signin_attempts.full(ip) or limits.failed_signins.full(username):
        return error_response(429, "rate_limited", TOO_MANY)  # even with the right password
    limits.signin_attempts.hit(ip)

    user = get_by_username(db, username)
    if not verify_password(user, body.password):  # always one argon2 check, user or not
        limits.failed_signins.hit(username)
        return error_response(401, "wrong_credentials", WRONG)
    assert user is not None
    delete_expired_sessions(db)
    start_session(db, user, response, request.app.state.settings)
    return me(user)


# --- signed in ------------------------------------------------------------------------------


@router.post("/api/auth/signout", status_code=204, response_class=Response)
def signout(_: CurrentUser, request: Request, db: Db) -> Response:
    response = Response(status_code=204)
    end_session(db, request, response)
    return response


profile = APIRouter(dependencies=[Depends(current_user)])


@profile.get("/api/me", response_model=Me,
             dependencies=[Depends(require_role("student", "admin"))])
def get_me(user: CurrentUser) -> Me:
    return me(user)


@profile.put("/api/me/declared-programs", response_model=Me,
             dependencies=[Depends(require_role("student"))])
def put_declared_programs(body: DeclaredProgramsIn, user: CurrentUser, db: Db):
    names = body.names
    if len(names) > 3:
        return _invalid({"names": "Choose at most 3 programs."})
    if len(set(names)) != len(names):
        return _invalid({"names": "Each program can be chosen once."})
    unknown = [n for n in names if n not in program_names()]
    if unknown:
        return _invalid({"names": f"Not a program name: {unknown[0]}"})
    db_user = db.get(User, user.id)
    assert db_user is not None
    db_user.declared_programs = list(names)
    db.commit()
    return me(db_user)


@profile.get("/api/program-names", response_model=list[ProgramName],
             dependencies=[Depends(require_role("student", "admin"))])
def get_program_names(db: Db) -> list[ProgramName]:
    rows = db.execute(text(
        "SELECT JSON_UNQUOTE(JSON_EXTRACT(document, '$.program.declared_name')) AS name, "
        "program_slug FROM rule_versions WHERE status = 'published' AND kind = 'program'"
    )).all()
    slug_by_name = {name: slug for name, slug in rows}
    return [ProgramName(name=n, slug=slug_by_name.get(n)) for n in program_names()]
