from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Literal

Channel = Literal["streamlit", "email", "portal"]
Role = Literal["system", "user", "assistant", "tool"]
Status = Literal["open", "resolved", "escalated"]
Level = Literal["N1", "N2"]


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class Message:
    role: Role
    content: str
    created_at: str = field(default_factory=now_iso)


@dataclass
class Ticket:
    id: int
    channel: Channel
    user_email: str
    subject: str
    status: Status = "open"
    level: Level = "N1"
    created_at: str = field(default_factory=now_iso)
    messages: list[Message] = field(default_factory=list)
