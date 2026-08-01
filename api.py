"""API générique du Helpdesk IA.

Point d'entrée unique quel que soit le canal : Streamlit (streamlit_app.py), un
connecteur email (channels/email_stub.py) ou, plus tard, un portail client.
Chaque canal ne fait qu'appeler ces endpoints avec channel="streamlit"/"email"/"portal".
"""
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from app import store
from app.agent import run_agent_turn
from channels.email_stub import is_configured, watch_inbox


@asynccontextmanager
async def lifespan(app: FastAPI):
    store.init_db()
    if is_configured():
        threading.Thread(target=watch_inbox, daemon=True).start()
    else:
        print("Connecteur email non configuré (variables IMAP_*/SMTP_* absentes) : surveillance désactivée.")
    yield


app = FastAPI(title="Helpdesk IA N1", lifespan=lifespan)


class CreateTicketRequest(BaseModel):
    channel: str  # "streamlit" | "email" | "portal"
    user_email: str
    subject: str
    message: str


class AddMessageRequest(BaseModel):
    message: str


def _history_for_agent(ticket_id: int) -> list[dict]:
    ticket = store.get_ticket(ticket_id)
    return [{"role": m.role, "content": m.content} for m in ticket.messages if m.role in ("user", "assistant")]


def _run_turn_and_persist(ticket_id: int) -> dict:
    history = _history_for_agent(ticket_id)
    result = run_agent_turn(history)
    store.add_message(ticket_id, "assistant", result["reply"])
    # "resolved" n'est jamais mis automatiquement : seule une confirmation explicite de
    # l'utilisateur (POST /tickets/{id}/resolve) le fait. Tant que ce n'est pas le cas,
    # le ticket reste "open" (ou "escalated" si l'agent a escaladé).
    status = "escalated" if result["escalate"] else "open"
    level = "N2" if result["escalate"] else "N1"
    store.update_ticket_status(ticket_id, status, level)
    return result


@app.post("/tickets")
def create_ticket(req: CreateTicketRequest):
    ticket_id = store.create_ticket(req.channel, req.user_email, req.subject)
    store.add_message(ticket_id, "user", req.message)
    result = _run_turn_and_persist(ticket_id)
    return {"ticket_id": ticket_id, **result}


@app.post("/tickets/{ticket_id}/messages")
def add_message(ticket_id: int, req: AddMessageRequest):
    if store.get_ticket(ticket_id) is None:
        raise HTTPException(status_code=404, detail="Ticket introuvable")
    store.add_message(ticket_id, "user", req.message)
    result = _run_turn_and_persist(ticket_id)
    return {"ticket_id": ticket_id, **result}


@app.post("/tickets/{ticket_id}/resolve")
def resolve_ticket(ticket_id: int):
    """Confirmation explicite (par l'utilisateur ou un agent N2) que le ticket est résolu."""
    ticket = store.get_ticket(ticket_id)
    if ticket is None:
        raise HTTPException(status_code=404, detail="Ticket introuvable")
    store.update_ticket_status(ticket_id, "resolved", ticket.level)
    return {"ticket_id": ticket_id, "status": "resolved"}


@app.get("/tickets/{ticket_id}")
def get_ticket(ticket_id: int):
    ticket = store.get_ticket(ticket_id)
    if ticket is None:
        raise HTTPException(status_code=404, detail="Ticket introuvable")
    return {
        "id": ticket.id,
        "channel": ticket.channel,
        "user_email": ticket.user_email,
        "subject": ticket.subject,
        "status": ticket.status,
        "level": ticket.level,
        "created_at": ticket.created_at,
        "messages": [{"role": m.role, "content": m.content, "created_at": m.created_at} for m in ticket.messages],
    }


@app.get("/tickets")
def list_tickets():
    return [
        {
            "id": t.id,
            "channel": t.channel,
            "user_email": t.user_email,
            "subject": t.subject,
            "status": t.status,
            "level": t.level,
            "created_at": t.created_at,
        }
        for t in store.list_tickets()
    ]
