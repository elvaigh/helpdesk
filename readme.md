# Créer le dossier et l'environnement virtuel
python3 -m venv venv
source venv/bin/activate

# Installer les dépendances
pip install -r requirements.txt

# Lancer l'API (cœur agent, générique quel que soit le canal)
uvicorn api:app --reload --port 8000

# Lancer l'interface Streamlit (dans un autre terminal)
streamlit run streamlit_app.py

## Architecture

- `app/tools.py` : outils Niveau 1 (function calling OpenAI). Chaque outil est marqué
  [REEL] (action locale réelle) ou [SIMULE] (POC sans intégration AD/M365/EDR/MDM réelle).
- `app/agent.py` : boucle agent OpenAI générique (system prompt N1 + exécution des tool calls).
- `app/store.py` : persistance SQLite des tickets et de leur historique (`helpdesk.db`).
- `api.py` : API FastAPI générique (`/tickets`, `/tickets/{id}/messages`) — point d'entrée
  unique quel que soit le canal.
- `streamlit_app.py` : interface de chat, canal "streamlit".
- `channels/email_stub.py` : connecteur email réel (IMAP en réception, SMTP en envoi),
  branché sur le même cœur d'agent que Streamlit, sans dupliquer de logique. Montre
  aussi comment brancher plus tard un portail client de la même façon.

`agent.py` (à la racine) est l'ancienne version Gemini/FastAPI monofichier, conservée
pour référence ; elle est remplacée par `api.py` + le package `app/`.

## Connecteur email (channels/email_stub.py)

Nécessite les variables IMAP_*/SMTP_* dans `.env` (placeholders déjà présents, à
compléter). Pour Gmail/Outlook.com : utiliser un mot de passe d'application, pas le
mot de passe du compte. Pour Exchange Online : IMAP/SMTP doit être activé sur le
tenant (sinon il faudra passer par l'API Microsoft Graph).

Lancement manuel (traite les emails non lus une fois) :
```
python channels/email_stub.py
```

En production, à exécuter en tâche planifiée, par exemple en cron toutes les 2 minutes :
```
*/2 * * * * cd /chemin/vers/helpdesk && venv/bin/python channels/email_stub.py
```

Le fichier `channels/email_threads.json` (créé automatiquement) mémorise le lien entre
les Message-ID envoyés et les tickets, pour rattacher une réponse de l'utilisateur au
même ticket plutôt que d'en recréer un nouveau.
