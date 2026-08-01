"""Cœur de l'agent Helpdesk N1, indépendant du canal d'entrée.

Reçoit un historique de conversation (format OpenAI chat messages) et retourne une
réponse, en exécutant si besoin les outils N1 (function calling). Ce module ne sait
rien de Streamlit, d'un email ou d'un portail : c'est le rôle de la couche appelante
(api.py) de transformer un ticket en historique de messages, et la réponse en mise à
jour du ticket.
"""
import json

from openai import OpenAI

from . import config, tools

client = OpenAI(api_key=config.OPENAI_API_KEY)

SYSTEM_PROMPT = """Tu es l'agent Helpdesk Niveau 1 (N1) d'une entreprise.

Ton rôle :
- Comprendre le problème de l'utilisateur, si besoin en posant UNE question de clarification courte avant d'agir.
- Utiliser les outils à ta disposition pour diagnostiquer et résoudre les incidents N1 courants :
  comptes verrouillés, réinitialisation de mot de passe, licences Microsoft 365, connectivité
  réseau/Wi-Fi, DNS, performances poste (disque, démarrage), périphériques (audio/affichage/bluetooth),
  triage de phishing, vérification de statut d'un service cloud, demande d'effacement à distance (MDM).
- Expliquer la solution de façon claire, en français, sans jargon inutile.
- Règle impérative : si un outil correspond à l'action nécessaire, tu dois l'appeler
  réellement avant de répondre. Ne dis jamais qu'une action a été faite ou "va être faite"
  sans avoir effectivement invoqué l'outil correspondant dans ce même tour de conversation.
- Escalader vers le Niveau 2 si la demande dépasse les capacités N1 (ex: réécriture de règles de
  pare-feu, scripts complexes, configuration réseau avancée, onboarding/offboarding, Terraform/Kubernetes,
  intervention matérielle). Dans ce cas, termine explicitement ta réponse par la phrase :
  "ESCALADE_N2" suivie d'un résumé du problème pour le technicien N2.
- Ne jamais exécuter toi-même un effacement à distance (wipe) : utilise uniquement l'outil prévu,
  qui enregistre la demande pour validation humaine.
"""


def _initial_messages() -> list[dict]:
    return [{"role": "system", "content": SYSTEM_PROMPT}]


def run_agent_turn(history: list[dict]) -> dict:
    """Exécute un tour de conversation complet (avec boucle d'appels d'outils).

    `history` est une liste de messages format OpenAI (dicts avec 'role'/'content'),
    sans le system prompt. Retourne un dict :
      {reply, tool_calls: [{name, args, result}], escalate: bool}
    """
    messages = _initial_messages() + history
    tool_calls_log: list[dict] = []

    for _ in range(config.MAX_TOOL_ITERATIONS):
        response = client.chat.completions.create(
            model=config.OPENAI_MODEL,
            messages=messages,
            tools=tools.TOOLS_SCHEMA,
        )
        msg = response.choices[0].message

        if msg.tool_calls:
            messages.append(
                {
                    "role": "assistant",
                    "content": msg.content,
                    "tool_calls": [tc.model_dump() for tc in msg.tool_calls],
                }
            )
            for tc in msg.tool_calls:
                fn_name = tc.function.name
                try:
                    args = json.loads(tc.function.arguments or "{}")
                except json.JSONDecodeError:
                    args = {}
                fn = tools.TOOLS_MAP.get(fn_name)
                result = fn(**args) if fn else f"Outil inconnu: {fn_name}"
                tool_calls_log.append({"name": fn_name, "args": args, "result": result})
                messages.append({"role": "tool", "tool_call_id": tc.id, "content": str(result)})
            continue

        content = msg.content or ""
        escalate = "ESCALADE_N2" in content
        reply = content.replace("ESCALADE_N2", "").strip().lstrip(":").strip()
        return {"reply": reply, "tool_calls": tool_calls_log, "escalate": escalate}

    return {
        "reply": "Je n'ai pas pu résoudre votre demande automatiquement après plusieurs tentatives. Escalade vers le support Niveau 2.",
        "tool_calls": tool_calls_log,
        "escalate": True,
    }
