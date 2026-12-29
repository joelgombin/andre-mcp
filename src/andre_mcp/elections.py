"""Outil `query_elections` : appelle les calculs de `query_elections.py`.

`preparer` sert les actions « panel » (une analyse complète en un appel), `preparer_resultats`
les autres : scrutins disponibles, résultats d'un territoire, bureaux, candidats.
"""

from collections.abc import Callable
from types import ModuleType

import duckdb

from andre_mcp import schemas
from andre_mcp.demande import verifier
from andre_mcp.execution import ErreurOutil

Reponse = tuple[str, schemas.ResultatElections]

PANELS = (
    "compare_elections",
    "query_all_circonscriptions",
    "vote_reserve",
    "select_communes",
    "cross_election_panel",
    "bureau_breakdown",
)
RESULTATS = (
    "list_elections",
    "list_ferd_elections",
    "list_candidature_elections",
    "query_results",
    "query_circonscription",
    "query_canton",
    "query_bureau",
    "list_bureaux",
    "list_circonscriptions",
    "list_cantons",
    "query_by_bureau",
    "rank_bureaux",
    "search_candidate",
    "query_candidatures",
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


def _parmi(nom: str, valeur: str | int | None, choix: tuple) -> None:
    if valeur not in (None, "", *choix):
        raise ErreurOutil(f"Erreur : {nom} doit valoir {', '.join(map(str, choix))}, pas {valeur!r}.")


def preparer_resultats(
    qe: ModuleType,
    action: str,
    *,
    election_id: str | None,
    commune_code: str | None,
    departement_code: str | None,
    region_code: str | None,
    circonscription_code: str | None,
    canton_code: str | None,
    bureau_id: str | None,
    bureau_code: str | None,
    candidate_name: str | None,
    family_name: str | None,
    by_family: bool,
    rank_metric: str | None,
    order: str | None,
    limit: int | None,
    offset: int | None,
    use_ferd_coding: bool,
    nuance_level: int | None,
    candidate_query: str | None,
    candidate_search: str | None,
    list_search: str | None,
    nuance_code: str | None,
    scrutin_type: str | None,
    with_sociodem: bool,
) -> Callable[[duckdb.DuckDBPyConnection], Reponse]:
    """Vérifie les paramètres et renvoie le calcul à exécuter avec une connexion."""
    if action not in RESULTATS:
        raise ErreurOutil(f"Erreur : action inconnue '{action}'. Actions : {', '.join(RESULTATS + PANELS)}.")
    scrutin = {"election_id": election_id}
    territoire = {"commune_code ou departement_code": commune_code or departement_code}
    bureau = {"bureau_id (ou commune_code et bureau_code)": bureau_id or (commune_code and bureau_code)}
    departement_requis = {"departement_code": departement_code}
    verifier(action, dict.fromkeys(RESULTATS, scrutin) | {
        "list_elections": {},
        "list_ferd_elections": {},
        "list_candidature_elections": {},
        "query_results": scrutin | (bureau if bureau_code else departement_requis
                                    if circonscription_code or canton_code else {}),
        "query_circonscription": scrutin | departement_requis | {"circonscription_code": circonscription_code},
        "query_canton": scrutin | departement_requis | {"canton_code": canton_code},
        "query_bureau": scrutin | bureau,
        "list_bureaux": scrutin | {"commune_code": commune_code},
        "list_circonscriptions": scrutin | departement_requis,
        "list_cantons": scrutin | departement_requis,
        "query_by_bureau": scrutin | territoire,
        "rank_bureaux": scrutin | territoire
        | ({"family_name": family_name} if rank_metric == "family" else {})
        | ({"candidate_name": candidate_name} if rank_metric == "candidate" else {}),
        "search_candidate": {"candidate_query": candidate_query},
    })
    _parmi("nuance_level", nuance_level, (1, 2, 3))
    _parmi("order", order, ("asc", "desc"))
    _parmi("rank_metric", rank_metric, ("participation", "abstention", "candidate", "family"))
    _parmi("scrutin_type", scrutin_type, ("mairie_centrale", "sectoriel"))

    # Anciens codes d'outre-mer (ZA105, 971105) acceptés : la base est en codes INSEE.
    commune = qe.code_insee(commune_code) or None
    departement = qe.code_insee(departement_code) or None
    if departement in ("977", "978") and (circonscription_code or action == "list_circonscriptions"):
        departement = "ZX"  # une seule circonscription pour Saint-Barthélemy et Saint-Martin
    codage = {"by_family": by_family, "use_ferd": use_ferd_coding, "nuance_level": nuance_level or 2}

    def rendre(schema: type, r, texte: str | None = None, **champs) -> Reponse:
        return texte or qe.texte_resultats(r), schema(
            action=action, **r.donnees, **champs, avis=r.avis and r.avis.strip(),
            note=r.vide.strip() if r.tableau.empty else None)

    def resultats(con: duckdb.DuckDBPyConnection) -> Reponse:
        """Le territoire le plus précis l'emporte : bureau, circonscription, canton, commune…"""
        if bureau_id or bureau_code:
            niveau = "bureau"
            identifiant = qe.code_insee(bureau_id) if bureau_id else f"{commune}_{bureau_code}"
            r = qe.calculer_bureau(con, election_id, identifiant, **codage)
        elif circonscription_code:
            niveau = "circonscription"
            r = qe.calculer_circonscription(
                con, election_id, departement, circonscription_code, limit=limit, **codage)
        elif canton_code:
            niveau = "canton"
            r = qe.calculer_canton(con, election_id, departement, canton_code, limit=limit, **codage)
        elif not commune and region_code:
            niveau = "region"
            r = qe.calculer_region(con, election_id, region_code, limit=limit, **codage)
        elif not commune and departement:
            niveau = "departement"
            r = qe.calculer_departement(con, election_id, departement, limit=limit, **codage)
        else:
            niveau = "commune" if commune else "national"
            r = qe.calculer_resultats(con, election_id, commune, limit=limit, **codage)
            texte = qe.texte_resultats(r)
            return rendre(schemas.ResultatsScrutin, r, f"{r.avis}\n{texte}" if r.avis else texte, niveau=niveau)
        return rendre(schemas.ResultatsScrutin, r, niveau=niveau)

    def scrutins_ferd(con: duckdb.DuckDBPyConnection) -> Reponse:
        r = qe.calculer_scrutins_ferd(con)
        return rendre(schemas.ListeScrutins, r, qe.texte_scrutins_ferd(r))

    def par_bureau(con: duckdb.DuckDBPyConnection) -> Reponse:
        r = qe.calculer_par_bureau(
            con, election_id, commune, departement, candidate_name, limit=limit,
            circonscription_code=circonscription_code, with_sociodem=with_sociodem, **codage)
        return rendre(schemas.ResultatsParBureau, r)

    def classement(con: duckdb.DuckDBPyConnection) -> Reponse:
        r = qe.calculer_classement(
            con, election_id, commune, departement, candidate_name, family_name, rank_metric or "participation",
            limit, circonscription_code, order or "desc")
        return rendre(schemas.ClassementBureaux, r)

    def recherche(con: duckdb.DuckDBPyConnection) -> Reponse:
        r = qe.calculer_recherche(con, candidate_query, limit=limit)
        texte = qe.texte_recherche(r)
        return texte, schemas.RechercheCandidat(**r, note=None if r["matches"] else texte)

    def candidatures(con: duckdb.DuckDBPyConnection) -> Reponse:
        r = qe.calculer_candidatures(
            con, election_id, commune, departement, nuance_code, candidate_search, list_search,
            scrutin_type=scrutin_type, limit=limit, offset=offset)
        return rendre(schemas.Candidatures, r)

    return {
        "list_elections": lambda con: rendre(schemas.ListeScrutins, qe.calculer_scrutins(con)),
        "list_ferd_elections": scrutins_ferd,
        "list_candidature_elections":
            lambda con: rendre(schemas.ListeScrutins, qe.calculer_scrutins_candidatures(con)),
        "list_bureaux":
            lambda con: rendre(schemas.ListeTerritoires, qe.calculer_liste_bureaux(con, election_id, commune)),
        "list_circonscriptions": lambda con: rendre(
            schemas.ListeTerritoires, qe.calculer_liste_circonscriptions(con, election_id, departement)),
        "list_cantons":
            lambda con: rendre(schemas.ListeTerritoires, qe.calculer_liste_cantons(con, election_id, departement)),
        "query_by_bureau": par_bureau,
        "rank_bureaux": classement,
        "search_candidate": recherche,
        "query_candidatures": candidatures,
    }.get(action, resultats)
