"""Outils query_admin, query_elus, query_dlp et simulate_fusions : sorties structurées,
erreurs et délai (kata 9yfe, lot 2). Données : voir `tests/base_extrait.py`.

Usage :
    uv run pytest andre-mcp/tests/test_territoires_structure.py
"""

import asyncio
import json
import sys
import threading
import time
from pathlib import Path

import duckdb
import pytest

RACINE = Path(__file__).parent.parent.parent
sys.path[:0] = [str(RACINE / "andre-mcp" / "src"), str(RACINE), str(RACINE / "tests")]

import base_extrait  # noqa: E402
import fusion_simulator  # noqa: E402
import query_admin  # noqa: E402
import query_dlp  # noqa: E402
import query_elus  # noqa: E402
from mcp.shared.memory import create_connected_server_and_client_session  # noqa: E402

import andre_mcp.server as serveur  # noqa: E402

SORTIES = json.loads((base_extrait.EXTRAITS / "sorties_figees.json").read_text(encoding="utf-8"))
REQUETE_SANS_FIN = "SELECT count(*) FROM range(10000000) a, range(10000000) b WHERE a.range * b.range % 7 = 3"
OUTILS = ("query_admin", "query_elus", "query_dlp", "simulate_fusions")


@pytest.fixture(scope="module")
def chemin(tmp_path_factory):
    return base_extrait.construire(tmp_path_factory.mktemp("base") / "elections.duckdb")


def _utiliser(monkeypatch, base: Path) -> None:
    monkeypatch.setattr(query_admin, "get_db_path", lambda: base)
    monkeypatch.setattr(query_elus, "DB_PATH", base)
    monkeypatch.setattr(query_elus, "BREF_PARQUET_DIR", base.parent / "absent")
    monkeypatch.setattr(query_dlp, "DB_PATH", base)
    monkeypatch.setattr(query_dlp, "DLP_DIR", base.parent / "absent")
    monkeypatch.setattr(fusion_simulator, "DB_PATH", base)


@pytest.fixture(autouse=True)
def base(chemin, monkeypatch):
    _utiliser(monkeypatch, chemin)
    monkeypatch.setattr(serveur, "borne_threads", lambda: 1)  # ordre stable des ex æquo


def appeler(*appels: tuple[str, dict]) -> list:
    """Appels simultanés, par le vrai protocole (le client valide aussi le schéma de sortie)."""
    async def _run():
        async with create_connected_server_and_client_session(serveur.create_server()._mcp_server) as client:
            await client.list_tools()
            return await asyncio.gather(*(client.call_tool(outil, a) for outil, a in appels))
    return asyncio.run(_run())


def structure(reponse) -> dict:
    assert not reponse.isError, reponse.content[0].text
    return reponse.structuredContent["result"]


def normaliser(lignes: list[dict]) -> list[dict]:
    return [{k: None if v != v else v for k, v in ligne.items()} for ligne in lignes]


# (outil, arguments, commande figée) ; la même commande avec --json donne la sortie structurée.
LISTES = [
    ("query_admin", {"action": "search_commune", "search_term": "Marseille"}, "--search Marseille"),
    ("query_admin", {"action": "search_commune", "search_term": "Oingt"}, "--search Oingt"),
    ("query_admin", {"action": "search_postal", "postal_code": "13260"}, "--postal-code 13260"),
    ("query_admin", {"action": "list_epci"}, "--list-epci"),
    ("query_admin", {"action": "list_epci", "departement_code": "13"}, "--list-epci --departement 13"),
    ("query_admin", {"action": "list_cantons"}, "--list-cantons"),
    ("query_admin", {"action": "list_cantons", "departement_code": "13"}, "--list-cantons --departement 13"),
    ("query_admin", {"action": "list_departements"}, "--list-departements"),
    ("query_admin", {"action": "list_regions"}, "--list-regions"),
    ("query_elus", {"action": "search_elu", "search_term": "milon"}, "--search milon"),
    ("query_elus", {"action": "list_elus", "commune_code": "13022", "function": "maire"},
     "--list-elus --area-code 13022 --function maire"),
    ("query_elus", {"action": "list_elus", "departement_code": "13", "mandate_type": "Député"},
     "--list-elus --departement 13 --mandate-type Député"),
    ("query_elus", {"action": "list_elus", "departement_code": "13", "mandate_type": "Sénateur", "active_only": True},
     "--list-elus --departement 13 --mandate-type Sénateur --active"),
    ("query_elus", {"action": "list_elus", "commune_code": "13022", "profession": "retraite"},
     "--list-elus --area-code 13022 --profession 'retraite'"),
    ("query_dlp", {"action": "summary"}, "--summary"),
    ("query_dlp", {"action": "composition"}, "--composition"),
    ("query_dlp", {"action": "composition", "commune_code": "13022"}, "--composition --commune 13022"),
    ("query_dlp", {"action": "composition", "departement_code": "2A"}, "--composition --departement 2A"),
    ("query_dlp", {"action": "parite", "commune_code": "13022", "classe": "CSUB"},
     "--parite --commune 13022 --classe CSUB"),
    ("query_dlp", {"action": "listes", "commune_code": "13022", "sexe": "F"}, "--listes --commune 13022 --sexe F"),
    ("query_dlp", {"action": "candidats", "tetes_only": True}, "--candidats --tetes-only"),
    ("query_dlp", {"action": "candidats", "search": "nom201"}, "--candidats --search nom201"),
    ("query_dlp", {"action": "professions"}, "--professions"),
    ("query_dlp", {"action": "sortants", "sexe": "F", "sortants_only": True}, "--sortants --sexe F --sortants-only"),
]


@pytest.mark.parametrize("outil, arguments, commande", LISTES, ids=[f"{o} {c}" for o, _, c in LISTES])
def test_liste_identique_a_la_cli(outil, arguments, commande):
    """Même texte que la CLI (JSON pour query_dlp) ; mêmes champs et valeurs que `--json`."""
    [reponse] = appeler((outil, arguments))
    en_json = SORTIES[f"{outil} {commande} --json"]["stdout"]
    texte = en_json if outil == "query_dlp" else SORTIES[f"{outil} {commande}"]["stdout"]
    assert reponse.content[0].text == texte.strip()
    attendu = json.loads(en_json)
    attendu = attendu["results"] if isinstance(attendu, dict) else attendu
    resultat = structure(reponse)
    assert resultat["action"] == arguments["action"]
    assert [{k: ligne[k] for k in a} for ligne, a in zip(resultat["results"], attendu, strict=True)] == normaliser(attendu)
    assert attendu and resultat.get("note") is None


def test_types_de_mandats():
    [reponse] = appeler(("query_elus", {"action": "list_mandate_types"}))
    attendu = json.loads(SORTIES["query_elus --list-mandate-types --json"]["stdout"])
    assert [(t["MandateType"], t["nb_mandats"]) for t in structure(reponse)["results"]] == [
        (t["MandateType"], t["nb_mandats"]) for t in attendu]


@pytest.mark.parametrize("code", ["13022", "13055", "97120", "13201"])
def test_fiche_commune(code):
    [reponse] = appeler(("query_admin", {"action": "get_commune", "commune_code": code}))
    assert reponse.content[0].text == SORTIES[f"query_admin --commune {code}"]["stdout"].strip()
    commune = structure(reponse)["commune"]
    [attendu] = normaliser([json.loads(SORTIES[f"query_admin --commune {code} --json"]["stdout"])["commune"]])
    absents = {c for c in attendu if c not in commune}
    assert absents == {"type_liaison", "rang_chef_lieu"}  # colonnes techniques de la source
    assert {c: attendu[c] for c in commune} == commune


def test_fiche_epci():
    [reponse] = appeler(("query_admin", {"action": "get_epci", "epci_code": "200054807"}))
    assert reponse.content[0].text == SORTIES["query_admin --epci 200054807"]["stdout"].strip()
    assert structure(reponse)["epci"] == json.loads(
        SORTIES["query_admin --epci 200054807 --json"]["stdout"].replace("NaN", "null"))["epci"]


def test_fusions():
    commande = "fusion_simulator --election 2020_muni_t1 --commune {} --{}"
    base = {"election_id": "2020_muni_t1"}
    statuts, simulation, taux, acquise = appeler(
        ("simulate_fusions", {**base, "action": "status", "commune_code": "13022"}),
        ("simulate_fusions", {**base, "action": "simulate", "commune_code": "13028"}),
        ("simulate_fusions", {**base, "action": "simulate", "commune_code": "13001", "report_rate": 0.5}),
        ("simulate_fusions", {**base, "action": "simulate", "commune_code": "13022"}),
    )
    for reponse, attendu in (
        (statuts, commande.format("13022", "status")),
        (simulation, commande.format("13028", "simulate")),
        (taux, commande.format("13001", "simulate --report-rate 0.5")),
        (acquise, commande.format("13022", "simulate")),
    ):
        assert reponse.content[0].text == SORTIES[attendu]["stdout"].strip()
    assert structure(statuts)["statuses"] == json.loads(statuts.content[0].text)["statuses"]
    for reponse in (simulation, taux):
        assert structure(reponse)["scenarios"] == json.loads(reponse.content[0].text)["scenarios"]
        assert not structure(reponse)["acquise_au_premier_tour"]
    assert structure(taux)["report_rate"] == 0.5
    assert structure(acquise)["acquise_au_premier_tour"] and structure(acquise)["scenarios"] == []
    assert "acquise au T1" in structure(acquise)["note"]


@pytest.mark.parametrize("outil, arguments", [
    ("query_admin", {"action": "search_commune", "search_term": "introuvable"}),
    ("query_admin", {"action": "search_postal", "postal_code": "99999"}),
    ("query_admin", {"action": "list_epci", "departement_code": "99"}),
    ("query_admin", {"action": "list_cantons", "departement_code": "99"}),
    ("query_elus", {"action": "search_elu", "search_term": "introuvable"}),
    ("query_elus", {"action": "list_elus", "departement_code": "99", "function": "maire"}),
    ("query_dlp", {"action": "composition", "commune_code": "99999"}),
    ("query_dlp", {"action": "candidats", "commune_code": "99999"}),
])
def test_recherche_sans_resultat_signalee_sans_erreur(outil, arguments):
    [reponse] = appeler((outil, arguments))
    assert structure(reponse)["results"] == [] and structure(reponse)["note"]


@pytest.mark.parametrize("outil, arguments, message", [
    *[(o, {"action": "inconnue", "election_id": "x", "commune_code": "x"}, "action inconnue") for o in OUTILS],
    ("query_admin", {"action": "search_commune"}, "search_term requis"),
    ("query_admin", {"action": "get_commune"}, "commune_code requis"),
    ("query_admin", {"action": "get_commune", "commune_code": "99999"}, "'99999' not found"),
    ("query_admin", {"action": "get_epci", "epci_code": "000000000"}, "'000000000' not found"),
    ("query_elus", {"action": "search_elu"}, "search_term requis"),
    ("query_dlp", {"action": "summary", "classe": "RICHE"}, "classe doit valoir"),
    ("query_dlp", {"action": "summary", "sexe": "X"}, "sexe doit valoir"),
    ("simulate_fusions", {"action": "status", "election_id": "", "commune_code": "13022"}, "election_id requis"),
    ("simulate_fusions", {"action": "status", "election_id": "2020_muni_t1", "commune_code": "99999"},
     "No results found"),
    ("simulate_fusions", {"action": "simulate", "election_id": "2020_muni_t1", "commune_code": "13008"},
     "Aucune liste"),
])
def test_erreur_signalee(outil, arguments, message):
    [reponse] = appeler((outil, arguments))
    assert reponse.isError
    assert reponse.content[0].text.startswith("Erreur : ") and message in reponse.content[0].text


APPELS_VALIDES = [
    ("query_admin", {"action": "list_regions"}),
    ("query_elus", {"action": "list_mandate_types"}),
    ("query_dlp", {"action": "summary"}),
    ("simulate_fusions", {"action": "status", "election_id": "2020_muni_t1", "commune_code": "13022"}),
]


def test_donnees_non_installees(monkeypatch, tmp_path):
    _utiliser(monkeypatch, tmp_path / "absente.duckdb")
    for reponse in appeler(*APPELS_VALIDES):
        assert reponse.isError and "not found" in reponse.content[0].text


def test_schemas_declares_et_scripts_absents(monkeypatch, tmp_path):
    """L'image publique déclare les schémas sans embarquer les scripts."""
    monkeypatch.setattr(serveur, "PROJECT_ROOT", tmp_path)
    outils = {o.name: o for o in asyncio.run(serveur.create_server().list_tools())}
    assert all("anyOf" in json.dumps(outils[nom].outputSchema) for nom in OUTILS)
    for reponse in appeler(*APPELS_VALIDES):
        assert reponse.isError and "script introuvable" in reponse.content[0].text


@pytest.mark.parametrize("appel, module, calcul", [
    (APPELS_VALIDES[0], query_admin, "calculer_regions"),
    (("query_admin", {"action": "get_commune", "commune_code": "13022"}), query_admin, "_mairies_commune"),
    (APPELS_VALIDES[1], query_elus, "calculer_types_mandats"),
    (("query_dlp", {"action": "composition"}), query_dlp, "calculer_composition"),
    (APPELS_VALIDES[3], fusion_simulator, "analyze_t1_results"),
])
def test_calcul_trop_long_interrompu(monkeypatch, appel, module, calcul):
    """L'interruption n'est avalée par aucun `except` et la place est rendue."""
    garde = threading.BoundedSemaphore(1)
    monkeypatch.setattr(serveur, "_garde_lourds" if appel[0] == "query_elus" else "_concurrency_guard", garde)
    monkeypatch.setattr(serveur, "_CALCUL_DUREE_MAX", 0.3)
    monkeypatch.setattr(module, calcul, lambda con, *a, **k: con.execute(REQUETE_SANS_FIN))
    debut = time.monotonic()
    [reponse] = appeler(appel)
    assert time.monotonic() - debut < 5
    assert reponse.isError and "délai (0.3 s)" in reponse.content[0].text
    assert garde.acquire(timeout=2)


@pytest.mark.parametrize("etat", ["disparu", "tronqué"])
def test_mairie_illisible_n_empeche_pas_la_fiche(monkeypatch, tmp_path, etat):
    """Vue de l'annuaire présente, fichier inutilisable : la fiche est rendue sans mairie."""
    base = base_extrait.construire(tmp_path / "elections.duckdb", dlp=False)
    fichier = tmp_path / "annuaire.parquet"
    con = duckdb.connect(str(base))
    con.execute(f"COPY _annuaire TO '{fichier}' (FORMAT parquet)")
    con.execute(f"CREATE OR REPLACE VIEW annuaire_collectivites AS SELECT * FROM read_parquet('{fichier}')")
    con.close()
    if etat == "disparu":
        fichier.unlink()
    else:
        fichier.write_bytes(fichier.read_bytes()[:100])
    _utiliser(monkeypatch, base)
    [reponse] = appeler(("query_admin", {"action": "get_commune", "commune_code": "13022"}))
    assert structure(reponse)["commune"]["mairie"] is None


def test_appels_simultanes_de_plusieurs_outils():
    reponses = appeler(*APPELS_VALIDES * 4)
    assert [structure(r)["action"] for r in reponses] == [a["action"] for _, a in APPELS_VALIDES] * 4


def test_un_seul_calcul_sur_les_elus_a_la_fois(monkeypatch):
    """Chaque lecture des mandats prend 250 à 600 Mo : en parallèle, 8 appels montaient à 2,3 Go.
    Les autres outils ne les attendent pas."""
    verrou, en_cours, maximum = threading.Lock(), 0, 0
    calculer = query_elus.calculer_types_mandats

    def suivi(con):
        nonlocal en_cours, maximum
        with verrou:
            en_cours += 1
            maximum = max(maximum, en_cours)
        time.sleep(0.05)
        try:
            return calculer(con)
        finally:
            with verrou:
                en_cours -= 1

    monkeypatch.setattr(query_elus, "calculer_types_mandats", suivi)
    for reponse in appeler(*[APPELS_VALIDES[1]] * 6, APPELS_VALIDES[0]):
        structure(reponse)
    assert maximum == 1


def test_candidat_aux_champs_absents(monkeypatch, tmp_path):
    """Un panneau ou un rang illisible dans la source sort en `null`, les autres restent entiers."""
    base = base_extrait.construire(tmp_path / "elections.duckdb")
    con = duckdb.connect(str(base))
    colonnes = [c for c, *_ in con.execute("DESCRIBE dlp_candidats").fetchall()]
    absents = {"numero_panneau", "rang_liste", "tete_de_liste", "sortant", "etiquette_politique", "profession_brute"}
    con.execute("CREATE TABLE _dlp AS SELECT * FROM dlp_candidats")
    con.execute("INSERT INTO _dlp SELECT " + ", ".join("NULL" if c in absents else c for c in colonnes)
                + " FROM _dlp WHERE code_commune = '13022' LIMIT 1")
    con.execute("CREATE OR REPLACE VIEW dlp_candidats AS SELECT * FROM _dlp")
    con.close()
    _utiliser(monkeypatch, base)
    candidats, listes = appeler(
        ("query_dlp", {"action": "candidats", "commune_code": "13022"}),
        ("query_dlp", {"action": "listes", "commune_code": "13022"}),
    )
    lignes = structure(candidats)["results"]
    assert [ligne["rang_liste"] for ligne in lignes].count(None) == 1
    assert {type(ligne["numero_panneau"]) for ligne in lignes} == {int, type(None)}
    assert None in [ligne["numero_panneau"] for ligne in structure(listes)["results"]]
