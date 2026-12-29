"""Outil `query_sociodem` : appelle les calculs de `query_sociodem.py` et met en forme."""

from collections.abc import Callable
from types import ModuleType

import duckdb

from andre_mcp import schemas
from andre_mcp.execution import ErreurOutil

Reponse = tuple[str, schemas.ResultatSociodem]


def variables(qs: ModuleType) -> Reponse:
    categories = {
        "indices": qs.INDICES,
        "pourcentages": qs.PERCENTAGES,
        "population": qs.POPULATION_VARS,
        "revenus": qs.INCOME_VARS,
    }
    return qs.texte_variables(), schemas.VariablesSociodem(variables=[
        schemas.VariableSociodem(nom=v, description=qs.VARIABLE_DESCRIPTIONS.get(v, v), categorie=c)
        for c, noms in categories.items() for v in noms
    ])


def preparer(
    qs: ModuleType,
    action: str,
    commune_code: str | None,
    variable: str | None,
    commune_codes: str | None,
    order: str | None,
) -> Callable[[duckdb.DuckDBPyConnection], Reponse]:
    """Vérifie les paramètres et renvoie le calcul à exécuter avec une connexion."""
    requis = {
        "profile": {"commune_code": commune_code},
        "indices": {"commune_code": commune_code},
        "rank": {"commune_code": commune_code, "variable": variable},
        "compare": {"commune_codes": commune_codes},
    }
    if action not in requis:
        raise ErreurOutil(
            f"Erreur : action inconnue '{action}'. "
            f"Actions : list_variables, {', '.join(requis)}."
        )
    manquants = [nom for nom, valeur in requis[action].items() if not valeur]
    if manquants:
        raise ErreurOutil(f"Erreur : {' et '.join(manquants)} requis pour {action}.")
    ordre = (order or "desc").lower()
    if ordre not in ("asc", "desc"):
        raise ErreurOutil(f"Erreur : order doit valoir 'asc' ou 'desc', pas {order!r}.")

    commune = qs.code_insee(commune_code)
    if action == "rank":
        # Avant d'ouvrir la base : l'erreur ne dépend pas des données.
        try:
            qs.verifier_variable(variable)
        except qs.ErreurSociodem as e:
            raise ErreurOutil(f"Erreur : {e}") from e

    calculs = {
        "profile": lambda con: _profil(qs, con, commune),
        "indices": lambda con: _indices(qs, con, commune),
        "rank": lambda con: _classement(qs, con, variable, commune, ordre),
        "compare": lambda con: _comparaison(qs, con, commune_codes),
    }

    def calcul(con: duckdb.DuckDBPyConnection) -> Reponse:
        try:
            return calculs[action](con)
        except qs.ErreurSociodem as e:
            raise ErreurOutil(f"Erreur : {e}") from e

    return calcul


def _profil(qs: ModuleType, con: duckdb.DuckDBPyConnection, commune: str) -> Reponse:
    profil = qs.calculer_profil(con, commune_code=commune)
    texte = qs.texte_profil(profil)
    return texte, schemas.ProfilSociodem(
        territoire=profil.titre,
        commune_code=commune,
        nb_bureaux=profil.nb_bv,
        valeurs=profil.valeurs,
        note=texte if profil.valeurs is None else None,
        source=qs.SOURCE_MILLESIME,
    )


def _indices(qs: ModuleType, con: duckdb.DuckDBPyConnection, commune: str) -> Reponse:
    indices = qs.calculer_indices(con, commune)
    texte = qs.texte_indices(indices)
    return texte, schemas.IndicesSociodem(
        commune_code=commune,
        bureaux=indices.bureaux.to_dict(orient="records"),
        note=None if len(indices.bureaux) else texte,
        source=qs.SOURCE_MILLESIME,
    )


def _classement(
    qs: ModuleType, con: duckdb.DuckDBPyConnection, variable: str, commune: str, ordre: str
) -> Reponse:
    classement = qs.calculer_classement(con, variable, commune_code=commune, ordre=ordre)
    texte = qs.texte_classement(classement)
    return texte, schemas.ClassementSociodem(
        variable=variable,
        commune_code=commune,
        ordre=classement.ordre,
        limite=classement.top,
        bureaux=[
            {
                "id_brut_miom": ligne["id_brut_miom"],
                "code_commune": ligne["code_commune"],
                "valeur": ligne[variable],
                "pop_estimee": ligne["pop_estimee"],
            }
            for ligne in classement.bureaux.to_dict(orient="records")
        ],
        note=None if len(classement.bureaux) else texte,
        source=qs.SOURCE_MILLESIME,
    )


def _comparaison(qs: ModuleType, con: duckdb.DuckDBPyConnection, codes: str) -> Reponse:
    comparaison = qs.calculer_comparaison(con, codes)
    return qs.texte_comparaison(comparaison), schemas.ComparaisonSociodem(
        territoires=[
            {
                "territoire": t["label"],
                "nb_bureaux": t["nb_bv"],
                "valeurs": {v: t[v] for v in qs.ALL_DISPLAY_VARS if v in t},
            }
            for t in comparaison.territoires
        ],
        source=qs.SOURCE_MILLESIME,
    )
