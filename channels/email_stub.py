"""Connecteur email réel (IMAP en réception, SMTP en envoi) pour le Helpdesk IA.

Surveille en continu une boîte mail : crée ou poursuit un ticket via l'API générique
(api.py) exactement comme le fait streamlit_app.py, puis répond par email. Le fil de
discussion est conservé via l'en-tête Message-ID (mapping local dans email_threads.json) :
si l'utilisateur répond à un mail du helpdesk, sa réponse est rattachée au même ticket.

Le suivi des emails déjà traités se fait par UID IMAP (email_state.json), pas par le
statut "lu/non lu" : au tout premier lancement, le script ignore le backlog déjà présent
dans la boîte (ex: 600 emails non lus existants) et ne traite que ce qui arrive ensuite.

Lancement : ce module est démarré automatiquement par l'API (api.py) dans un thread de
fond dès que `uvicorn api:app` tourne, tant que les variables IMAP_*/SMTP_* sont
renseignées — inutile de lancer ce fichier séparément. Il reste aussi exécutable en
standalone (`python channels/email_stub.py`) si besoin, par exemple en tâche cron.

Variables d'environnement requises (voir .env) :
    IMAP_HOST, IMAP_PORT (défaut 993), IMAP_USER, IMAP_PASSWORD, IMAP_MAILBOX (défaut "INBOX")
    SMTP_HOST, SMTP_PORT (défaut 465), SMTP_USER, SMTP_PASSWORD
    EMAIL_POLL_INTERVAL_SECONDS (défaut 30) : fréquence de vérification de la boîte.

Pour Gmail/Outlook personnels : utiliser un mot de passe d'application, pas le mot de
passe du compte. Pour Exchange Online, IMAP/SMTP doit être activé sur le tenant (sinon
utiliser l'API Microsoft Graph, hors périmètre de ce connecteur).
"""
import email
import imaplib
import json
import os
import smtplib
import time
from email.header import decode_header
from email.message import EmailMessage
from email.message import Message as EmailMessageType
from email.utils import make_msgid, parseaddr

import requests
from dotenv import load_dotenv

load_dotenv()

API_URL = os.environ.get("HELPDESK_API_URL", "http://localhost:8000")

IMAP_HOST = os.environ.get("IMAP_HOST")
IMAP_PORT = int(os.environ.get("IMAP_PORT", "993"))
IMAP_USER = os.environ.get("IMAP_USER")
IMAP_PASSWORD = os.environ.get("IMAP_PASSWORD")
IMAP_MAILBOX = os.environ.get("IMAP_MAILBOX", "INBOX")

SMTP_HOST = os.environ.get("SMTP_HOST")
SMTP_PORT = int(os.environ.get("SMTP_PORT", "465"))
SMTP_USER = os.environ.get("SMTP_USER")
SMTP_PASSWORD = os.environ.get("SMTP_PASSWORD")

POLL_INTERVAL = int(os.environ.get("EMAIL_POLL_INTERVAL_SECONDS", "30"))


def is_configured() -> bool:
    """Le connecteur email n'est utile que si IMAP et SMTP sont tous les deux renseignés."""
    return all([IMAP_HOST, IMAP_USER, IMAP_PASSWORD, SMTP_HOST, SMTP_USER, SMTP_PASSWORD])
CONNECTION_TIMEOUT = 15

THREADS_FILE = os.path.join(os.path.dirname(__file__), "email_threads.json")
STATE_FILE = os.path.join(os.path.dirname(__file__), "email_state.json")


def _load_json(path: str) -> dict:
    if os.path.exists(path):
        with open(path) as f:
            return json.load(f)
    return {}


def _save_json(path: str, data: dict) -> None:
    with open(path, "w") as f:
        json.dump(data, f, indent=2)


def _decode_header_value(value: str) -> str:
    parts = decode_header(value or "")
    return "".join(
        part.decode(enc or "utf-8", errors="replace") if isinstance(part, bytes) else part for part, enc in parts
    )


def _extract_plain_body(msg: EmailMessageType) -> str:
    if msg.is_multipart():
        for part in msg.walk():
            if part.get_content_type() == "text/plain" and not part.get_filename():
                payload = part.get_payload(decode=True)
                if payload:
                    return payload.decode(part.get_content_charset() or "utf-8", errors="replace")
        return ""
    payload = msg.get_payload(decode=True)
    return payload.decode(msg.get_content_charset() or "utf-8", errors="replace") if payload else ""


def fetch_new_emails() -> list[dict]:
    """[REEL] Récupère par UID les emails arrivés depuis le dernier passage.

    Contrairement à un filtre "non lu", ceci ignore le backlog déjà présent dans la boîte
    au premier lancement (mémorisation de l'UID le plus élevé sans rien traiter), et ne
    dépend pas du statut lu/non lu (qui peut être modifié depuis un autre client mail).
    Rattache chaque email à un ticket existant si son en-tête In-Reply-To/References
    référence le Message-ID d'une réponse déjà envoyée par le helpdesk.
    """
    threads = _load_json(THREADS_FILE)
    state = _load_json(STATE_FILE)
    results = []

    with imaplib.IMAP4_SSL(IMAP_HOST, IMAP_PORT, timeout=CONNECTION_TIMEOUT) as imap:
        imap.login(IMAP_USER, IMAP_PASSWORD)
        imap.select(IMAP_MAILBOX)

        status, data = imap.uid("search", None, "ALL")
        if status != "OK" or not data[0]:
            return []
        all_uids = [int(u) for u in data[0].split()]

        if "last_uid" not in state:
            # Premier lancement : on ignore le backlog existant et on démarre à partir de maintenant.
            state["last_uid"] = max(all_uids) if all_uids else 0
            _save_json(STATE_FILE, state)
            print(f"Initialisation : {len(all_uids)} email(s) existant(s) dans la boîte, ignorés (backlog).")
            return []

        new_uids = sorted(u for u in all_uids if u > state["last_uid"])
        if not new_uids:
            return []

        for uid in new_uids:
            # BODY.PEEK[] : lit le message sans le marquer Seen automatiquement,
            # on le marque nous-mêmes une fois le ticket créé avec succès.
            status, msg_data = imap.uid("fetch", str(uid), "(BODY.PEEK[])")
            if status != "OK" or not msg_data or msg_data[0] is None:
                continue
            msg = email.message_from_bytes(msg_data[0][1])

            _, from_email = parseaddr(msg.get("From", ""))
            subject = _decode_header_value(msg.get("Subject", "(sans objet)"))
            body = _extract_plain_body(msg).strip()

            in_reply_to = msg.get("In-Reply-To", "")
            references = msg.get("References", "")
            ticket_id = next(
                (tid for sent_msg_id, tid in threads.items() if sent_msg_id in in_reply_to + references),
                None,
            )

            results.append({"from": from_email, "subject": subject, "body": body, "ticket_id": ticket_id})
            imap.uid("store", str(uid), "+FLAGS", "\\Seen")

        state["last_uid"] = max(new_uids)
        _save_json(STATE_FILE, state)

    return results


def send_reply(to: str, subject: str, body: str, in_reply_to_msg_id: str | None = None) -> str:
    """[REEL] Envoie la réponse par SMTP. Retourne le Message-ID généré, à mémoriser
    pour rattacher la prochaine réponse de l'utilisateur au même ticket."""
    msg = EmailMessage()
    msg["From"] = SMTP_USER
    msg["To"] = to
    msg["Subject"] = subject if subject.lower().startswith("re:") else f"Re: {subject}"
    new_msg_id = make_msgid()
    msg["Message-ID"] = new_msg_id
    if in_reply_to_msg_id:
        msg["In-Reply-To"] = in_reply_to_msg_id
        msg["References"] = in_reply_to_msg_id
    msg.set_content(body)

    with smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, timeout=CONNECTION_TIMEOUT) as smtp:
        smtp.login(SMTP_USER, SMTP_PASSWORD)
        smtp.send_message(msg)

    return new_msg_id


def process_inbox() -> None:
    threads = _load_json(THREADS_FILE)

    new_emails = fetch_new_emails()
    if not new_emails:
        return

    for mail in new_emails:
        if not mail["body"]:
            print(f"Ignoré (corps vide) : {mail['from']} / {mail['subject']}")
            continue

        print(
            f"Email reçu de {mail['from']} : \"{mail['subject']}\""
            + (f" (suite du ticket #{mail['ticket_id']})" if mail["ticket_id"] else " (nouveau ticket)")
        )

        if mail["ticket_id"] is None:
            resp = requests.post(
                f"{API_URL}/tickets",
                json={
                    "channel": "email",
                    "user_email": mail["from"],
                    "subject": mail["subject"],
                    "message": mail["body"],
                },
                timeout=60,
            )
        else:
            resp = requests.post(
                f"{API_URL}/tickets/{mail['ticket_id']}/messages",
                json={"message": mail["body"]},
                timeout=60,
            )
        resp.raise_for_status()
        data = resp.json()

        new_msg_id = send_reply(mail["from"], mail["subject"], data["reply"])
        threads[new_msg_id] = data["ticket_id"]
        print(
            f"Réponse envoyée (ticket #{data['ticket_id']}, "
            f"statut: {'escaladé N2' if data.get('escalate') else 'traité N1'})"
        )

    _save_json(THREADS_FILE, threads)


def watch_inbox() -> None:
    if not is_configured():
        print("Connecteur email non configuré (variables IMAP_*/SMTP_* absentes) : surveillance désactivée.")
        return
    print(f"Surveillance de {IMAP_USER} toutes les {POLL_INTERVAL}s (Ctrl+C pour arrêter).")
    while True:
        try:
            process_inbox()
        except Exception as e:
            print(f"Erreur pendant le traitement, nouvelle tentative dans {POLL_INTERVAL}s : {type(e).__name__}: {e}")
        time.sleep(POLL_INTERVAL)


if __name__ == "__main__":
    watch_inbox()
