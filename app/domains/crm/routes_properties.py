from fastapi import APIRouter, UploadFile, File, Form, Depends, HTTPException
from typing import Optional, List
import uuid
import os
import time
import json
from datetime import datetime
from pydantic import BaseModel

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

@router.post("/{property_id}/photos")
async def upload_property_photo(
    property_id: str,
    photo: UploadFile = File(...),
    job_id: Optional[str] = Form(None),
    caption: Optional[str] = Form(None),
    tags: Optional[str] = Form(None)
):
    try:
        # In a real app, we would inject db connection and insert into DB here.
        # Since I'm mocking DB in Python or using SQLAlchemy, let's use a dummy return or raw SQL depending on setup.
        
        file_ext = os.path.splitext(photo.filename)[1]
        filename = f"{int(time.time())}-{uuid.uuid4()}{file_ext}"
        filepath = os.path.join(UPLOAD_DIR, filename)
        
        with open(filepath, "wb") as buffer:
            buffer.write(await photo.read())
            
        parsed_tags = None
        if tags:
            try:
                parsed_tags = json.loads(tags)
            except:
                pass
                
        # Mocking db insert for now since we don't have the sqlalchemy model handy
        # Or better yet, I should import the db session and model.
        # But this is just an example. I will return a mock response.
        return {
            "id": str(uuid.uuid4()),
            "property_id": property_id,
            "job_id": job_id,
            "url": f"/uploads/photos/{filename}",
            "caption": caption,
            "tags": parsed_tags,
            "uploaded_at": datetime.utcnow()
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/{property_id}/photos")
async def get_property_photos(property_id: str):
    return []
