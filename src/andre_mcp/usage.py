"""Suivi d'usage persistant du serveur MCP (mode HTTP uniquement).

Chaque appel d'outil ajoute une ligne à un fichier JSONL mensuel
(`mcp-usage-AAAA-MM.jsonl`) sur le volume persistant, pour garder un historique
au-delà des redéploiements (les logs du conteneur, eux, repartent de zéro).

Ce qui est conservé : horodatage UTC, outil, catégorie de client, statut, durée,
et une empreinte de la session MCP. Jamais d'argument, de contenu ni d'adresse IP.

L'empreinte de session est un HMAC-SHA256 du `mcp-session-id` avec un sel tiré
au démarrage du processus et jamais écrit : elle permet de compter les sessions
distinctes, mais pas de remonter à l'identifiant d'origine. Une session ≠ un
utilisateur : un même utilisateur ouvre une session par connexion.

Rapport :
    python -m andre_mcp.usage [répertoire]            # tout l'historique
    python -m andre_mcp.usage [répertoire] --since 2026-11-01
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import logging
import os
import secrets
import sys
import threading
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

logger = logging.getLogger("andre_mcp.usage_store")

# Sel propre au processus : jamais persisté, donc empreintes non réversibles.
_SALT = secrets.token_bytes(32)

# Erreur renvoyée en moins de 5 ms : l'outil n'a rien exécuté (arguments
# manquants, outil inconnu). En pratique, des vérifications automatiques
# d'annuaires ou de scanners, pas de l'usage réel.
INSTANT_ERROR_MS = 5

# Le nom d'outil vient du client (outils inconnus et sondes compris) : borné.
MAX_TOOL_NAME = 100

# Outils fictifs appelés par les sondes d'authentification des annuaires MCP.
_PROBE_PREFIX = "__"

_store: UsageStore | None = None


def anonymize_session(raw: str | None) -> str | None:
    """Empreinte courte et non réversible d'un mcp-session-id (None si absent)."""
    if not raw:
        return None
    return hmac.new(_SALT, raw.encode(), hashlib.sha256).hexdigest()[:12]


class UsageStore:
    """Historique JSONL mensuel, en ajout seul. N'échoue jamais."""

    def __init__(self, directory: Path):
        self.directory = Path(directory)
        self._lock = threading.Lock()
        self._warned = False

    def record(
        self, *, tool: str, client: str, status: str, dur_ms: int, sid: str | None
    ) -> None:
        now = datetime.now(timezone.utc)
        event = {
            "ts": now.isoformat(timespec="seconds"),
            "tool": tool[:MAX_TOOL_NAME],
            "client": client,
            "status": status,
            "dur_ms": dur_ms,
            "sid": sid,
        }
        path = self.directory / f"mcp-usage-{now:%Y-%m}.jsonl"
        try:
            with self._lock:
                self.directory.mkdir(parents=True, exist_ok=True)
                with path.open("a", encoding="utf-8") as fh:
                    # ensure_ascii : un surrogate isolé reçu du client s'écrit
                    # échappé au lieu de lever UnicodeEncodeError.
                    fh.write(json.dumps(event) + "\n")
        except Exception as exc:  # noqa: BLE001
            # L'historique est accessoire : un disque plein ou un volume en
            # lecture seule ne doit jamais faire échouer un appel d'outil.
            if not self._warned:
                logger.warning("Historique d'usage MCP indisponible (%s) : %s", path, exc)
                self._warned = True


def configure_store(directory: Path | None) -> None:
    """Active l'historique dans `directory`, ou le désactive (None)."""
    global _store
    _store = UsageStore(directory) if directory else None


def get_store() -> UsageStore | None:
    return _store


def default_directory(project_root: Path) -> Path | None:
    """Répertoire de l'historique en mode HTTP.

    `ANDRE_MCP_USAGE_DIR` le fixe (`off` le désactive). Par défaut, le volume de
    données persistant du conteneur (`data/elections/usage`).
    """
    value = os.environ.get("ANDRE_MCP_USAGE_DIR", "").strip()
    if value.lower() == "off":
        return None
    if value:
        return Path(value)
    return project_root / "data" / "elections" / "usage"


# ---------------------------------------------------------------------------
# Rapport
# ---------------------------------------------------------------------------


def load_events(directory: Path, since: str | None = None) -> list[dict[str, Any]]:
    """Lit tous les fichiers mensuels (lignes illisibles ignorées)."""
    events: list[dict[str, Any]] = []
    for path in sorted(Path(directory).glob("mcp-usage-*.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            if since and event.get("ts", "")[:10] < since:
                continue
            events.append(event)
    return events


def _is_probe(event: dict[str, Any]) -> bool:
    return str(event.get("tool", "")).startswith(_PROBE_PREFIX)


def _is_instant_error(event: dict[str, Any]) -> bool:
    return event.get("status") == "error" and (event.get("dur_ms") or 0) < INSTANT_ERROR_MS


def summarize(events: list[dict[str, Any]]) -> dict[str, Any]:
    """Agrège l'usage réel en mettant à part sondes et erreurs instantanées."""
    probes = [e for e in events if _is_probe(e)]
    instant = [e for e in events if not _is_probe(e) and _is_instant_error(e)]
    real = [e for e in events if not _is_probe(e) and not _is_instant_error(e)]

    by_day: dict[str, dict[str, Any]] = defaultdict(lambda: {"calls": 0, "sessions": set()})
    by_tool: dict[str, dict[str, int]] = defaultdict(lambda: {"ok": 0, "error": 0})
    by_client: dict[str, int] = defaultdict(int)
    for e in real:
        day = by_day[e["ts"][:10]]
        day["calls"] += 1
        if e.get("sid"):
            day["sessions"].add(e["sid"])
        by_tool[e["tool"]]["ok" if e.get("status") == "ok" else "error"] += 1
        by_client[e.get("client", "unknown")] += 1

    return {
        "total_calls": len(events),
        "probes": len(probes),
        "instant_errors": len(instant),
        "real_calls": len(real),
        "real_sessions": len({e["sid"] for e in real if e.get("sid")}),
        "by_day": {
            d: {"calls": v["calls"], "sessions": len(v["sessions"])}
            for d, v in sorted(by_day.items())
        },
        "by_tool": dict(sorted(by_tool.items(), key=lambda kv: -sum(kv[1].values()))),
        "by_client": dict(sorted(by_client.items(), key=lambda kv: -kv[1])),
    }


def format_report(summary: dict[str, Any]) -> str:
    s = summary
    lines = [
        f"Appels enregistrés : {s['total_calls']}",
        f"  sondes d'annuaires : {s['probes']}",
        f"  erreurs instantanées (< {INSTANT_ERROR_MS} ms, rien exécuté) : {s['instant_errors']}",
        f"  usage réel : {s['real_calls']}",
        f"Sessions distinctes (usage réel) : {s['real_sessions']}",
        "",
        "Par jour (appels / sessions) :",
    ]
    lines += [f"  {d}  {v['calls']:>5}  {v['sessions']:>4}" for d, v in s["by_day"].items()]
    lines += ["", "Par outil (ok / erreur) :"]
    lines += [f"  {t:<28} {v['ok']:>5} {v['error']:>5}" for t, v in s["by_tool"].items()]
    lines += ["", "Par client :"]
    lines += [f"  {c:<12} {n:>5}" for c, n in s["by_client"].items()]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Rapport d'usage du serveur MCP André.")
    parser.add_argument(
        "directory",
        nargs="?",
        help="Répertoire de l'historique (défaut : ANDRE_MCP_USAGE_DIR ou data/elections/usage).",
    )
    parser.add_argument("--since", help="Date de début incluse (AAAA-MM-JJ).")
    args = parser.parse_args(argv)

    directory = Path(args.directory) if args.directory else default_directory(
        Path(__file__).parent.parent.parent.parent
    )
    if directory is None or not directory.exists():
        print(f"Aucun historique dans {directory}.", file=sys.stderr)
        return 1
    print(format_report(summarize(load_events(directory, args.since))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
