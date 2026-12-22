"""Convertit les résultats agrégés de data.gouv.fr vers le format attendu par André.

Le jeu « Données des élections agrégées » a changé de structure en janvier 2026 :
colonnes renommées (`exprimes`, `code_bv`…), code commune complet, identifiants
d'outre-mer en code INSEE (`97101_0001` au lieu de `ZA101_0001`). Toute la base
(vues, table REU, sociodémographie, cantons) repose sur l'ancien format : on convertit
au téléchargement plutôt que de toucher à tout le reste.

Une copie identique vit dans andre-mcp/src/andre_mcp/ (paquet publié seul) ;
test_conversion_resultats.py vérifie qu'elles ne divergent pas.
"""

from pathlib import Path

import duckdb

# Nouveau nom → ancien nom. None : colonne calculée plus bas.
COLONNES_COMMUNES = {
    "id_election": "id_election",
    "id_brut_miom": None,
    "code_departement": None,
    "code_commune": None,
    "code_bv": "Code du b.vote",
}
COLONNES = {
    "general": {
        **COLONNES_COMMUNES,
        "libelle_departement": "Libellé du département",
        "libelle_commune": "Libellé de la commune",
        "inscrits": "Inscrits",
        "abstentions": "Abstentions",
        "ratio_abstentions_inscrits": "% Abs/Ins",
        "votants": "Votants",
        "ratio_votants_inscrits": "% Vot/Ins",
        "blancs": "Blancs",
        "ratio_blancs_inscrits": "% Blancs/Ins",
        "ratio_blancs_votants": "% Blancs/Vot",
        "nuls": "Nuls",
        "ratio_nuls_inscrits": "% Nuls/Ins",
        "ratio_nuls_votants": "% Nuls/Vot",
        "exprimes": "Exprimés",
        "ratio_exprimes_inscrits": "% Exp/Ins",
        "ratio_exprimes_votants": "% Exp/Vot",
        "code_canton": "Code du canton",
        "libelle_canton": "Libellé du canton",
        "code_circonscription": "Code de la circonscription",
        "libelle_circonscription": "Libellé de la circonscription",
    },
    "candidats": {
        **COLONNES_COMMUNES,
        "no_panneau": "N°Panneau",
        "voix": "Voix",
        "ratio_voix_inscrits": "% Voix/Ins",
        "ratio_voix_exprimes": "% Voix/Exp",
        "nuance": "Nuance",
        "sexe": "Sexe",
        "nom": "Nom",
        "prenom": "Prénom",
        "liste": "Liste",
        "libelle_abrege_liste": "Libellé Abrégé Liste",
        "libelle_etendu_liste": "Libellé Etendu Liste",
        "nom_tete_liste": "Nom Tête de Liste",
        "binome": "Binôme",
    },
}

# Listes aux européennes 2019, nom abrégé → nom complet. Les noms abrégés sont désormais
# publiés en majuscules, or André en tire la famille politique à la casse près
# (EURO_2019_LISTE_MAPPING, enrich_nuances.py) ; les noms complets ne sont plus publiés.
LISTES_2019 = {
    "Alliance Jaune": "Alliance Jaune, La Révolte Par Le Vote",
    "Allons Enfants": "Allons Enfants",
    "Debout La France": "Le Courage De Défendre Les Français Avec Nicolas Dupont-Aignan. Debout La France ! - Cnip",
    "Décroissance 2019": "Décroissance 2019",
    "Démocratie Représentative": "Démocratie Représentative",
    "Ensemble Patriotes": "Ensemble Patriotes Et Gilets Jaunes : Pour La France, Sortons De L'Union Européenne !",
    "Ensemble Pour Le Frexit": "Ensemble Pour Le Frexit",
    "Envie D'Europe": "Envie D'Europe Écologique Et Sociale",
    "Esperanto": "Espéranto - Langue Commune Équitable Pour L'Europe",
    "Europe Au Service Peuples": "Une Europe Au Service Des Peuples",
    "Europe Écologie": "Europe Écologie",
    "Initiative Citoyenne": "Mouvement Pour L'Initiative Citoyenne",
    "La France Insoumise": "La France Insoumise",
    "La Ligne Claire": "La Ligne Claire",
    "Les Européens": "Les Européens",
    "Les Oublies De L'Europe": "Les Oubliés De L'Europe - Artisans, Commerçants, Professions Libérales Et Indépendants - Acpli -",
    "Liste Citoyenne": "Liste Citoyenne Du Printemps Européen Avec Benoît Hamon Soutenue Par Génération.S Et Dème-Diem 25",
    "Liste De La Reconquête": "Liste De La Reconquête",
    "Lutte Ouvrière": "Lutte Ouvrière - Contre Le Grand Capital, Le Camp Des Travailleurs",
    "Neutre Et Actif": "Neutre Et Actif",
    "Pace": "Pace - Parti Des Citoyens Européens",
    "Parti Animaliste": "Parti Animaliste",
    "Parti Fed. Européen": "Parti Fédéraliste Européen - Pour Une Europe Qui Protège Ses Citoyens",
    "Parti Pirate": "Parti Pirate",
    "Pour L'Europe Des Gens": "Pour L'Europe Des Gens Contre L'Europe De L'Argent",
    "Prenez Le Pouvoir": "Prenez Le Pouvoir, Liste Soutenue Par Marine Le Pen",
    "Renaissance": "Renaissance Soutenue Par La République En Marche, Le Modem Et Ses Partenaires",
    "Révolutionnaire": "Parti Révolutionnaire Communistes",
    "Udlef": "Udlef (Union Démocratique Pour La Liberté Égalité Fraternité)",
    "Une France Royale": "Une France Royale Au Coeur De L'Europe",
    "Union Droite-Centre": "Union De La Droite Et Du Centre",
    "Urgence Écologie": "Urgence Écologie",
    "À Voix Égales": "À Voix Égales",
    "Évolution Citoyenne": "Évolution Citoyenne",
}


def _tableau_sql(textes) -> str:
    return "[" + ", ".join("'" + t.replace("'", "''") + "'" for t in textes) + "]"


# Rang de la liste (0 si inconnue ou si autre scrutin)
_RANG_2019 = (f"CASE WHEN id_election LIKE '2019_euro%' THEN COALESCE(list_position("
              f"{_tableau_sql(n.upper() for n in LISTES_2019)}, upper(libelle_abrege_liste)), 0) ELSE 0 END")
_LISTE_2019_ABREGE = f"{_tableau_sql(LISTES_2019)}[{_RANG_2019}]"
_LISTE_2019_COMPLET = f"{_tableau_sql(LISTES_2019.values())}[{_RANG_2019}]"

# Législatives 2024 : le premier tour est publié avec ZA pour les bureaux et 971 pour les
# candidats. On garde les codes INSEE, comme en 2026 et dans le CSV des circonscriptions.
_LEGI_2024 = "id_election LIKE '2024_legi%'"
_DEPARTEMENT = f"""CASE WHEN {_LEGI_2024} THEN CASE code_departement
    WHEN 'ZA' THEN '971' WHEN 'ZB' THEN '972' WHEN 'ZC' THEN '973' WHEN 'ZD' THEN '974'
    WHEN 'ZS' THEN '975' WHEN 'ZM' THEN '976' WHEN 'ZW' THEN '986' WHEN 'ZP' THEN '987'
    WHEN 'ZN' THEN '988' ELSE code_departement END ELSE code_departement END"""

# Code commune sans son département. Outre-mer : 97101 → 101, 98601 → 001.
# À partir de 2026, le ministère emploie les codes INSEE partout.
_OUTRE_MER = ("(regexp_matches(code_departement, '^(Z[A-Y]|9[78][0-9])$') "
              f"AND id_election < '2026' AND NOT {_LEGI_2024})")
_COMMUNE = f"""CASE
    WHEN {_OUTRE_MER} AND code_commune LIKE '97%' THEN substr(code_commune, 3)
    WHEN {_OUTRE_MER} AND code_commune LIKE '98%' THEN '0' || substr(code_commune, 4)
    ELSE substr(code_commune, length({_DEPARTEMENT}) + 1) END"""


def convertir_resultats(source: Path, cible: Path, table: str, sans_muni_2026: bool = True) -> None:
    """Écrit `cible`, à l'ancien format, depuis le Parquet publié `source`.

    Args:
        table: "general" ou "candidats".
        sans_muni_2026: écarte les municipales 2026, qu'André lit dans les fichiers
            muni_2026_* (ils ont en plus les conseils d'arrondissement).

    Raises:
        ValueError: colonnes attendues absentes. `cible` n'est alors pas touchée.
    """
    colonnes = COLONNES[table]
    con = duckdb.connect()
    try:
        presentes = {r[0] for r in con.execute(
            "SELECT name FROM parquet_schema(?)", [str(source)]).fetchall()}
        absentes = [c for c in colonnes if c not in presentes]
        if absentes:
            raise ValueError(f"format inattendu, colonnes absentes : {', '.join(absentes)}")

        selection = [f'"{ancien}"' if nouveau == ancien else f'{nouveau} AS "{ancien}"'
                     for nouveau, ancien in colonnes.items() if ancien]
        if table == "candidats":
            remplacements = {
                # Seul scrutin codé M/F au lieu de H/F
                "sexe ": f"CASE WHEN {_LEGI_2024} AND sexe = 'M' THEN 'H' ELSE sexe END AS \"Sexe\"",
                "libelle_abrege_liste ": f"COALESCE({_LISTE_2019_ABREGE}, libelle_abrege_liste) "
                                         'AS "Libellé Abrégé Liste"',
                "libelle_etendu_liste ": f"COALESCE(libelle_etendu_liste, {_LISTE_2019_COMPLET}) "
                                         'AS "Libellé Etendu Liste"',
            }
            selection = [next((r for debut, r in remplacements.items() if s.startswith(debut)), s)
                         for s in selection]
        filtre = "WHERE id_election NOT LIKE '2026_muni%'" if sans_muni_2026 else ""
        provisoire = cible.with_name(cible.name + ".tmp")
        source_sql, provisoire_sql = (str(p).replace("'", "''") for p in (source, provisoire))
        con.execute(f"""
            COPY (
                SELECT {', '.join(selection)},
                       {_DEPARTEMENT} AS "Code du département",
                       _commune AS "Code de la commune",
                       CASE WHEN {_OUTRE_MER} THEN code_departement || _commune || '_' || code_bv
                            ELSE id_brut_miom END AS id_brut_miom
                FROM (SELECT *, {_COMMUNE} AS _commune FROM read_parquet('{source_sql}') {filtre})
            ) TO '{provisoire_sql}' (FORMAT parquet, COMPRESSION zstd)
        """)
        provisoire.replace(cible)
    finally:
        con.close()
