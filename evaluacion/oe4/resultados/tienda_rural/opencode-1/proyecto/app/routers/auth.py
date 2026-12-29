"""Creación de la primera cuenta, inicio y cierre de sesión."""

from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Response, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..config import TOKEN_EXPIRES_DAYS, utcnow
from ..database import get_db
from ..deps import AuthContext, get_auth_context
from ..models import AuthToken, User
from ..schemas import (
    AuthStatus,
    LoginRequest,
    PasswordChange,
    TokenResponse,
    UserCreate,
    UserOut,
)
from ..security import generate_token, hash_password, verify_password

router = APIRouter(prefix="/auth", tags=["Autenticación"])


def _issue_token(db: Session, user: User) -> tuple[str, object]:
    raw_token, digest = generate_token()
    expires_at = utcnow() + timedelta(days=TOKEN_EXPIRES_DAYS)
    db.add(
        AuthToken(
            user_id=user.id,
            token_hash=digest,
            expires_at=expires_at,
        )
    )
    return raw_token, expires_at


def _token_response(db: Session, user: User) -> TokenResponse:
    raw_token, expires_at = _issue_token(db, user)
    db.commit()
    return TokenResponse(
        access_token=raw_token,
        token_type="bearer",
        expires_at=expires_at,
        user=UserOut.model_validate(user),
    )


def _authenticate(db: Session, username: str, password: str) -> TokenResponse:
    normalized = username.strip().lower()
    user = db.scalar(select(User).where(User.username == normalized))
    if user is None or not verify_password(password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Usuario o contraseña incorrectos.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="La cuenta está desactivada.",
        )
    # Limpieza oportunista de tokens vencidos.
    db.execute(delete(AuthToken).where(AuthToken.expires_at < utcnow()))
    return _token_response(db, user)


@router.get(
    "/status",
    response_model=AuthStatus,
    summary="Indica si hace falta crear la primera cuenta",
)
def auth_status(db: Session = Depends(get_db)) -> AuthStatus:
    total = db.scalar(select(func.count(User.id))) or 0
    return AuthStatus(needs_setup=total == 0)


@router.post(
    "/setup",
    response_model=TokenResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Crea la primera cuenta del sistema",
    description=(
        "Solo funciona cuando no existe ninguna cuenta. Todos los usuarios del "
        "sistema tienen los mismos permisos."
    ),
)
def setup_account(
    payload: UserCreate, db: Session = Depends(get_db)
) -> TokenResponse:
    total = db.scalar(select(func.count(User.id))) or 0
    if total > 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "Ya existe al menos una cuenta. Inicie sesión y cree las demás "
                "cuentas desde POST /users."
            ),
        )
    user = User(
        username=payload.username,
        full_name=payload.full_name,
        password_hash=hash_password(payload.password),
    )
    db.add(user)
    try:
        db.flush()
        return _token_response(db, user)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="El nombre de usuario ya existe.",
        ) from exc


@router.post(
    "/login",
    response_model=TokenResponse,
    summary="Inicia sesión (JSON)",
)
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
    return _authenticate(db, payload.username, payload.password)


@router.post(
    "/token",
    response_model=TokenResponse,
    summary="Inicia sesión (formulario OAuth2)",
    description=(
        "Variante con formulario `username`/`password`, compatible con el botón "
        "Authorize de Swagger."
    ),
)
def login_form(
    form: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
) -> TokenResponse:
    return _authenticate(db, form.username, form.password)


@router.get(
    "/me",
    response_model=UserOut,
    summary="Datos de la cuenta autenticada",
)
def me(context: AuthContext = Depends(get_auth_context)) -> User:
    return context.user


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Cierra la sesión actual",
)
def logout(
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> Response:
    db.delete(context.token)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/change-password",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Cambia la contraseña de la cuenta autenticada",
)
def change_password(
    payload: PasswordChange,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> Response:
    user = context.user
    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="La contraseña actual no es correcta.",
        )
    user.password_hash = hash_password(payload.new_password)
    db.execute(
        delete(AuthToken).where(
            AuthToken.user_id == user.id,
            AuthToken.id != context.token.id,
        )
    )
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
