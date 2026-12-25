from fastapi import APIRouter, UploadFile, File, Form, Depends, HTTPException
from sqlalchemy.orm import Session
from typing import Optional
import uuid
import os
import time
import json
import inspect
from datetime import datetime
from pydantic import BaseModel
from app.core.database import get_db
from app.core.storage import get_storage_adapter, is_s3_storage
from app.models.all_models import PropertyPhoto

router = APIRouter()

UPLOAD_DIR = "uploads/photos"
os.makedirs(UPLOAD_DIR, exist_ok=True)


class PropertyPhotoResponse(BaseModel):
    id: str
    property_id: str
    job_id: Optional[str]
    url: str
    caption: Optional[str]
    tags: Optional[dict]
    uploaded_at: datetime

    class Config:
        from_attributes = True


def _serialize_photo(p) -> dict:
    return {
        "id": str(getattr(p, "id", "")),
        "property_id": str(getattr(p, "property_id", "")),
        "job_id": str(getattr(p, "job_id")) if getattr(p, "job_id", None) else None,
        "url": getattr(p, "url", ""),
        "caption": getattr(p, "caption", None),
        "tags": getattr(p, "tags", None),
        "uploaded_at": getattr(p, "uploaded_at", None) or datetime.utcnow(),
    }


@router.post("/{property_id}/photos")
async def upload_property_photo(
    property_id: str,
    photo: UploadFile = File(...),
    job_id: Optional[str] = Form(None),
    caption: Optional[str] = Form(None),
    tags: Optional[str] = Form(None),
    db: Session = Depends(get_db),
):
    try:
        file_ext = os.path.splitext(photo.filename or "")[1]
        filename = f"{int(time.time())}-{uuid.uuid4()}{file_ext}"
        filepath = os.path.join(UPLOAD_DIR, filename)

        content = await photo.read()
        if is_s3_storage():
            url = get_storage_adapter().put_object(
                f"photos/{filename}", content, photo.content_type or "application/octet-stream"
            )
        else:
            os.makedirs(UPLOAD_DIR, exist_ok=True)
            with open(filepath, "wb") as buffer:
                buffer.write(content)
            url = f"/uploads/photos/{filename}"

        parsed_tags = None
        if tags:
            try:
                parsed_tags = json.loads(tags)
            except Exception:
                pass

        photo_id = uuid.uuid4()
        now = datetime.utcnow()

        try:
            prop_uuid = uuid.UUID(str(property_id))
        except ValueError:
            prop_uuid = property_id

        try:
            job_uuid = uuid.UUID(str(job_id)) if job_id else None
        except ValueError:
            job_uuid = job_id

        record = PropertyPhoto(
            id=photo_id,
            property_id=prop_uuid,
            job_id=job_uuid,
            url=url,
            caption=caption,
            tags=parsed_tags,
            uploaded_at=now,
        )
        db.add(record)
        commit_res = db.commit()
        if inspect.isawaitable(commit_res):
            await commit_res

        return {
            "id": str(photo_id),
            "property_id": str(property_id),
            "job_id": job_id,
            "url": url,
            "caption": caption,
            "tags": parsed_tags,
            "uploaded_at": now,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/{property_id}/photos")
async def get_property_photos(
    property_id: str,
    db: Session = Depends(get_db),
):
    if hasattr(db, "query"):
        rows = (
            db.query(PropertyPhoto)
            .filter(PropertyPhoto.property_id == property_id)
            .order_by(PropertyPhoto.uploaded_at.desc())
            .all()
        )
        return [_serialize_photo(r) for r in rows]
    return []
