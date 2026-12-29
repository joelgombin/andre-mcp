"""Contrôle des paramètres d'un outil, avant d'ouvrir la base."""

from typing import Any

from andre_mcp.execution import ErreurOutil


def verifier(action: str, requis: dict[str, dict[str, Any]]) -> None:
    """`requis` : pour chaque action, les paramètres obligatoires et leur valeur."""
    if action not in requis:
        raise ErreurOutil(f"Erreur : action inconnue '{action}'. Actions : {', '.join(requis)}.")
    manquants = [nom for nom, valeur in requis[action].items() if not valeur]
    if manquants:
        raise ErreurOutil(f"Erreur : {' et '.join(manquants)} requis pour {action}.")
