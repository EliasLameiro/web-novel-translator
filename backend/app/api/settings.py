import httpx
from fastapi import APIRouter, HTTPException
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import DbSession
from app.models import EngineProfile, SiteCredential
from app.schemas import CredentialIn, CredentialOut, EngineIn, EngineOut, EngineUpdate, SettingsIn
from app.security import encrypt
from app.services.library import get_setting, set_setting
from app.sources.http import parse_cookies
from app.translation.engines import build_engine
from app.translation.engines.ollama import list_ollama_models

router = APIRouter(tags=["settings"])


def _profile_or_404(db: Session, engine_id: int) -> EngineProfile:
    profile = db.get(EngineProfile, engine_id)
    if profile is None:
        raise HTTPException(404, "Motor no encontrado")
    return profile


@router.get("/status")
def status(db: DbSession):
    profile = db.scalar(select(EngineProfile).where(EngineProfile.is_default).limit(1))
    if profile is None:
        return {"engine": None, "ok": False, "detail": "No hay motor configurado"}
    return {"engine": profile.name, **build_engine(profile).health()}


@router.get("/settings")
def read_settings(db: DbSession):
    return {"check_interval_hours": get_setting(db, "check_interval_hours")}


@router.put("/settings")
def write_settings(body: SettingsIn, db: DbSession):
    set_setting(db, "check_interval_hours", body.check_interval_hours)
    db.commit()
    return body


@router.get("/engines", response_model=list[EngineOut])
def list_engines(db: DbSession):
    return list(db.scalars(select(EngineProfile).order_by(EngineProfile.id)))


@router.get("/engines/ollama/models")
def ollama_models():
    try:
        return {"models": list_ollama_models()}
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(502, f"Ollama no responde: {exc}") from exc


@router.post("/engines", response_model=EngineOut, status_code=201)
def create_engine(body: EngineIn, db: DbSession):
    profile = EngineProfile(
        name=body.name,
        kind=body.kind,
        model=body.model,
        base_url=body.base_url or None,
        api_key_encrypted=encrypt(body.api_key) if body.api_key else None,
        options=body.options,
    )
    db.add(profile)
    try:
        db.commit()
    except IntegrityError as exc:
        raise HTTPException(409, "Ya hay un motor con ese nombre") from exc
    return profile


@router.patch("/engines/{engine_id}", response_model=EngineOut)
def update_engine(engine_id: int, body: EngineUpdate, db: DbSession):
    profile = _profile_or_404(db, engine_id)
    changes = body.model_dump(exclude_unset=True)
    api_key = changes.pop("api_key", None)
    if api_key:  # vacía: se conserva la actual
        profile.api_key_encrypted = encrypt(api_key)
    for field, value in changes.items():
        setattr(profile, field, value or None if field == "base_url" else value)
    try:
        db.commit()
    except IntegrityError as exc:
        raise HTTPException(409, "Ya hay un motor con ese nombre") from exc
    return profile


@router.delete("/engines/{engine_id}", status_code=204)
def delete_engine(engine_id: int, db: DbSession):
    profile = _profile_or_404(db, engine_id)
    if profile.is_default:
        raise HTTPException(409, "No se puede borrar el motor predeterminado")
    db.delete(profile)
    db.commit()


@router.post("/engines/{engine_id}/default", response_model=EngineOut)
def make_default(engine_id: int, db: DbSession):
    profile = _profile_or_404(db, engine_id)
    db.execute(update(EngineProfile).values(is_default=False))
    profile.is_default = True
    db.commit()
    return profile


@router.post("/engines/{engine_id}/test")
def test_engine(engine_id: int, db: DbSession):
    return build_engine(_profile_or_404(db, engine_id)).health()


@router.get("/credentials", response_model=list[CredentialOut])
def list_credentials(db: DbSession):
    return list(db.scalars(select(SiteCredential).order_by(SiteCredential.domain)))


@router.put("/credentials", response_model=CredentialOut)
def save_credential(body: CredentialIn, db: DbSession):
    domain = body.domain.strip().lower().removeprefix("https://").removeprefix("http://").split("/")[0]
    try:
        if not parse_cookies(body.cookies):
            raise ValueError
    except (ValueError, TypeError, KeyError) as exc:
        raise HTTPException(400, "No se reconocen las cookies. Usa 'a=b; c=d' o el JSON exportado.") from exc
    credential = db.scalar(select(SiteCredential).where(SiteCredential.domain == domain))
    if credential is None:
        credential = SiteCredential(domain=domain, cookies_encrypted=encrypt(body.cookies))
        db.add(credential)
    else:
        credential.cookies_encrypted = encrypt(body.cookies)
    db.commit()
    return credential


@router.delete("/credentials/{credential_id}", status_code=204)
def delete_credential(credential_id: int, db: DbSession):
    credential = db.get(SiteCredential, credential_id)
    if credential is None:
        raise HTTPException(404, "Credencial no encontrada")
    db.delete(credential)
    db.commit()
