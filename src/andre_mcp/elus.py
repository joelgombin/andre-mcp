"""Outil `query_elus` : appelle les calculs de `query_elus.py` et met en forme."""

from collections.abc import Callable
from types import ModuleType

import duckdb

from andre_mcp import schemas
from andre_mcp.demande import verifier

Reponse = tuple[str, schemas.ResultatElus]


def preparer(
    qe: ModuleType,
    action: str,
    search_term: str | None,
    mandate_type: str | None,
    departement_code: str | None,
    commune_code: str | None,
    function: str | None,
    profession: str | None,
    active_only: bool,
) -> Callable[[duckdb.DuckDBPyConnection], Reponse]:
    """Vérifie les paramètres et renvoie le calcul à exécuter avec une connexion."""
    verifier(action, {
        "search_elu": {"search_term": search_term},
        "list_mandate_types": {},
        "list_elus": {},
    })

    def rechercher(con: duckdb.DuckDBPyConnection) -> Reponse:
        elus = qe.calculer_recherche(con, search_term)
        texte = qe.texte_recherche(search_term, elus)
        return texte, schemas.ElusTrouves(
            search_term=search_term,
            results=elus.to_dict(orient="records"),
            limite=qe.LIMITE_RECHERCHE,
            note=texte if elus.empty else None,
        )

    def types_mandats(con: duckdb.DuckDBPyConnection) -> Reponse:
        types = qe.calculer_types_mandats(con)
        return qe.texte_types_mandats(types), schemas.TypesMandats(results=types.to_dict(orient="records"))

    def lister(con: duckdb.DuckDBPyConnection) -> Reponse:
        mandats = qe.calculer_liste(
            con,
            mandate_type=mandate_type,
            departement=departement_code,
            area_code=commune_code,
            function=function,
            profession=profession,
            active_only=active_only,
        )
        texte = qe.texte_liste(mandats)
        return texte, schemas.ListeElus(
            results=mandats.to_dict(orient="records"),
            limite=qe.LIMITE_LISTE,
            note=texte if mandats.empty else None,
        )

    return {"search_elu": rechercher, "list_mandate_types": types_mandats, "list_elus": lister}[action]
