"""Interface Streamlit du Helpdesk IA — une seule application à lancer en production.

Ne parle jamais directement à OpenAI ni à la base : passe uniquement par l'API FastAPI
(api.py), exactement comme le ferait un connecteur email ou un portail client. Cette
API tourne ici dans un thread interne à ce process Streamlit (voir _start_backend
ci-dessous) : un seul `streamlit run streamlit_app.py` suffit, plus besoin de lancer
`uvicorn` séparément (ni en dev, ni en prod).
"""
import os
import threading

import requests
import streamlit as st
import uvicorn

API_URL = os.environ.get("HELPDESK_API_URL", "http://localhost:8000")


@st.cache_resource
def _start_backend() -> None:
    """Démarre l'API FastAPI (api.py, avec le connecteur email intégré) dans un thread
    de fond. st.cache_resource garantit un seul démarrage malgré les ré-exécutions du
    script Streamlit à chaque interaction."""
    import api  # import tardif : le module définit l'app FastAPI + son lifespan

    class _Server(uvicorn.Server):
        def install_signal_handlers(self) -> None:
            pass  # uvicorn ne peut gérer les signaux que depuis le thread principal

    config = uvicorn.Config(api.app, host="127.0.0.1", port=8000, log_level="warning")
    threading.Thread(target=_Server(config).run, daemon=True).start()


_start_backend()

# Canal interactif : pas d'email à saisir, contrairement au canal "email" (channels/email_stub.py)
# qui, lui, répond directement par mail à partir de l'adresse de l'expéditeur.
CHAT_USER_EMAIL = "chat-user@helpdesk.local"

SUGGESTIONS = [
    "🔒 Mon compte est verrouillé",
    "📶 Plus de connexion Wi-Fi",
    "🎧 Le son ne fonctionne plus",
    "✉️ J'ai reçu un mail suspect",
]

STATUS_LABEL = {"open": "en cours", "resolved": "résolu", "escalated": "escaladé N2"}
STATUS_COLOR = {"open": "orange", "resolved": "green", "escalated": "red"}

st.set_page_config(page_title="Helpdesk IA", page_icon="🛠️", layout="wide")

st.markdown(
    """
    <style>
    .hd-hero {
        background: linear-gradient(135deg, #4F46E5 0%, #7C3AED 100%);
        padding: 1.75rem 2rem;
        border-radius: 16px;
        color: white;
        margin-bottom: 1.5rem;
        box-shadow: 0 8px 24px rgba(79, 70, 229, 0.25);
    }
    .hd-hero h1 { margin: 0; font-size: 1.6rem; }
    .hd-hero p { margin: 0.35rem 0 0; opacity: 0.9; font-size: 0.95rem; }

    [data-testid="stChatMessage"] {
        border-radius: 14px;
        padding: 0.25rem 0.4rem;
        margin-bottom: 0.4rem;
    }

    [data-testid="stExpander"] {
        border-radius: 12px;
        border: 1px solid rgba(79, 70, 229, 0.18);
    }

    .stButton > button {
        border-radius: 10px;
    }

    section[data-testid="stSidebar"] .stButton > button {
        justify-content: flex-start;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

if "ticket_id" not in st.session_state:
    st.session_state.ticket_id = None
if "messages" not in st.session_state:
    st.session_state.messages = []
if "tool_history" not in st.session_state:
    st.session_state.tool_history = []


def _reset_conversation() -> None:
    st.session_state.ticket_id = None
    st.session_state.messages = []
    st.session_state.tool_history = []


def _open_ticket(ticket_id: int) -> None:
    detail = requests.get(f"{API_URL}/tickets/{ticket_id}", timeout=5).json()
    st.session_state.ticket_id = ticket_id
    st.session_state.messages = [{"role": m["role"], "content": m["content"]} for m in detail["messages"]]
    st.session_state.tool_history = []


with st.sidebar:
    st.markdown("### 🎫 Tickets")

    if st.button("➕ Nouveau ticket", use_container_width=True, type="primary"):
        _reset_conversation()
        st.rerun()

    try:
        tickets = requests.get(f"{API_URL}/tickets", timeout=5).json()
    except requests.RequestException:
        tickets = []
        st.warning("API interne indisponible (démarrage en cours ?). Réessayez dans un instant.")

    if tickets:
        st.divider()
        c1, c2, c3 = st.columns(3)
        c1.badge(f"{sum(1 for t in tickets if t['status'] == 'open')} en cours", color="orange")
        c2.badge(f"{sum(1 for t in tickets if t['status'] == 'resolved')} résolus", color="green")
        c3.badge(f"{sum(1 for t in tickets if t['status'] == 'escalated')} escaladés", color="red")
        st.divider()

        for t in tickets:
            with st.container(border=True):
                subject = t["subject"][:32] + ("…" if len(t["subject"]) > 32 else "")
                st.markdown(f"**#{t['id']}** · {subject}")
                bc1, bc2 = st.columns(2)
                with bc1:
                    st.badge(STATUS_LABEL.get(t["status"], t["status"]), color=STATUS_COLOR.get(t["status"], "gray"))
                with bc2:
                    st.badge(t["level"], color="blue" if t["level"] == "N1" else "violet")
                if st.button("Ouvrir", key=f"open_{t['id']}", use_container_width=True):
                    _open_ticket(t["id"])
                    st.rerun()
    else:
        st.caption("Aucun ticket pour l'instant.")

st.markdown(
    """
    <div class="hd-hero">
        <h1>🛠️ Helpdesk IA — Support Niveau 1</h1>
        <p>Décrivez votre problème : l'agent va diagnostiquer et vous guider vers une résolution.</p>
        <p>Vous pouvez aussi envoyer un email à <strong>rimtechsolutions22@gmail.com</strong> — l'agent vous répondra directement par mail.</p>
    </div>
    """,
    unsafe_allow_html=True,
)

if st.session_state.ticket_id is not None:
    resolve_col, _ = st.columns([1, 4])
    with resolve_col:
        if st.button("✅ Marquer comme résolu", use_container_width=True):
            try:
                requests.post(f"{API_URL}/tickets/{st.session_state.ticket_id}/resolve", timeout=5)
                st.toast("Ticket marqué comme résolu.")
            except requests.RequestException as e:
                st.error(f"Erreur : {e}")

if not st.session_state.messages:
    st.markdown("###### 💡 Essayez par exemple :")
    suggestion_cols = st.columns(len(SUGGESTIONS))

for msg in st.session_state.messages:
    avatar = "🧑‍💻" if msg["role"] == "user" else "🛠️"
    with st.chat_message(msg["role"], avatar=avatar):
        st.write(msg["content"])

for call in st.session_state.tool_history:
    with st.expander(f"🔧 Outil utilisé : {call['name']}", expanded=False):
        st.json(call["args"])
        st.write(call["result"])

suggestion_clicked = None
if not st.session_state.messages:
    for col, suggestion in zip(suggestion_cols, SUGGESTIONS):
        with col:
            if st.button(suggestion, use_container_width=True):
                suggestion_clicked = suggestion.split(" ", 1)[1]

user_input = st.chat_input("Décrivez votre problème (ex : je n'arrive pas à me connecter à mon compte)")
prompt = suggestion_clicked or user_input

if prompt:
    st.session_state.messages.append({"role": "user", "content": prompt})
    with st.chat_message("user", avatar="🧑‍💻"):
        st.write(prompt)

    with st.spinner("L'agent analyse votre demande..."):
        try:
            if st.session_state.ticket_id is None:
                resp = requests.post(
                    f"{API_URL}/tickets",
                    json={
                        "channel": "streamlit",
                        "user_email": CHAT_USER_EMAIL,
                        "subject": prompt[:60],
                        "message": prompt,
                    },
                    timeout=60,
                )
            else:
                resp = requests.post(
                    f"{API_URL}/tickets/{st.session_state.ticket_id}/messages",
                    json={"message": prompt},
                    timeout=60,
                )
            resp.raise_for_status()
            data = resp.json()
        except requests.RequestException as e:
            st.error(f"Erreur lors de l'appel à l'API : {e}")
            st.stop()

    st.session_state.ticket_id = data["ticket_id"]
    st.session_state.tool_history = data["tool_calls"]
    st.session_state.messages.append({"role": "assistant", "content": data["reply"]})

    with st.chat_message("assistant", avatar="🛠️"):
        st.write(data["reply"])
        if data["escalate"]:
            st.error("⚠️ Ce ticket a été escaladé vers le support Niveau 2.")
        for call in data["tool_calls"]:
            with st.expander(f"🔧 Outil utilisé : {call['name']}"):
                st.json(call["args"])
                st.write(call["result"])

    st.rerun()
