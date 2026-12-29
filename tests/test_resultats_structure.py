"""Actions de résultats de query_elections (scrutins, territoires, bureaux, candidats) :
sorties structurées, erreurs et délai (kata 9yfe, lot 3).

Usage :
    uv run pytest andre-mcp/tests/test_resultats_structure.py
"""

import asyncio
import json
import time

import pytest
from test_panels_structure import FIGEES, REQUETE_SANS_FIN, appeler, base, chemin, structure  # noqa: F401

import query_elections
import andre_mcp.server as serveur
from andre_mcp.elections import RESULTATS

LEGI, LEGI22, DPMT = "2024_legi_t1", "2022_legi_t1", "2021_dpmt_t1"
FAMILLES = {"by_family": True}

# (arguments, commande figée équivalente)
CAS = [
    ({"action": "list_elections"}, "--list-elections"),
    ({"action": "list_ferd_elections"}, "--list-ferd-elections"),
    ({"action": "list_candidature_elections"}, "--list-candidature-elections"),
    ({"action": "query_results", "election_id": LEGI, "commune_code": "13022"},
     f"--election {LEGI} --commune 13022"),
    ({"action": "query_results", "election_id": LEGI, "commune_code": "13022", "use_ferd_coding": True},
     f"--election {LEGI} --commune 13022 --ferd-nuance"),
    ({"action": "query_results", "election_id": LEGI22, "commune_code": "13022", "nuance_level": 3},
     f"--election {LEGI22} --commune 13022 --nuance-level 3"),
    ({"action": "query_results", "election_id": LEGI, "departement_code": "13", "limit": 3},
     f"--election {LEGI} --departement 13 --limit 3"),
    ({"action": "query_results", "election_id": "2022_pres_t1", "commune_code": "ZA120"},
     "--election 2022_pres_t1 --commune ZA120"),
    ({"action": "query_results", "election_id": "2024_euro_t1", "region_code": "93"} | FAMILLES,
     "--election 2024_euro_t1 --region 93 --by-family"),
    ({"action": "query_results", "election_id": "2024_euro_t1"} | FAMILLES,
     "--election 2024_euro_t1 --by-family"),
    ({"action": "query_results", "election_id": "2020_muni_t2", "commune_code": "13022"},
     "--election 2020_muni_t2 --commune 13022"),
    ({"action": "query_results", "election_id": "2024_legi_t2", "commune_code": "99999"},
     "--election 2024_legi_t2 --commune 99999"),
    ({"action": "query_results", "election_id": LEGI, "bureau_id": "13022_0001"},
     f"--election {LEGI} --bureau 13022_0001"),
    ({"action": "query_circonscription", "election_id": LEGI, "departement_code": "13",
      "circonscription_code": "09"}, f"--election {LEGI} --departement 13 --circonscription 09"),
    ({"action": "query_circonscription", "election_id": LEGI22, "departement_code": "13",
      "circonscription_code": "09"} | FAMILLES,
     f"--election {LEGI22} --departement 13 --circonscription 09 --by-family"),
    ({"action": "query_canton", "election_id": DPMT, "departement_code": "13", "canton_code": "13"},
     f"--election {DPMT} --departement 13 --canton 13"),
    ({"action": "query_canton", "election_id": DPMT, "departement_code": "13", "canton_code": "99"},
     f"--election {DPMT} --departement 13 --canton 99"),
    ({"action": "query_bureau", "election_id": LEGI22, "commune_code": "13022", "bureau_code": "0001"} | FAMILLES,
     f"--election {LEGI22} --commune 13022 --bureau-code 0001 --by-family"),
    ({"action": "query_bureau", "election_id": LEGI, "bureau_id": "13022_9999"},
     f"--election {LEGI} --bureau 13022_9999"),
    ({"action": "list_bureaux", "election_id": LEGI, "commune_code": "13028"},
     f"--election {LEGI} --commune 13028 --list-bureaux"),
    ({"action": "list_circonscriptions", "election_id": LEGI, "departement_code": "13"},
     f"--election {LEGI} --departement 13 --list-circonscriptions"),
    ({"action": "list_cantons", "election_id": DPMT, "departement_code": "99"},
     f"--election {DPMT} --departement 99 --list-cantons"),
    ({"action": "query_by_bureau", "election_id": LEGI, "commune_code": "13022", "with_sociodem": True, "limit": 10},
     f"--election {LEGI} --commune 13022 --by-bureau --with-sociodem --limit 10"),
    ({"action": "query_by_bureau", "election_id": LEGI22, "commune_code": "13022", "limit": 12},
     f"--election {LEGI22} --commune 13022 --by-bureau --limit 12"),
    ({"action": "query_by_bureau", "election_id": LEGI, "commune_code": "13028", "candidate_name": "BURRONI"},
     f"--election {LEGI} --commune 13028 --by-bureau --candidate BURRONI"),
    ({"action": "rank_bureaux", "election_id": LEGI, "commune_code": "13028"},
     f"--election {LEGI} --commune 13028 --rank-bureaux"),
    ({"action": "rank_bureaux", "election_id": LEGI, "commune_code": "13028", "rank_metric": "abstention",
      "order": "asc", "limit": 5},
     f"--election {LEGI} --commune 13028 --rank-bureaux --metric abstention --order asc --limit 5"),
    ({"action": "rank_bureaux", "election_id": LEGI, "departement_code": "13", "rank_metric": "family",
      "family_name": "Gauche", "limit": 5},
     f"--election {LEGI} --departement 13 --rank-bureaux --metric family --family Gauche --limit 5"),
    ({"action": "search_candidate", "candidate_query": "danielle milon"}, "--search-candidate 'danielle milon'"),
    ({"action": "search_candidate", "candidate_query": "introuvable"}, "--search-candidate introuvable"),
    # Cette action échouait toujours : le serveur passait deux options inconnues de la CLI.
    ({"action": "query_candidatures", "election_id": "2026_muni_t1", "departement_code": "13",
      "nuance_code": "LRN", "limit": 5, "offset": 5},
     "--election 2026_muni_t1 --departement 13 --candidatures --nuance LRN --limit 5 --offset 5"),
    ({"action": "query_candidatures", "election_id": "2026_muni_t1", "commune_code": "13022",
      "candidate_search": "milon,farsy"},
     "--election 2026_muni_t1 --commune 13022 --candidatures --candidate-search 'milon,farsy'"),
    ({"action": "query_candidatures", "election_id": "2026_muni_t1", "commune_code": "99999"},
     "--election 2026_muni_t1 --commune 99999 --candidatures"),
]
AVEC_JSON = ("query_by_bureau", "rank_bureaux", "search_candidate")


@pytest.mark.parametrize("arguments, commande", CAS, ids=[c for _, c in CAS])
def test_identique_a_la_cli(arguments, commande):
    """Même texte que la CLI, mêmes champs et valeurs que `--json` quand il existe."""
    [reponse] = appeler(arguments)
    assert reponse.content[0].text == FIGEES[commande]["stdout"].strip()
    resultat = structure(reponse)
    assert resultat["action"] == arguments["action"]
    lignes = resultat["matches"] if "matches" in resultat else resultat["results"]
    assert bool(lignes) != bool(resultat["note"])  # une liste vide s'explique, une liste pleine non
    if arguments["action"] in AVEC_JSON or resultat.get("niveau") in ("commune", "national"):
        attendu = json.loads(FIGEES[f"{commande} --json"]["stdout"], parse_constant=lambda _: None)
        assert {k: v for k, v in resultat.items() if k in attendu} == attendu


def test_valeurs_et_avertissements_structures():
    """Chiffres, dénominateur, codage FERD et données absentes ne sont pas que dans le texte."""
    commune, ferd, region, elu, bureau = map(structure, appeler(
        {"action": "query_results", "election_id": LEGI, "commune_code": "13022"} | FAMILLES,
        {"action": "query_results", "election_id": LEGI22, "commune_code": "13022"},
        {"action": "query_results", "election_id": "2004_regi_t2", "region_code": "93"},
        {"action": "query_results", "election_id": "2020_muni_t2", "commune_code": "13022"},
        {"action": "query_by_bureau", "election_id": LEGI22, "commune_code": "13022", "limit": 2}))
    assert (commune["niveau"], commune["ferd"], commune["pct_note"]) == ("commune", False, None)
    con = query_elections.get_connection(threads=1)
    [(exprimes,)] = con.execute('SELECT SUM("Exprimés") FROM general_results WHERE id_election = ? '
                                "AND id_brut_miom LIKE '13022_%'", [LEGI]).fetchall()
    con.close()
    for ligne in commune["results"]:
        assert ligne["pct_exprimes"] == round(100 * ligne["total_voix"] / int(exprimes), 2)
    assert ferd["ferd"] and ferd["nuance_level"] == 2 and "auto-enabled" in ferd["avis"]
    assert bureau["ferd"] == {"enabled": True, "level": 2} and "auto-enabled" in bureau["avis"]
    assert region["niveau"] == "region" and "Alpes-Maritimes" in region["pct_note"]
    assert "premier tour" in elu["note"]


def test_commune_plus_precise_que_son_departement():
    """Un modèle donne souvent les deux : la réponse porte sur la commune demandée."""
    seule, avec_departement = appeler(CAS[3][0], CAS[3][0] | {"departement_code": "13", "region_code": "93"})
    assert structure(seule)["niveau"] == "commune"
    assert structure(seule) == structure(avec_departement)


@pytest.mark.parametrize("arguments, message", [
    ({"action": "query_results"}, "election_id requis"),
    ({"action": "query_results", "election_id": LEGI, "region_code": "introuvable"}, "Region not found"),
    ({"action": "query_results", "election_id": LEGI, "bureau_code": "0001"}, "commune_code"),
    ({"action": "query_circonscription", "election_id": LEGI, "departement_code": "13"},
     "circonscription_code requis"),
    ({"action": "query_circonscription", "election_id": "2024_euro_t1", "departement_code": "13",
      "circonscription_code": "09"}, "only available for legislative"),
    ({"action": "query_canton", "election_id": DPMT, "canton_code": "13"}, "departement_code requis"),
    ({"action": "query_bureau", "election_id": LEGI}, "bureau_id"),
    ({"action": "list_bureaux", "election_id": LEGI}, "commune_code requis"),
    ({"action": "list_circonscriptions", "election_id": LEGI}, "departement_code requis"),
    ({"action": "list_circonscriptions", "election_id": "2024_euro_t1", "departement_code": "13"},
     "only available for legislative"),
    ({"action": "list_cantons", "departement_code": "13"}, "election_id requis"),
    ({"action": "query_by_bureau", "election_id": LEGI}, "commune_code ou departement_code requis"),
    ({"action": "rank_bureaux", "election_id": LEGI, "commune_code": "13028", "rank_metric": "family"},
     "family_name requis"),
    ({"action": "rank_bureaux", "election_id": LEGI, "commune_code": "13028", "rank_metric": "inconnue"},
     "rank_metric doit valoir"),
    ({"action": "query_results", "election_id": LEGI, "commune_code": "13028", "nuance_level": 4},
     "nuance_level doit valoir"),
    ({"action": "search_candidate"}, "candidate_query requis"),
    ({"action": "query_candidatures", "election_id": "2020_muni_t1"}, "No candidatures data"),
    ({"action": "query_candidatures", "election_id": "2026_muni_t1", "scrutin_type": "inconnu"},
     "scrutin_type doit valoir"),
    ({"action": "inconnue", "election_id": LEGI}, "action inconnue"),
])
def test_erreur_signalee(arguments, message):
    [reponse] = appeler(arguments)
    assert reponse.isError
    assert reponse.content[0].text.startswith("Erreur : ") and message in reponse.content[0].text


@pytest.mark.parametrize("requete_lente", range(4))
@pytest.mark.parametrize("arguments", [
    CAS[3][0], CAS[6][0], CAS[8][0], CAS[10][0], CAS[14][0], CAS[15][0], CAS[17][0], CAS[22][0], CAS[27][0],
    CAS[28][0], CAS[30][0]], ids=lambda a: f"{a['action']}-{a.get('election_id')}")
def test_calcul_trop_long_interrompu(monkeypatch, arguments, requete_lente):
    """Quelle que soit la requête qui dure, aucun `except` n'avale l'interruption."""
    monkeypatch.setattr(serveur, "_CALCUL_DUREE_MAX", 0.3)
    ouvrir = query_elections.get_connection

    class Lente:
        def __init__(self, con):
            self.con, self.requetes, self.interrompue = con, 0, False

        def execute(self, *args):
            assert not self.interrompue, "le calcul continue après son interruption"
            self.requetes += 1
            if self.requetes - 1 != requete_lente:
                return self.con.execute(*args)
            self.interrompue = True
            return self.con.execute(REQUETE_SANS_FIN)

        def __getattr__(self, nom):
            return getattr(self.con, nom)

    connexions = []
    monkeypatch.setattr(query_elections, "get_connection",
                        lambda **k: connexions.append(Lente(ouvrir(**k))) or connexions[-1])
    debut = time.monotonic()
    [reponse] = appeler(arguments)
    assert time.monotonic() - debut < 5
    if connexions[0].interrompue:  # sinon l'action fait moins de requêtes
        assert reponse.isError and "délai (0.3 s)" in reponse.content[0].text


def test_aucun_sous_processus(monkeypatch):
    """Ni script lancé, ni reconstruction de la base depuis le serveur."""
    def interdit(*_, **__):
        raise AssertionError("sous-processus lancé")

    monkeypatch.setattr("subprocess.run", interdit)
    monkeypatch.setattr("subprocess.Popen", interdit)
    monkeypatch.setattr(query_elections, "check_missing_nuances", interdit)
    assert not [r.content[0].text for r in appeler(*(a for a, _ in CAS)) if r.isError]


def test_actions_documentees():
    outils = {o.name: o for o in asyncio.run(serveur.create_server().list_tools())}
    assert [a for a in RESULTATS if a not in outils["query_elections"].description] == []

