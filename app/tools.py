"""Outils Niveau 1 exposés à l'agent via function calling OpenAI.

Statut de chaque outil :
  [REEL]     exécute une vraie action locale (réseau, disque, DNS, parsing d'en-têtes...)
  [SIMULE]   POC sans intégration réelle à l'AD / M365 / EDR / MDM / RMM.
             Le corps de la fonction est le point d'extension : en production on y
             brancherait Microsoft Graph, un appel PowerShell distant (WinRM), ou un
             webhook RMM vers l'agent installé sur le poste de l'utilisateur.

Toutes les fonctions retournent une chaîne (texte) : c'est ce que l'agent reçoit comme
résultat d'outil et reformule pour l'utilisateur.
"""
import re
import shutil
import subprocess

# --- Annuaire fictif pour les démos (remplace AD / Entra ID / M365 en POC) ---
_FAKE_DIRECTORY = {
    "jdupont": {"locked": True, "licenses": ["Microsoft 365 E3"]},
    "mnguyen": {"locked": False, "licenses": []},
    "asmith": {"locked": False, "licenses": ["Microsoft 365 E3", "Power BI Pro"]},
}

_LICENSE_CATALOG = {
    "Microsoft 365 E3": 12,
    "Microsoft 365 E5": 3,
    "Power BI Pro": 0,
}


# --- 1. Comptes verrouillés (Active Directory & Entra ID) — NIVEAU 1 ---
def unlock_ad_account(username: str) -> str:
    """[SIMULE] Déverrouille un compte Active Directory / Entra ID."""
    user = _FAKE_DIRECTORY.get(username)
    if user is None:
        return f"Aucun compte trouvé pour '{username}'. Vérifier l'identifiant."
    if not user["locked"]:
        return f"Le compte '{username}' n'est pas verrouillé (aucune action nécessaire)."
    user["locked"] = False
    return (
        f"Compte '{username}' déverrouillé (équivalent Unlock-ADAccount). "
        f"Source probable du blocage : session expirée sur un appareil mobile obsolète (event ID 4740)."
    )


# --- 2. Réinitialisation de mots de passe — NIVEAU 1 ---
def reset_password(username: str) -> str:
    """[REEL pour la génération, SIMULE pour l'écriture AD] Réinitialise le mot de passe d'un utilisateur."""
    import secrets
    import string

    if username not in _FAKE_DIRECTORY:
        return f"Aucun compte trouvé pour '{username}'."
    alphabet = string.ascii_letters + string.digits + "!@#$%"
    temp_password = "".join(secrets.choice(alphabet) for _ in range(14))
    return (
        f"Mot de passe temporaire généré pour '{username}' : {temp_password}\n"
        f"Changement obligatoire configuré à la prochaine connexion. "
        f"(Vérification MFA supposée déjà effectuée avant l'appel de cet outil.)"
    )


# --- 3. Gestion des licences Microsoft 365 — NIVEAU 1 ---
def manage_m365_license(action: str, username: str, sku: str) -> str:
    """[SIMULE] action='check' ou 'assign'. Vérifie ou attribue une licence M365."""
    if sku not in _LICENSE_CATALOG:
        return f"SKU '{sku}' inconnu au catalogue."
    if action == "check":
        available = _LICENSE_CATALOG[sku]
        return f"{available} licence(s) '{sku}' disponible(s) dans le catalogue cloud."
    if action == "assign":
        if username not in _FAKE_DIRECTORY:
            return f"Aucun compte trouvé pour '{username}'."
        if _LICENSE_CATALOG[sku] <= 0:
            return f"Aucune licence '{sku}' disponible. Escalade achat/licence nécessaire."
        _LICENSE_CATALOG[sku] -= 1
        _FAKE_DIRECTORY[username]["licenses"].append(sku)
        return f"Licence '{sku}' attribuée à '{username}'. Licences restantes : {_LICENSE_CATALOG[sku]}."
    return "Action inconnue (attendu: 'check' ou 'assign')."


# --- 4. Optimisation des performances (postes Windows) — NIVEAU 1 ---
def check_disk_space(path: str = "/") -> str:
    """[REEL] Analyse l'espace disque disponible."""
    res = subprocess.run(["df", "-h", path], capture_output=True, text=True)
    return res.stdout or res.stderr


def cleanup_temp_and_startup(action: str) -> str:
    """[SIMULE] action='disk_cleanup' ou 'startup_apps'.
    En production, ceci déclenche un script RMM sur le poste de l'utilisateur
    (purge des caches temporaires, désactivation des applications lourdes au démarrage)."""
    if action == "disk_cleanup":
        return "Purge des caches temporaires lancée sur le poste (simulation RMM) : ~1.2 Go libérés."
    if action == "startup_apps":
        return "Applications lourdes au démarrage désactivées (simulation RMM) : Teams, OneDrive maintenus, 3 autres désactivées."
    return "Action inconnue (attendu: 'disk_cleanup' ou 'startup_apps')."


# --- 5. Gestion des périphériques — NIVEAU 1 ---
def troubleshoot_device(device_type: str) -> str:
    """[SIMULE] device_type='audio', 'display' ou 'bluetooth'.
    En production, déclenche le script de dépannage correspondant via l'agent RMM
    installé sur le poste de l'utilisateur (le serveur helpdesk n'a pas d'accès direct
    au matériel du poste client)."""
    steps = {
        "audio": "Redémarrage de la pile audio Windows (services Audiosrv, AudioEndpointBuilder) effectué.",
        "display": "Réinitialisation des pilotes d'affichage graphique effectuée (équivalent Win+Ctrl+Shift+B).",
        "bluetooth": "Couche de liaison Bluetooth réinitialisée (redémarrage du service bthserv).",
    }
    return steps.get(device_type, "Type de périphérique inconnu (attendu: 'audio', 'display' ou 'bluetooth').")


# --- 6. Diagnostic LAN & Wi-Fi + DNS — NIVEAU 1 ---
def check_network_connectivity(host: str = "8.8.8.8") -> str:
    """[REEL] Test de connectivité réseau (ping) vers un hôte."""
    try:
        res = subprocess.run(["ping", "-c", "2", host], capture_output=True, text=True, timeout=5)
        if res.returncode == 0:
            return res.stdout
        if "169.254." in res.stdout:
            return "Adresse APIPA détectée (169.254.x.x) : le poste n'a pas obtenu de bail DHCP valide."
        return f"Réseau injoignable vers {host}.\n{res.stdout}"
    except Exception as e:
        return f"Erreur lors du ping : {e}"


def flush_dns_cache() -> str:
    """[REEL, best-effort] Purge le cache DNS local et teste la résolution."""
    for cmd in (["resolvectl", "flush-caches"], ["systemd-resolve", "--flush-caches"]):
        if shutil.which(cmd[0]):
            res = subprocess.run(cmd, capture_output=True, text=True)
            if res.returncode == 0:
                return f"Cache DNS purgé avec succès ({' '.join(cmd)})."
    return (
        "Impossible de purger le cache DNS sur cet hôte (commande non disponible ou droits insuffisants). "
        "Sur un poste Windows, l'équivalent est 'ipconfig /flushdns'."
    )


# --- 7. Analyse du Phishing — NIVEAU 1 ---
_SUSPICIOUS_TLDS = {"zip", "xyz", "top", "gq", "tk", "click", "country"}
_URL_RE = re.compile(r"https?://([A-Za-z0-9.\-]+)")


def analyze_phishing_email(raw_headers: str) -> str:
    """[REEL] Analyse les en-têtes bruts (Authentication-Results, Received-SPF) et
    les URLs contenues dans un email pour évaluer un risque de phishing."""
    findings = []

    auth_match = re.search(r"Authentication-Results:.*", raw_headers, re.IGNORECASE)
    if auth_match:
        auth_line = auth_match.group(0)
        for check in ("spf", "dkim", "dmarc"):
            m = re.search(rf"{check}=(\w+)", auth_line, re.IGNORECASE)
            if m:
                findings.append(f"{check.upper()} = {m.group(1)}")
                if m.group(1).lower() not in ("pass",):
                    findings.append(f"⚠ {check.upper()} n'est pas en 'pass' : signal de compromission possible.")
    else:
        findings.append("Aucun en-tête Authentication-Results trouvé (analyse SPF/DKIM/DMARC impossible).")

    urls = _URL_RE.findall(raw_headers)
    suspicious = [u for u in urls if u.rsplit(".", 1)[-1].lower() in _SUSPICIOUS_TLDS]
    if suspicious:
        findings.append(f"⚠ URLs avec TLD suspect détectées : {', '.join(suspicious)}")
    elif urls:
        findings.append(f"URLs détectées (aucune ne semble suspecte au premier examen) : {', '.join(urls)}")

    verdict = "SUSPECT" if any("⚠" in f for f in findings) else "PROBABLEMENT SAIN"
    return f"Verdict: {verdict}\n" + "\n".join(findings)


def quarantine_mailbox_messages(subject_or_sender: str) -> str:
    """[SIMULE] Purge à l'échelle du tenant des messages correspondant à un expéditeur/sujet
    identifié comme phishing. En production : appel Microsoft Graph / Exchange Online."""
    return f"Recherche et suppression à l'échelle du tenant lancée pour : '{subject_or_sender}' (simulation Graph API)."


# --- 8. Effacement à distance — NIVEAU 1 (destructif : jamais exécuté automatiquement) ---
def request_remote_wipe(device_id: str, reason: str) -> str:
    """[SIMULE, jamais exécuté directement] Toute demande d'effacement complet (Wipe MDM)
    est uniquement enregistrée pour validation humaine explicite, quel que soit le contexte."""
    return (
        f"Demande de wipe MDM enregistrée pour l'appareil '{device_id}' (motif: {reason}). "
        f"Action NON exécutée automatiquement : validation humaine explicite requise avant tout effacement."
    )


# --- 9. Vérification des pages de statut Cloud — NIVEAU 1 ---
_STATUSPAGE_URLS = {
    "github": "https://www.githubstatus.com/api/v2/status.json",
    "cloudflare": "https://www.cloudflarestatus.com/api/v2/status.json",
    "slack": "https://slack-status.com/api/v2/status.json",
    "zoom": "https://status.zoom.us/api/v2/status.json",
}


def check_cloud_status(service: str) -> str:
    """[REEL pour les services listés, SIMULE sinon] Interroge la page de statut publique du service."""
    service_key = service.lower()
    if service_key in ("microsoft365", "azure", "m365", "office365"):
        return (
            "Microsoft 365 / Azure ne propose pas d'API de statut publique non authentifiée. "
            "En production, cet outil interroge le Service Health de Microsoft Graph (nécessite un token applicatif)."
        )
    url = _STATUSPAGE_URLS.get(service_key)
    if not url:
        return f"Service '{service}' non reconnu (disponibles : {', '.join(_STATUSPAGE_URLS)})."
    try:
        import requests

        resp = requests.get(url, timeout=5)
        resp.raise_for_status()
        data = resp.json()
        return f"Statut {service} : {data['status']['description']}"
    except Exception as e:
        return f"Impossible de récupérer le statut de {service} : {e}"


TOOLS_MAP = {
    "unlock_ad_account": unlock_ad_account,
    "reset_password": reset_password,
    "manage_m365_license": manage_m365_license,
    "check_disk_space": check_disk_space,
    "cleanup_temp_and_startup": cleanup_temp_and_startup,
    "troubleshoot_device": troubleshoot_device,
    "check_network_connectivity": check_network_connectivity,
    "flush_dns_cache": flush_dns_cache,
    "analyze_phishing_email": analyze_phishing_email,
    "quarantine_mailbox_messages": quarantine_mailbox_messages,
    "request_remote_wipe": request_remote_wipe,
    "check_cloud_status": check_cloud_status,
}

TOOLS_SCHEMA = [
    {
        "type": "function",
        "function": {
            "name": "unlock_ad_account",
            "description": "Déverrouille un compte Active Directory / Entra ID verrouillé.",
            "parameters": {
                "type": "object",
                "properties": {"username": {"type": "string", "description": "Identifiant du compte"}},
                "required": ["username"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "reset_password",
            "description": "Réinitialise le mot de passe d'un utilisateur et génère un mot de passe temporaire fort.",
            "parameters": {
                "type": "object",
                "properties": {"username": {"type": "string"}},
                "required": ["username"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "manage_m365_license",
            "description": "Vérifie la disponibilité ('check') ou attribue ('assign') une licence Microsoft 365.",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["check", "assign"]},
                    "username": {"type": "string"},
                    "sku": {"type": "string", "description": "Ex: 'Microsoft 365 E3', 'Power BI Pro'"},
                },
                "required": ["action", "username", "sku"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "check_disk_space",
            "description": "Vérifie l'espace disque disponible sur le poste.",
            "parameters": {"type": "object", "properties": {"path": {"type": "string"}}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "cleanup_temp_and_startup",
            "description": "Purge les caches temporaires ou désactive les applications lourdes au démarrage.",
            "parameters": {
                "type": "object",
                "properties": {"action": {"type": "string", "enum": ["disk_cleanup", "startup_apps"]}},
                "required": ["action"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "troubleshoot_device",
            "description": "Dépanne un périphérique (audio, affichage, bluetooth) via redémarrage des services/pilotes concernés.",
            "parameters": {
                "type": "object",
                "properties": {"device_type": {"type": "string", "enum": ["audio", "display", "bluetooth"]}},
                "required": ["device_type"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "check_network_connectivity",
            "description": "Teste la connectivité réseau (ping) vers un hôte, détecte les adresses APIPA.",
            "parameters": {
                "type": "object",
                "properties": {"host": {"type": "string", "description": "Hôte ou IP à tester"}},
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "flush_dns_cache",
            "description": "Purge le cache DNS local pour résoudre les problèmes de résolution de noms.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "analyze_phishing_email",
            "description": "Analyse les en-têtes bruts d'un email (SPF/DKIM/DMARC) et ses URLs pour évaluer un risque de phishing.",
            "parameters": {
                "type": "object",
                "properties": {"raw_headers": {"type": "string", "description": "En-têtes bruts de l'email"}},
                "required": ["raw_headers"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "quarantine_mailbox_messages",
            "description": "Purge à l'échelle du tenant les emails de phishing confirmés (expéditeur ou sujet donné).",
            "parameters": {
                "type": "object",
                "properties": {"subject_or_sender": {"type": "string"}},
                "required": ["subject_or_sender"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "request_remote_wipe",
            "description": "Enregistre une demande d'effacement à distance (MDM Wipe) pour validation humaine. N'exécute jamais l'effacement lui-même.",
            "parameters": {
                "type": "object",
                "properties": {"device_id": {"type": "string"}, "reason": {"type": "string"}},
                "required": ["device_id", "reason"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "check_cloud_status",
            "description": "Vérifie la page de statut publique d'un service cloud (github, cloudflare, slack, zoom, microsoft365...).",
            "parameters": {
                "type": "object",
                "properties": {"service": {"type": "string"}},
                "required": ["service"],
            },
        },
    },
]
