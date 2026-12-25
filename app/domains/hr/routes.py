from fastapi import APIRouter, Depends, UploadFile, File, Form, Request, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from sqlalchemy.orm import selectinload
from app.core.database import get_db
from app.models.all_models import User, UserRole, EmployeeCertification, TrainingCourse, Commission, EmployeeOnboardingTask, EmployeeDocument
from datetime import datetime
import os, uuid

router = APIRouter()

UPLOAD_DIR = os.path.join(os.getcwd(), 'uploads', 'onboarding')
os.makedirs(UPLOAD_DIR, exist_ok=True)


@router.get("/staff")
async def get_staff(request: Request, db: AsyncSession = Depends(get_db)):
    internal_roles = [UserRole.SUPER_ADMIN, UserRole.DISPATCHER, UserRole.TECHNICIAN,
                      UserRole.DOOR_TO_DOOR_SALES, UserRole.CUSTOMER_SERVICE_REP, UserRole.MANAGER]
    result = await db.execute(
        select(User).where(User.role.in_(internal_roles), User.tenant_id == request.state.tenant_id).options(
            selectinload(User.certifications).selectinload(EmployeeCertification.course),
            selectinload(User.commissions),
        )
    )
    users = result.scalars().all()
    return [
        {
            "id": str(u.id),
            "email": u.email,
            "role": u.role.value if u.role else None,
            "certifications": [
                {"id": str(c.id), "course": c.course.title if c.course else None, "status": c.status, "expiresAt": str(c.expires_at) if c.expires_at else None}
                for c in (u.certifications or [])
            ],
            "totalCommissions": float(sum(c.amount for c in (u.commissions or []) if not c.is_clawed_back)),
        }
        for u in users
    ]


@router.get("/courses")
async def get_courses(request: Request, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(TrainingCourse).where(TrainingCourse.tenant_id == request.state.tenant_id))
    courses = result.scalars().all()
    return [
        {"id": str(c.id), "title": c.title, "description": c.description, "isMandatory": c.is_mandatory, "validityMonths": c.validity_months}
        for c in courses
    ]


@router.post("/certifications")
async def assign_certification(request: Request, user_id: str = Form(...), course_id: str = Form(...), db: AsyncSession = Depends(get_db)):
    user = (await db.execute(select(User.id).where(User.id == user_id, User.tenant_id == request.state.tenant_id))).scalar_one_or_none()
    course = (await db.execute(select(TrainingCourse.id).where(TrainingCourse.id == course_id, TrainingCourse.tenant_id == request.state.tenant_id))).scalar_one_or_none()
    if not user or not course:
        raise HTTPException(404, 'User or course not found')
    cert = EmployeeCertification(
        user_id=user_id,
        course_id=course_id,
        completed_at=datetime.utcnow(),
        status='active'
    )
    db.add(cert)
    await db.commit()
    await db.refresh(cert)
    return {"id": str(cert.id), "status": "active"}


@router.get("/onboarding/{user_id}/tasks")
async def get_onboarding_tasks(user_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(EmployeeOnboardingTask).where(EmployeeOnboardingTask.user_id == user_id, EmployeeOnboardingTask.user.has(User.tenant_id == request.state.tenant_id)).options(
            selectinload(EmployeeOnboardingTask.checklist),
            selectinload(EmployeeOnboardingTask.documents),
        )
    )
    tasks = result.scalars().all()
    return [
        {
            "id": str(t.id),
            "taskName": t.checklist.task_name if t.checklist else None,
            "requiresDocument": t.checklist.requires_document if t.checklist else False,
            "status": t.status,
            "completedAt": str(t.completed_at) if t.completed_at else None,
            "documents": [{"id": str(d.id), "type": d.document_type, "path": d.file_path} for d in (t.documents or [])],
        }
        for t in tasks
    ]


@router.post("/onboarding/upload")
async def upload_document(
    request: Request,
    user_id: str = Form(...),
    task_id: str = Form(None),
    document_type: str = Form(...),
    document: UploadFile = File(...),
    db: AsyncSession = Depends(get_db)
):
    owner = (await db.execute(select(User.id).where(User.id == user_id, User.tenant_id == request.state.tenant_id))).scalar_one_or_none()
    if not owner:
        raise HTTPException(404, 'User not found')
    if task_id and not (await db.execute(select(EmployeeOnboardingTask.id).where(EmployeeOnboardingTask.id == task_id, EmployeeOnboardingTask.user_id == user_id))).scalar_one_or_none():
        raise HTTPException(404, 'Task not found')
    filename = f"{uuid.uuid4()}{os.path.splitext(document.filename or '')[1]}"
    content = await document.read()
    from app.core.storage import get_storage_adapter, is_s3_storage
    if is_s3_storage():
        filepath = get_storage_adapter().put_object(
            f"onboarding/{filename}", content, document.content_type or "application/octet-stream"
        )
    else:
        os.makedirs(UPLOAD_DIR, exist_ok=True)
        filepath = os.path.join(UPLOAD_DIR, filename)
        with open(filepath, 'wb') as f:
            f.write(content)

    doc = EmployeeDocument(
        user_id=user_id,
        task_id=task_id,
        document_type=document_type,
        file_path=filepath,
    )
    db.add(doc)

    if task_id:
        result = await db.execute(select(EmployeeOnboardingTask).where(EmployeeOnboardingTask.id == task_id))
        task = result.scalars().first()
        if task:
            task.status = 'completed'
            task.completed_at = datetime.utcnow()

    await db.commit()
    await db.refresh(doc)
    return {"success": True, "documentId": str(doc.id)}


@router.get('/documents/{document_id}/download')
async def download_document(document_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    from pathlib import Path
    from fastapi.responses import FileResponse
    try:
        identity = uuid.UUID(document_id)
    except ValueError:
        raise HTTPException(404, 'Document not found') from None
    doc = (await db.execute(select(EmployeeDocument).where(EmployeeDocument.id == identity, EmployeeDocument.user.has(User.tenant_id == request.state.tenant_id)))).scalars().first()
    if not doc:
        raise HTTPException(404, 'Document not found')
    from app.core.storage import get_storage_adapter, is_s3_storage
    if str(doc.file_path).startswith('s3://') or is_s3_storage():
        from fastapi.responses import Response
        payload = get_storage_adapter().get_object_bytes(doc.file_path)
        if payload is None:
            raise HTTPException(404, 'Document not found')
        return Response(
            content=payload,
            media_type='application/octet-stream',
            headers={'Cache-Control': 'no-store', 'Content-Disposition': 'attachment'},
        )
    path = Path(doc.file_path).resolve()
    roots = [Path(UPLOAD_DIR).resolve(), (Path(__file__).resolve().parents[2] / 'uploads').resolve()]
    if not any(path.is_relative_to(root) and path != root for root in roots) or not path.is_file():
        raise HTTPException(404, 'Document not found')
    return FileResponse(path, filename=path.name, media_type='application/octet-stream', headers={'Cache-Control':'no-store'})
