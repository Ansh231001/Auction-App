from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import get_db
from app.models import Team, TeamMember, User, UserRole
from app.schemas import LoginRequest, TokenResponse, UserCreateRequest, UserOut
from app.security import (
    create_access_token,
    get_current_user,
    hash_password,
    require_admin,
    verify_password,
)

router = APIRouter(prefix="/api", tags=["auth"])


async def _serialize_user(db: AsyncSession, user: User) -> UserOut:
    tm_res = await db.execute(
        select(TeamMember, Team)
        .join(Team, Team.id == TeamMember.team_id)
        .where(TeamMember.user_id == user.id)
        .limit(1)
    )
    row = tm_res.first()
    team_id: Optional[str] = row[1].id if row else None
    team_name: Optional[str] = row[1].name if row else None
    return UserOut(
        id=user.id,
        username=user.username,
        email=user.email,
        full_name=user.full_name,
        role=user.role.value,
        is_active=user.is_active,
        assigned_team_id=team_id,
        assigned_team_name=team_name,
    )


@router.post("/auth/login", response_model=TokenResponse)
async def login(req: LoginRequest, db: AsyncSession = Depends(get_db)):
    user = (
        await db.execute(select(User).where(User.username == req.username))
    ).scalar_one_or_none()
    if not user or not user.is_active or not verify_password(req.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid username or password")

    token = create_access_token(user.id, user.username, user.role.value)
    return TokenResponse(access_token=token, user=await _serialize_user(db, user))


@router.get("/auth/me", response_model=UserOut)
async def me(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await _serialize_user(db, user)


@router.get("/users", response_model=List[UserOut])
async def list_users(
    role: Optional[str] = None,
    _: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(User).order_by(User.role.asc(), User.username.asc())
    if role:
        stmt = stmt.where(User.role == UserRole(role))
    users = (await db.execute(stmt)).scalars().all()
    return [await _serialize_user(db, u) for u in users]


@router.post("/users", response_model=UserOut, status_code=status.HTTP_201_CREATED)
async def create_user(
    req: UserCreateRequest,
    _: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    existing = (await db.execute(select(User).where(User.username == req.username))).scalar_one_or_none()
    if existing:
        raise HTTPException(status_code=409, detail="Username already exists")
    if req.email:
        existing_email = (await db.execute(select(User).where(User.email == req.email))).scalar_one_or_none()
        if existing_email:
            raise HTTPException(status_code=409, detail="Email already exists")

    user = User(
        username=req.username,
        email=req.email,
        password_hash=hash_password(req.password),
        full_name=req.full_name,
        role=UserRole(req.role),
        is_active=True,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return await _serialize_user(db, user)
