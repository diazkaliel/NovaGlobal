from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.database import get_db
from app.schemas.auth import LoginRequest, LogoutRequest, RefreshRequest, TokenResponse
from app.schemas.user import UserCreate, UserAdminCreate, UserResponse
from app.services.auth_service import (
    create_user_by_admin,
    login_user,
    refresh_user_session,
    register_user,
    revoke_refresh_token,
)
from app.core.dependencies import get_current_user, get_current_admin
from app.models.user import User

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
@router.post("/register/", response_model=UserResponse, status_code=status.HTTP_201_CREATED, include_in_schema=False)
async def register(
    data: UserCreate,
    db: AsyncSession = Depends(get_db),
    current_admin: User = Depends(get_current_admin),
):
    """Creación de usuarios autorizada para administradores."""
    return await register_user(db, data, default_role=data.role)


@router.post("/admin/users", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
@router.post("/admin/users/", response_model=UserResponse, status_code=status.HTTP_201_CREATED, include_in_schema=False)
async def create_user_as_admin(
    data: UserAdminCreate,
    db: AsyncSession = Depends(get_db),
    _admin: User = Depends(get_current_admin)
):
    """Creación de usuarios con roles específicos (exclusivo para administradores)."""
    return await create_user_by_admin(db, data)


@router.post("/login", response_model=TokenResponse)
@router.post("/login/", response_model=TokenResponse, include_in_schema=False)
async def login(
    data: LoginRequest,
    db: AsyncSession = Depends(get_db)
):
    """Inicio de sesión con emisión de JWT y refresh token persistente."""
    return await login_user(db, data.email, data.password)


@router.post("/refresh", response_model=TokenResponse)
@router.post("/refresh/", response_model=TokenResponse, include_in_schema=False)
async def refresh_session(
    data: RefreshRequest,
    db: AsyncSession = Depends(get_db),
):
    """Renueva silenciosamente el access_token y rota el refresh_token (sesión deslizante)."""
    return await refresh_user_session(db, data.refresh_token)


@router.post("/logout")
@router.post("/logout/", include_in_schema=False)
async def logout(
    data: LogoutRequest,
    db: AsyncSession = Depends(get_db),
):
    """Revoca el refresh token actual en base de datos."""
    await revoke_refresh_token(db, data.refresh_token)
    return {"status": "logged_out"}


@router.get("/me", response_model=UserResponse)
@router.get("/me/", response_model=UserResponse, include_in_schema=False)
async def me(current_user: User = Depends(get_current_user)):
    """Retorna el perfil del usuario autenticado."""
    return current_user
