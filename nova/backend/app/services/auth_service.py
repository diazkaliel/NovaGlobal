from datetime import datetime, timedelta, timezone
import uuid
from fastapi import HTTPException, status
from jose import JWTError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import create_token, decode_token, hash_password, verify_password
from app.core.settings import settings
from app.models.refresh_token import RefreshToken
from app.models.user import User
from app.schemas.auth import TokenResponse
from app.schemas.user import UserAdminCreate, UserCreate


async def register_user(db: AsyncSession, data: UserCreate, default_role: str = "technician") -> User:
    """
    Crea un nuevo usuario mediante autoregistro público.
    Por seguridad (Principio de Menor Privilegio), el rol siempre se fija a técnico
    y nunca se toma de entradas no confiables del cliente.
    """
    result = await db.execute(select(User).where(User.email == data.email))
    if result.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El email ya está registrado"
        )

    user = User(
        name=data.name,
        email=data.email,
        hashed_password=hash_password(data.password),
        role=default_role,
    )

    db.add(user)
    await db.commit()
    await db.refresh(user)
    return user


async def create_user_by_admin(db: AsyncSession, data: UserAdminCreate) -> User:
    """Crea un usuario permitiendo asignar roles específicos (solo invocable por administradores)."""
    result = await db.execute(select(User).where(User.email == data.email))
    if result.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El email ya está registrado"
        )

    user = User(
        name=data.name,
        email=data.email,
        hashed_password=hash_password(data.password),
        role=data.role,
    )

    db.add(user)
    await db.commit()
    await db.refresh(user)
    return user


async def _issue_token_pair(db: AsyncSession, user: User) -> TokenResponse:
    """Emite un par access + refresh token con JTI único persistido para rotación y revocación."""
    jti = uuid.uuid4().hex
    now = datetime.now(timezone.utc)
    refresh_expires = now + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)

    access_token = create_token({
        "sub": str(user.id),
        "user_id": user.id,
        "role": user.role,
        "system": user.system,
    }, "access")
    refresh_token = create_token({
        "sub": str(user.id),
        "user_id": user.id,
        "jti": jti,
    }, "refresh")

    db.add(
        RefreshToken(
            user_id=user.id,
            jti=jti,
            expires_at=refresh_expires,
        )
    )
    await db.commit()

    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
    )


async def login_user(db: AsyncSession, email: str, password: str) -> TokenResponse:
    """Verifica credenciales y retorna tokens JWT firmados."""
    result = await db.execute(select(User).where(User.email == email))
    user = result.scalar_one_or_none()

    if not user or not verify_password(password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Credenciales incorrectas"
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Usuario inactivo"
        )

    return await _issue_token_pair(db, user)


async def refresh_user_session(db: AsyncSession, raw_refresh_token: str) -> TokenResponse:
    """
    Valida un refresh token activo, rota el token anterior (revocándolo) y emite un
    nuevo par de tokens deslizando la ventana de sesión otros REFRESH_TOKEN_EXPIRE_DAYS días.
    """
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Sesión expirada o inválida. Inicia sesión nuevamente.",
    )
    try:
        payload = decode_token(raw_refresh_token)
    except JWTError:
        raise unauthorized

    if payload.get("type") != "refresh":
        raise unauthorized

    user_id = payload.get("user_id")
    jti = payload.get("jti")
    if not user_id or not jti:
        raise unauthorized

    now = datetime.now(timezone.utc)
    stored = (
        await db.execute(
            select(RefreshToken).where(RefreshToken.jti == jti).with_for_update()
        )
    ).scalar_one_or_none()

    if stored is None or stored.user_id != int(user_id):
        raise unauthorized
    if stored.revoked_at is not None:
        raise unauthorized

    expires_at = stored.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if expires_at <= now:
        raise unauthorized

    user = (await db.execute(select(User).where(User.id == int(user_id)))).scalar_one_or_none()
    if not user or not user.is_active:
        stored.revoked_at = now
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Usuario inactivo",
        )

    # Rotación: invalidar el refresh token usado y emitir uno nuevo (ventana deslizante)
    stored.revoked_at = now
    return await _issue_token_pair(db, user)


async def revoke_refresh_token(db: AsyncSession, raw_refresh_token: str | None) -> None:
    """Revoca un refresh token al cerrar sesión sin fallar si ya expiró."""
    if not raw_refresh_token:
        return
    try:
        payload = decode_token(raw_refresh_token)
    except JWTError:
        return
    jti = payload.get("jti")
    if not jti:
        return
    stored = (
        await db.execute(select(RefreshToken).where(RefreshToken.jti == jti))
    ).scalar_one_or_none()
    if stored and stored.revoked_at is None:
        stored.revoked_at = datetime.now(timezone.utc)
        await db.commit()
