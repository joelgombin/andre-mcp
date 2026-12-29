"""Outil `query_dlp` : appelle les calculs de `query_dlp.py` et met en forme.

Le texte de cet outil est, depuis l'origine, le JSON de la CLI.
"""

from collections.abc import Callable
from types import ModuleType

import duckdb

from andre_mcp import schemas
from andre_mcp.demande import verifier
from andre_mcp.execution import ErreurOutil

Reponse = tuple[str, schemas.ResultatDlp]

_SCHEMAS = {
    "summary": schemas.SyntheseDlp,
    "composition": schemas.CompositionDlp,
    "parite": schemas.PariteDlp,
    "listes": schemas.ListesDlp,
    "candidats": schemas.CandidatsDlp,
    "professions": schemas.ProfessionsDlp,
    "sortants": schemas.SortantsDlp,
}


def preparer(
    qd: ModuleType,
    action: str,
    commune_code: str | None,
    departement_code: str | None,
    classe: str | None,
    sexe: str | None,
    tetes_only: bool,
    sortants_only: bool,
    search: str | None,
) -> Callable[[duckdb.DuckDBPyConnection], Reponse]:
    """Vérifie les paramètres et renvoie le calcul à exécuter avec une connexion."""
    verifier(action, {a: {} for a in _SCHEMAS})
    for nom, valeur, permis in (("classe", classe, qd.CLASSES), ("sexe", sexe, ("M", "F"))):
        if valeur and valeur not in permis:
            raise ErreurOutil(f"Erreur : {nom} doit valoir {', '.join(permis)}, pas {valeur!r}.")
    filtres = qd.Filtres(
        commune=commune_code,
        departement=departement_code,
        classe=classe,
        sexe=sexe,
        tetes_only=tetes_only,
        sortants_only=sortants_only,
        search=search,
    )
    schema = _SCHEMAS[action]

    def composition(con: duckdb.DuckDBPyConnection) -> Reponse:
        territoire, resultat = qd.calculer_composition(con, filtres)
        return qd.json_composition(territoire, resultat), schema(
            territoire=territoire,
            results=resultat.to_dict(orient="records"),
            note=qd.texte_composition(territoire, resultat) if resultat.empty else None,
        )

    def analyse(con: duckdb.DuckDBPyConnection) -> Reponse:
        calculer, _ = qd.ANALYSES[action]
        resultat = calculer(con, filtres)
        limite = {"limite": qd.LIMITES[action]} if action in qd.LIMITES else {}
        return qd.json_lignes(resultat), schema(
            results=resultat.to_dict(orient="records"),
            note="Aucune donnée DLP pour ces filtres." if resultat.empty else None,
            **limite,
        )

    return composition if action == "composition" else analyse
