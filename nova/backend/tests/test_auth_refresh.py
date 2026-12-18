import pytest
from sqlalchemy import select

from app.core.security import hash_password
from app.db.database import Base
from app.models.refresh_token import RefreshToken
from app.models.user import User


@pytest.mark.asyncio
async def test_sliding_refresh_token_rotation_and_logout_revocation(client, db_session):
    conn = await db_session.connection()
    await conn.run_sync(lambda sync_conn: Base.metadata.create_all(sync_conn, tables=[RefreshToken.__table__]))

    test_email = "sliding.session.test@personalizacionesbravo.com"
    test_password = "PasswordSeguro2026!"
    created_user = None

    try:
        created_user = User(
            name="Operador Sliding Test",
            email=test_email,
            hashed_password=hash_password(test_password),
            role="technician",
            system="bravo",
            is_active=True,
        )
        db_session.add(created_user)
        await db_session.commit()

        # 1. Login emite access_token + refresh_token
        login_res = await client.post(
            "/auth/login",
            json={"email": test_email, "password": test_password},
        )
        assert login_res.status_code == 200
        tokens1 = login_res.json()
        assert tokens1["access_token"]
        assert tokens1["refresh_token"]

        # 2. Un access_token NO puede usarse como refresh_token
        bad_refresh = await client.post(
            "/auth/refresh",
            json={"refresh_token": tokens1["access_token"]},
        )
        assert bad_refresh.status_code == 401

        # 3. Renovar sesión -> devuelve nuevo par y rota el refresh anterior
        refresh_res = await client.post(
            "/auth/refresh",
            json={"refresh_token": tokens1["refresh_token"]},
        )
        assert refresh_res.status_code == 200
        tokens2 = refresh_res.json()
        assert tokens2["access_token"]
        assert tokens2["refresh_token"] != tokens1["refresh_token"]

        # El nuevo access_token funciona en /auth/me
        me_res = await client.get(
            "/auth/me",
            headers={"Authorization": f"Bearer {tokens2['access_token']}"},
        )
        assert me_res.status_code == 200
        assert me_res.json()["email"] == test_email

        # 4. Reutilizar el refresh_token ya rotado falla con 401
        replay_res = await client.post(
            "/auth/refresh",
            json={"refresh_token": tokens1["refresh_token"]},
        )
        assert replay_res.status_code == 401

        # 5. Logout revoca el refresh_token vigente
        logout_res = await client.post(
            "/auth/logout",
            json={"refresh_token": tokens2["refresh_token"]},
        )
        assert logout_res.status_code == 200

        after_logout = await client.post(
            "/auth/refresh",
            json={"refresh_token": tokens2["refresh_token"]},
        )
        assert after_logout.status_code == 401

    finally:
        if created_user is not None:
            u = (await db_session.execute(select(User).where(User.id == created_user.id))).scalar_one_or_none()
            if u:
                await db_session.delete(u)
            await db_session.commit()
