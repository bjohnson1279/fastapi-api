from fastapi import APIRouter, Depends, HTTPException, Query, Header, Request
from sqlalchemy.orm import Session, joinedload
from typing import List, Optional
from pydantic import BaseModel
from datetime import datetime
import uuid

from app.core.database import get_db, in_async_session, current_tenant_id
from app.models.all_models import (
    ChatConversation,
    ChatMessage,
    CannedResponse,
    ContactLog,
    Customer,
    User
)
from app.domains.comms.event_bus import event_bus

router = APIRouter(prefix="/comms/chat", tags=["Communications - Live Chat"])



# ── Pydantic Schemas ──
class CreateConversationRequest(BaseModel):
    customer_id: uuid.UUID
    subject: Optional[str] = "General Customer Inquiry"
    initial_message: Optional[str] = None
    sender_type: Optional[str] = "CUSTOMER"
    sender_name: Optional[str] = None


class SendMessageRequest(BaseModel):
    sender_type: Optional[str] = "CSR"
    sender_id: Optional[uuid.UUID] = None
    sender_name: Optional[str] = None
    message_text: str


class UpdateConversationRequest(BaseModel):
    status: Optional[str] = None
    assigned_csr_id: Optional[uuid.UUID] = None
    subject: Optional[str] = None


class CreateCannedResponseRequest(BaseModel):
    shortcut: str
    title: str
    category: Optional[str] = "GENERAL"
    content: str


# ── Route Handlers ──

@router.get("/conversations")
@in_async_session
def get_conversations(
    status: Optional[str] = None,
    customer_id: Optional[uuid.UUID] = None,
    assigned_csr_id: Optional[uuid.UUID] = None,
    request: Request = None,
    db: Session = Depends(get_db)
):
    """List conversations for tenant with customer info, unread count, and latest message."""
    tenant_id = uuid.UUID(request.state.tenant_id)

    query = db.query(ChatConversation).filter(ChatConversation.tenant_id == tenant_id)

    if status and status != "ALL":
        query = query.filter(ChatConversation.status == status)
    if customer_id:
        query = query.filter(ChatConversation.customer_id == customer_id)
    if assigned_csr_id:
        query = query.filter(ChatConversation.assigned_csr_id == assigned_csr_id)

    conversations = query.options(
        joinedload(ChatConversation.customer),
        joinedload(ChatConversation.assigned_csr)
    ).order_by(ChatConversation.last_message_at.desc()).all()

    results = []
    for conv in conversations:
        unread_count = db.query(ChatMessage).filter(
            ChatMessage.conversation_id == conv.id,
            ChatMessage.is_read == False,
            ChatMessage.sender_type == "CUSTOMER"
        ).count()

        latest_msg = db.query(ChatMessage).filter(
            ChatMessage.conversation_id == conv.id
        ).order_by(ChatMessage.created_at.desc()).first()

        results.append({
            "id": str(conv.id),
            "tenant_id": str(conv.tenant_id),
            "customer_id": str(conv.customer_id),
            "customer": {
                "id": str(conv.customer.id),
                "name": conv.customer.name,
            } if conv.customer else None,
            "assigned_csr_id": str(conv.assigned_csr_id) if conv.assigned_csr_id else None,
            "assigned_csr": {
                "id": str(conv.assigned_csr.id),
                "email": conv.assigned_csr.email,
                "role": conv.assigned_csr.role.value if hasattr(conv.assigned_csr.role, 'value') else str(conv.assigned_csr.role)
            } if conv.assigned_csr else None,
            "status": conv.status,
            "subject": conv.subject,
            "unread_count": unread_count,
            "unreadCount": unread_count,
            "last_message_at": conv.last_message_at.isoformat() if conv.last_message_at else None,
            "lastMessageAt": conv.last_message_at.isoformat() if conv.last_message_at else None,
            "lastMessage": {
                "id": str(latest_msg.id),
                "sender_type": latest_msg.sender_type,
                "senderType": latest_msg.sender_type,
                "message_text": latest_msg.message_text,
                "messageText": latest_msg.message_text,
                "created_at": latest_msg.created_at.isoformat() if latest_msg.created_at else None
            } if latest_msg else None,
            "created_at": conv.created_at.isoformat() if conv.created_at else None
        })

    return results


@router.get("/conversations/{conversation_id}")
@in_async_session
def get_conversation(
    conversation_id: uuid.UUID,
    request: Request = None,
    db: Session = Depends(get_db)
):
    """Get single conversation with full message history, marking customer messages as read."""
    tenant_id = uuid.UUID(request.state.tenant_id)

    conv = db.query(ChatConversation).filter(
        ChatConversation.id == conversation_id,
        ChatConversation.tenant_id == tenant_id
    ).options(
        joinedload(ChatConversation.customer),
        joinedload(ChatConversation.assigned_csr),
        joinedload(ChatConversation.messages)
    ).first()

    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")

    # Mark unread customer messages as read
    db.query(ChatMessage).filter(
        ChatMessage.conversation_id == conversation_id,
        ChatMessage.is_read == False,
        ChatMessage.sender_type == "CUSTOMER"
    ).update({"is_read": True})
    db.commit()

    return {
        "id": str(conv.id),
        "tenant_id": str(conv.tenant_id),
        "customer_id": str(conv.customer_id),
        "customer": {
            "id": str(conv.customer.id),
            "name": conv.customer.name,
        } if conv.customer else None,
        "assigned_csr_id": str(conv.assigned_csr_id) if conv.assigned_csr_id else None,
        "assigned_csr": {
            "id": str(conv.assigned_csr.id),
            "email": conv.assigned_csr.email,
        } if conv.assigned_csr else None,
        "status": conv.status,
        "subject": conv.subject,
        "last_message_at": conv.last_message_at.isoformat() if conv.last_message_at else None,
        "lastMessageAt": conv.last_message_at.isoformat() if conv.last_message_at else None,
        "messages": [
            {
                "id": str(m.id),
                "conversation_id": str(m.conversation_id),
                "conversationId": str(m.conversation_id),
                "sender_type": m.sender_type,
                "senderType": m.sender_type,
                "sender_id": str(m.sender_id) if m.sender_id else None,
                "senderId": str(m.sender_id) if m.sender_id else None,
                "sender_name": m.sender_name,
                "senderName": m.sender_name,
                "message_text": m.message_text,
                "messageText": m.message_text,
                "is_read": m.is_read,
                "isRead": m.is_read,
                "created_at": m.created_at.isoformat() if m.created_at else None,
                "createdAt": m.created_at.isoformat() if m.created_at else None
            }
            for m in sorted(conv.messages, key=lambda x: x.created_at or datetime.min)
        ]
    }


@router.post("/conversations")
@in_async_session
def create_conversation(
    req: CreateConversationRequest,
    request: Request = None,
    db: Session = Depends(get_db)
):
    """Start a new chat conversation and optionally send initial message with contact_logs persistence."""
    tenant_id = uuid.UUID(request.state.tenant_id)

    customer = db.query(Customer).filter(Customer.id == req.customer_id, Customer.user.has(User.tenant_id == tenant_id)).first()
    if not customer:
        raise HTTPException(status_code=404, detail="Customer not found")

    conv = ChatConversation(
        tenant_id=tenant_id,
        customer_id=req.customer_id,
        subject=req.subject or "General Customer Inquiry",
        status="WAITING_ON_AGENT",
        last_message_at=datetime.utcnow()
    )
    db.add(conv)
    db.flush()

    created_msg_dict = None
    if req.initial_message:
        sender_name = req.sender_name or customer.name
        msg = ChatMessage(
            tenant_id=tenant_id,
            conversation_id=conv.id,
            sender_type=req.sender_type or "CUSTOMER",
            sender_name=sender_name,
            message_text=req.initial_message.strip()
        )
        db.add(msg)
        db.flush()

        # Persist to contact_logs
        contact_log = ContactLog(
            tenant_id=tenant_id,
            customer_id=req.customer_id,
            channel="CHAT",
            direction="INBOUND" if req.sender_type == "CUSTOMER" else "OUTBOUND",
            summary=req.initial_message.strip()
        )
        db.add(contact_log)

        created_msg_dict = {
            "id": str(msg.id),
            "conversation_id": str(conv.id),
            "conversationId": str(conv.id),
            "sender_type": msg.sender_type,
            "senderType": msg.sender_type,
            "sender_name": msg.sender_name,
            "senderName": msg.sender_name,
            "message_text": msg.message_text,
            "messageText": msg.message_text,
            "created_at": msg.created_at.isoformat() if msg.created_at else None
        }

        event_bus.broadcast_sync("chat_message", {
            "conversationId": str(conv.id),
            "message": created_msg_dict
        }, str(tenant_id))

    db.commit()
    db.refresh(conv)

    conv_dict = {
        "id": str(conv.id),
        "tenant_id": str(conv.tenant_id),
        "customer_id": str(conv.customer_id),
        "subject": conv.subject,
        "status": conv.status,
        "last_message_at": conv.last_message_at.isoformat() if conv.last_message_at else None,
        "initialMessage": created_msg_dict
    }

    event_bus.broadcast_sync("conversation_created", {"conversation": conv_dict}, str(tenant_id))

    return conv_dict


@router.post("/conversations/{conversation_id}/messages")
@in_async_session
def send_message(
    conversation_id: uuid.UUID,
    req: SendMessageRequest,
    request: Request = None,
    db: Session = Depends(get_db)
):
    """Send a message, write to contact_logs, and broadcast SSE event."""
    tenant_id = uuid.UUID(request.state.tenant_id)

    conv = db.query(ChatConversation).filter(
        ChatConversation.id == conversation_id,
        ChatConversation.tenant_id == tenant_id
    ).options(joinedload(ChatConversation.customer)).first()

    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")

    if not req.message_text or not req.message_text.strip():
        raise HTTPException(status_code=400, detail="message_text cannot be empty")

    sender_name = req.sender_name or ("Customer Support" if req.sender_type == "CSR" else conv.customer.name)

    # 1. Create message
    msg = ChatMessage(
        tenant_id=tenant_id,
        conversation_id=conversation_id,
        sender_type=req.sender_type or "CSR",
        sender_id=uuid.UUID(request.state.user_id) if req.sender_type == "CSR" else None,
        sender_name=sender_name,
        message_text=req.message_text.strip(),
        is_read=False
    )
    db.add(msg)

    # 2. Update conversation
    new_status = "WAITING_ON_AGENT" if req.sender_type == "CUSTOMER" else "WAITING_ON_CUSTOMER"
    conv.last_message_at = datetime.utcnow()
    conv.status = "OPEN" if conv.status == "RESOLVED" else new_status
    if req.sender_type == "CSR" and req.sender_id and not conv.assigned_csr_id:
        conv.assigned_csr_id = uuid.UUID(request.state.user_id)

    # 3. Persist to contact_logs
    contact_log = ContactLog(
        tenant_id=tenant_id,
        customer_id=conv.customer_id,
        user_id=req.sender_id if req.sender_type == "CSR" else None,
        channel="CHAT",
        direction="INBOUND" if req.sender_type == "CUSTOMER" else "OUTBOUND",
        summary=req.message_text.strip()
    )
    db.add(contact_log)

    db.commit()
    db.refresh(msg)

    msg_dict = {
        "id": str(msg.id),
        "conversation_id": str(conversation_id),
        "conversationId": str(conversation_id),
        "sender_type": msg.sender_type,
        "senderType": msg.sender_type,
        "sender_id": str(msg.sender_id) if msg.sender_id else None,
        "senderId": str(msg.sender_id) if msg.sender_id else None,
        "sender_name": msg.sender_name,
        "senderName": msg.sender_name,
        "message_text": msg.message_text,
        "messageText": msg.message_text,
        "is_read": msg.is_read,
        "isRead": msg.is_read,
        "created_at": msg.created_at.isoformat() if msg.created_at else None,
        "createdAt": msg.created_at.isoformat() if msg.created_at else None
    }

    event_bus.broadcast_sync("chat_message", {
        "conversationId": str(conversation_id),
        "message": msg_dict
    }, str(tenant_id))

    return msg_dict


@router.patch("/conversations/{conversation_id}")
@in_async_session
def update_conversation(
    conversation_id: uuid.UUID,
    req: UpdateConversationRequest,
    request: Request = None,
    db: Session = Depends(get_db)
):
    """Update status or assigned CSR for a conversation."""
    tenant_id = uuid.UUID(request.state.tenant_id)

    conv = db.query(ChatConversation).filter(
        ChatConversation.id == conversation_id,
        ChatConversation.tenant_id == tenant_id
    ).first()

    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")

    if req.status:
        conv.status = req.status
    if req.assigned_csr_id is not None:
        if not db.query(User).filter(User.id == req.assigned_csr_id, User.tenant_id == tenant_id, User.role.in_(['SUPER_ADMIN','MANAGER','CUSTOMER_SERVICE_REP'])).first():
            raise HTTPException(404, 'Assignee not found')
        conv.assigned_csr_id = req.assigned_csr_id
    if req.subject:
        conv.subject = req.subject

    conv.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(conv)

    conv_dict = {
        "id": str(conv.id),
        "status": conv.status,
        "assigned_csr_id": str(conv.assigned_csr_id) if conv.assigned_csr_id else None,
        "subject": conv.subject
    }
    event_bus.broadcast_sync("conversation_updated", {"conversation": conv_dict}, str(tenant_id))

    return conv_dict


@router.get("/canned-responses")
@in_async_session
def get_canned_responses(
    request: Request = None,
    db: Session = Depends(get_db)
):
    """List canned responses for quick CSR replies."""
    tenant_id = uuid.UUID(request.state.tenant_id)
    responses = db.query(CannedResponse).filter(
        CannedResponse.tenant_id == tenant_id
    ).order_by(CannedResponse.shortcut.asc()).all()

    return [
        {
            "id": str(r.id),
            "shortcut": r.shortcut,
            "title": r.title,
            "category": r.category,
            "content": r.content
        }
        for r in responses
    ]


@router.post("/canned-responses")
@in_async_session
def create_canned_response(
    req: CreateCannedResponseRequest,
    request: Request = None,
    db: Session = Depends(get_db)
):
    """Create a new canned response template."""
    tenant_id = uuid.UUID(request.state.tenant_id)

    shortcut = req.shortcut if req.shortcut.startswith("/") else f"/{req.shortcut}"
    canned = CannedResponse(
        tenant_id=tenant_id,
        shortcut=shortcut,
        title=req.title,
        category=req.category or "GENERAL",
        content=req.content
    )
    db.add(canned)
    db.commit()
    db.refresh(canned)

    return {
        "id": str(canned.id),
        "shortcut": canned.shortcut,
        "title": canned.title,
        "category": canned.category,
        "content": canned.content
    }
