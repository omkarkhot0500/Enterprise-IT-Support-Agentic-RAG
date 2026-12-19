import logging
import secrets
import uuid
from pathlib import Path
from fastapi import APIRouter, UploadFile, File, HTTPException, Header, Depends, Request, Response, status
from pydantic import BaseModel, Field, field_validator
from app.core.config import get_settings
from app.rag.workflow import ask
from app.rag.vectorstore import add_documents 
from app.services.ingestion import load_file, chunk_documents, SUPPORTED
from app.services.audit import write_audit
from app.services import ticket_service

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api")
settings = get_settings()


def require_admin_api_key(x_admin_key: str = Header(default="")) -> None:
    """Fail closed unless a configured admin API key matches the request header."""
    expected_key = settings.admin_api_key
    if not expected_key:
        raise HTTPException(status_code=503, detail="Admin API key is not configured")
    if not secrets.compare_digest(x_admin_key.encode("utf-8"), expected_key.encode("utf-8")):
        raise HTTPException(status_code=401, detail="Invalid admin key")


# This is a request model for the chat endpoint meaning it is used to validate the question asked by the user
class ChatRequest(BaseModel):
    question: str = Field(min_length=2, max_length=3000)
    thread_id: str | None = None


class TicketCreateRequest(BaseModel):
    issue: str = Field(min_length=3, max_length=300)
    category: str = Field(description="Network, Hardware, Software, Account, or Other")
    priority: str = Field(default="Medium", description="Low, Medium, or High")
    description: str = Field(min_length=3, max_length=4000)
    status: str = Field(default="Open", description="Open, In Progress, or Resolved")
    created_by: str = Field(default="Employee", min_length=1, max_length=100)

    @field_validator("category")
    @classmethod
    def validate_category(cls, value: str) -> str:
        return ticket_service.normalize_category(value)

    @field_validator("priority")
    @classmethod
    def validate_priority(cls, value: str) -> str:
        return ticket_service.normalize_priority(value)

    @field_validator("status")
    @classmethod
    def validate_status(cls, value: str) -> str:
        return ticket_service.normalize_status(value)


class TicketStatusUpdateRequest(BaseModel):
    status: str = Field(description="Open, In Progress, or Resolved")

    @field_validator("status")
    @classmethod
    def validate_status(cls, value: str) -> str:
        return ticket_service.normalize_status(value)


@router.get("/health")
def health():
    return {"status": "ok", "service": settings.app_name}


# This is a post request model for the chat endpoint meaning it is used to validate the question asked by the user
# Below end point is used for user to ask questions to the rag system
@router.post("/chat")
def chat(payload: ChatRequest, request: Request, response: Response):
    try:
        explicit_thread_id = (payload.thread_id or "").strip()
        cookie_thread_id = (request.cookies.get("chat_thread_id") or "").strip()
        thread_id = explicit_thread_id or cookie_thread_id or str(uuid.uuid4())
        if not explicit_thread_id:
            response.set_cookie(
                key="chat_thread_id",
                value=thread_id,
                httponly=True,
                samesite="lax",
                path="/",
            )
        logger.info(
            "Chat request received | thread_id=%s (source=%s)",
            thread_id,
            "payload" if explicit_thread_id else ("cookie" if cookie_thread_id else "generated"),
        )
        result = ask(payload.question, thread_id=thread_id)
        
        # Writing the question, source used and trace to the database
        write_audit(payload.question, result["source_used"], result.get("trace", []))

        return {
            "answer": result["answer"],
            "source_used": result["source_used"],
            "trace": result.get("trace", []),
            "citations": result.get("citations", []),
            "rewritten_query": result.get("current_query", payload.question),
            "thread_id": thread_id,
            "ticket": result.get("ticket"),
        }

    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


# Below end point is for admin only to ingest documents to the rag system
@router.post("/ingest")
async def ingest(
    file: UploadFile = File(...),
    _: None = Depends(require_admin_api_key),
):
    # checking the file extension
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in SUPPORTED:
        raise HTTPException(status_code=400, detail=f"Supported: {', '.join(sorted(SUPPORTED))}")
    upload_dir = Path(settings.upload_dir)
    upload_dir.mkdir(parents=True, exist_ok=True)
    dest = upload_dir / Path(file.filename).name
    dest.write_bytes(await file.read())
    docs = load_file(dest)
    chunks = chunk_documents(docs)
    ids = add_documents(chunks)
    return {"message": "Document indexed", "file": dest.name, "chunks": len(chunks), "ids_created": len(ids)}


@router.post("/tickets", status_code=status.HTTP_201_CREATED)
def create_ticket_endpoint(
    payload: TicketCreateRequest,
    _: None = Depends(require_admin_api_key),
):
    try:
        return ticket_service.create_ticket(
            issue=payload.issue,
            category=payload.category,
            priority=payload.priority,
            description=payload.description,
            status=payload.status,
            created_by=payload.created_by,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get("/tickets")
def list_tickets_endpoint(
    status_filter: str | None = None,
    category: str | None = None,
    priority: str | None = None,
    _: None = Depends(require_admin_api_key),
):
    try:
        tickets = ticket_service.list_tickets(
            status=status_filter,
            category=category,
            priority=priority,
        )
        return {"tickets": tickets, "count": len(tickets)}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get("/tickets/{ticket_id}")
def get_ticket_endpoint(
    ticket_id: str,
    _: None = Depends(require_admin_api_key),
):
    ticket = ticket_service.get_ticket_by_id(ticket_id)
    if not ticket:
        raise HTTPException(status_code=404, detail=f"Ticket '{ticket_id}' not found")
    return ticket


@router.patch("/tickets/{ticket_id}")
def update_ticket_status_endpoint(
    ticket_id: str,
    payload: TicketStatusUpdateRequest,
    _: None = Depends(require_admin_api_key),
):
    try:
        ticket = ticket_service.update_ticket_status(ticket_id, payload.status)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    if not ticket:
        raise HTTPException(status_code=404, detail=f"Ticket '{ticket_id}' not found")
    return ticket
