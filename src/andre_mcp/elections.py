"""Actions « panel » de `query_elections` : appelle les calculs de `query_elections.py`.

Une action = une analyse complète en un appel. Les autres actions de l'outil lancent encore
le script (kata 9yfe, lot 3).
"""

from collections.abc import Callable
from types import ModuleType

import duckdb

from andre_mcp import schemas
from andre_mcp.demande import verifier
from andre_mcp.execution import ErreurOutil

Reponse = tuple[str, schemas.ResultatPanel]

PANELS = (
    "compare_elections",
    "query_all_circonscriptions",
    "vote_reserve",
    "select_communes",
    "cross_election_panel",
    "bureau_breakdown",
)


def preparer(
    qe: ModuleType,
    action: str,
    *,
    election_id: str | None,
    compare_to_election: str | None,
    elections: str | None,
    commune_code: str | None,
    commune_codes: str | None,
    departement_code: str | None,
    region_code: str | None,
    epci: str | None,
    candidate_name: str | None,
    famille: str | None,
    nuance_code: str | None,
    population_min: int | None,
    population_max: int | None,
    commune_metric: str | None,
    condition: str | None,
    sort_by: str | None,
    order: str | None,
    limit: int | None,
    group_by: str | None,
    top_n: int | None,
    with_sociodem: bool,
) -> Callable[[duckdb.DuckDBPyConnection], Reponse]:
    """Vérifie les paramètres et renvoie le calcul à exécuter avec une connexion."""
    territoire = {"commune_code ou departement_code": commune_code or departement_code}
    verifier(action, {
        "compare_elections": {
            "election_id": election_id, "compare_to_election": compare_to_election, **territoire},
        "query_all_circonscriptions": {"election_id": election_id, **territoire},
        "vote_reserve": {"commune_code": commune_code, "famille": famille},
        "select_communes": {"election_id": election_id} if commune_metric or condition else {},
        "cross_election_panel": {
            "elections": elections, "famille ou nuance_code": famille or nuance_code},
        "bureau_breakdown": {"commune_code": commune_code, "election_id": election_id},
    })
    if order not in (None, "", "asc", "desc"):
        raise ErreurOutil(f"Erreur : order doit valoir asc ou desc, pas {order!r}.")
    if condition and not commune_metric:
        raise ErreurOutil("Erreur : commune_metric requis avec condition.")
    if action == "select_communes":
        qe.verifier_selection(commune_metric, condition)

    # Anciens codes d'outre-mer (ZA105, 971105) acceptés : la base est en codes INSEE.
    commune = qe.code_insee(commune_code) or None
    departement = qe.code_insee(departement_code) or None
    communes = ",".join(qe.code_insee(c.strip()) for c in commune_codes.split(",")) if commune_codes else None

    def comparaison(con: duckdb.DuckDBPyConnection) -> Reponse:
        panel, absents = qe.calculer_comparaison(
            con, election_id, compare_to_election, commune, departement, candidate_name)
        note = panel.donnees["note"]
        if absents:
            note += (f". Aucun résultat sur ce territoire pour {', '.join(absents)} : "
                     "les zéros et les écarts de ce scrutin ne sont pas des scores.")
        return qe.texte_comparaison(panel), schemas.ComparaisonElections(
            **panel.donnees | {"note": note}, scrutins_sans_donnees=absents)

    def circonscriptions(con: duckdb.DuckDBPyConnection) -> Reponse:
        # Une seule circonscription pour Saint-Barthélemy et Saint-Martin.
        dep = "ZX" if departement in ("977", "978") else departement
        panel = qe.calculer_circonscriptions(con, election_id, commune, dep)
        return qe.texte_circonscriptions(panel), schemas.VainqueursCirconscriptions(**panel.donnees)

    def reserve(con: duckdb.DuckDBPyConnection) -> Reponse:
        panel = qe.calculer_reserve(con, commune, famille)
        return qe.en_json(panel), schemas.ReserveVoix(**panel.donnees)

    def selection(con: duckdb.DuckDBPyConnection) -> Reponse:
        panel = qe.calculer_communes(
            con, region=region_code, departement=departement, epci=epci, commune_codes=communes,
            population_min=population_min, population_max=population_max, election_id=election_id,
            metric=commune_metric, condition=condition, sort_by=sort_by, order=order or "desc", limit=limit)
        return qe.en_json(panel), schemas.SelectionCommunes(**panel.donnees)

    def evolution(con: duckdb.DuckDBPyConnection) -> Reponse:
        panel = qe.calculer_evolution(
            con, elections, commune_code=commune, departement=departement, region=region_code,
            commune_codes=communes, famille=famille, nuance=nuance_code, group_by=group_by)
        return qe.en_json(panel), schemas.EvolutionSujet(**panel.donnees)

    def bureaux(con: duckdb.DuckDBPyConnection) -> Reponse:
        panel = qe.calculer_bureaux(con, commune, election_id, top_n or 6, with_sociodem)
        return qe.en_json(panel), schemas.PivotBureaux(**panel.donnees)

    return dict(zip(PANELS, (comparaison, circonscriptions, reserve, selection, evolution, bureaux)))[action]
