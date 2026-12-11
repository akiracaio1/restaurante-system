import hashlib
import secrets
from datetime import datetime
from typing import List

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from auth import get_current_user
from database import get_db
import models
import schemas

router = APIRouter()

MAX_ACTIVE_KEYS = 5


def hash_key(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def _to_response(k: models.ApiKey) -> dict:
    return {
        "id": k.id, "name": k.name, "key_prefix": k.key_prefix, "created_at": k.created_at,
        "last_used_at": k.last_used_at, "revoked_at": k.revoked_at, "active": k.revoked_at is None, "scope": k.scope,
    }


@router.get("/", response_model=List[schemas.ApiKeyResponse])
async def list_keys(
    db: AsyncSession = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    rows = await db.execute(
        select(models.ApiKey).where(models.ApiKey.user_id == current_user.account_id).order_by(models.ApiKey.created_at.desc())
    )
    return [_to_response(k) for k in rows.scalars().all()]


@router.post("/", response_model=schemas.ApiKeyCreated, status_code=201)
async def create_key(
    data: schemas.ApiKeyCreate,
    db: AsyncSession = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    active = (await db.execute(
        select(models.ApiKey).where(models.ApiKey.user_id == current_user.account_id, models.ApiKey.revoked_at.is_(None))
    )).scalars().all()
    if len(active) >= MAX_ACTIVE_KEYS:
        raise HTTPException(400, f"Limite de {MAX_ACTIVE_KEYS} chaves ativas. Revogue alguma antes de criar outra.")
    key = "rp_" + secrets.token_urlsafe(32)
    row = models.ApiKey(
        user_id=current_user.account_id, created_by=current_user.id, name=data.name.strip(),
        key_prefix=key[:11], key_hash=hash_key(key), scope=data.scope,
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return {**_to_response(row), "key": key}


@router.delete("/{key_id}", status_code=204)
async def revoke_key(
    key_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    row = (await db.execute(
        select(models.ApiKey).where(models.ApiKey.id == key_id, models.ApiKey.user_id == current_user.account_id)
    )).scalar_one_or_none()
    if not row:
        raise HTTPException(404, "Chave não encontrada")
    if row.revoked_at is None:
        row.revoked_at = datetime.utcnow()
        await db.commit()
