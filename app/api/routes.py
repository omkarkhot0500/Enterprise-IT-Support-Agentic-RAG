import logging
import uuid
from pathlib import Path
from fastapi import APIRouter, UploadFile, File, HTTPException, Header, Request, Response
from pydantic import BaseModel, Field
from app.core.config import get_settings
from app.rag.workflow import ask
from app.rag.vectorstore import add_documents 
from app.services.ingestion import load_file, chunk_documents, SUPPORTED
from app.services.audit import write_audit

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api")
settings = get_settings()

# This is a request model for the chat endpoint meaning it is used to validate the question asked by the user
class ChatRequest(BaseModel):
    question: str = Field(min_length=2, max_length=3000)
    thread_id: str | None = None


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
        }

    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


# Below end point is for admin only to ingest documents to the rag system
@router.post("/ingest")
async def ingest(file: UploadFile = File(...), x_admin_key: str = Header(default="")):
    # validating the admin key
    if x_admin_key != settings.admin_api_key:
        raise HTTPException(status_code=401, detail="Invalid admin key")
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
