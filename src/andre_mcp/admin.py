"""Outil `query_admin` : appelle les calculs de `query_admin.py` et met en forme."""

from collections.abc import Callable
from types import ModuleType

import duckdb
import pandas as pd

from andre_mcp import schemas
from andre_mcp.demande import verifier

Reponse = tuple[str, schemas.ResultatAdmin]


def preparer(
    qa: ModuleType,
    action: str,
    search_term: str | None,
    commune_code: str | None,
    postal_code: str | None,
    departement_code: str | None,
    epci_code: str | None,
) -> Callable[[duckdb.DuckDBPyConnection], Reponse]:
    """Vérifie les paramètres et renvoie le calcul à exécuter avec une connexion."""
    departement = departement_code or None
    calculs = {
        "search_commune": lambda con: _recherche(qa, con, search_term),
        "get_commune": lambda con: _commune(qa, con, commune_code),
        "search_postal": lambda con: _code_postal(qa, con, postal_code),
        "list_epci": lambda con: _liste_epci(qa, con, departement),
        "get_epci": lambda con: _epci(qa, con, epci_code),
        "list_cantons": lambda con: _cantons(qa, con, departement),
        "list_departements": lambda con: _departements(qa, con),
        "list_regions": lambda con: _regions(qa, con),
    }
    verifier(action, {a: {} for a in calculs} | {
        "search_commune": {"search_term": search_term},
        "get_commune": {"commune_code": commune_code},
        "search_postal": {"postal_code": postal_code},
        "get_epci": {"epci_code": epci_code},
    })
    return calculs[action]


def _lignes(df: pd.DataFrame) -> list[dict]:
    return df.to_dict(orient="records")


def _recherche(qa: ModuleType, con: duckdb.DuckDBPyConnection, terme: str) -> Reponse:
    communes = qa.calculer_recherche(con, terme)
    texte = qa.texte_recherche(terme, communes)
    return texte, schemas.CommunesTrouvees(
        search_term=terme,
        results=_lignes(communes),
        limite=qa.LIMITE_RECHERCHE,
        note=texte.strip() if communes.empty else None,
    )


def _commune(qa: ModuleType, con: duckdb.DuckDBPyConnection, code: str) -> Reponse:
    commune = qa.calculer_commune(con, code)
    # `SELECT *` : on ne garde que les colonnes déclarées, la table évolue avec sa source.
    champs = {c: v for c, v in commune.ligne.items() if c in schemas.Commune.model_fields}
    return qa.texte_commune(commune), schemas.FicheCommune(
        commune={**champs, "circonscriptions": commune.circonscriptions, "mairie": commune.mairie}
    )


def _code_postal(qa: ModuleType, con: duckdb.DuckDBPyConnection, code: str) -> Reponse:
    communes = qa.calculer_code_postal(con, code)
    texte = qa.texte_code_postal(code, communes)
    return texte, schemas.CommunesCodePostal(
        postal_code=code, results=_lignes(communes), note=texte.strip() if communes.empty else None
    )


def _liste_epci(qa: ModuleType, con: duckdb.DuckDBPyConnection, departement: str | None) -> Reponse:
    epci = qa.calculer_liste_epci(con, departement)
    texte = qa.texte_liste_epci(departement, epci)
    return texte, schemas.ListeEpci(
        departement=departement,
        results=_lignes(epci),
        limite=None if departement else qa.LIMITE_EPCI,
        note=texte.strip() if epci.empty else None,
    )


def _epci(qa: ModuleType, con: duckdb.DuckDBPyConnection, code: str) -> Reponse:
    epci = qa.calculer_epci(con, code)
    champs = {c: v for c, v in epci.ligne.items() if c in schemas.Epci.model_fields}
    return qa.texte_epci(epci), schemas.FicheEpci(
        epci={**champs, "communes_membres": _lignes(epci.communes)}
    )


def _cantons(qa: ModuleType, con: duckdb.DuckDBPyConnection, departement: str | None) -> Reponse:
    cantons = qa.calculer_cantons(con, departement)
    nom = qa.nom_departement(con, departement) if departement else None
    texte = qa.texte_cantons(departement, nom, cantons)
    return texte, schemas.ListeCantons(
        departement=departement, results=_lignes(cantons), note=texte.strip() if cantons.empty else None
    )


def _departements(qa: ModuleType, con: duckdb.DuckDBPyConnection) -> Reponse:
    departements = qa.calculer_departements(con)
    return qa.texte_departements(departements), schemas.ListeDepartements(results=_lignes(departements))


def _regions(qa: ModuleType, con: duckdb.DuckDBPyConnection) -> Reponse:
    regions = qa.calculer_regions(con)
    return qa.texte_regions(regions), schemas.ListeRegions(results=_lignes(regions))
