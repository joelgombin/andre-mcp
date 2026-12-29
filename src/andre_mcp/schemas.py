"""Schémas de sortie des outils MCP (`outputSchema` et `structuredContent`).

Ils vivent dans le paquet, et non à côté des calculs, parce que le serveur les déclare au
démarrage, y compris dans l'image publique qui n'embarque pas les scripts du monorepo.
Un champ inattendu est refusé : un avertissement ajouté au calcul ne peut pas se perdre.
"""

import math
from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, WithJsonSchema


def _sans_nan(valeur: Any) -> Any:
    """NaN n'existe pas en JSON : une donnée absente devient null."""
    return None if isinstance(valeur, float) and math.isnan(valeur) else valeur


Nombre = Annotated[float | None, BeforeValidator(_sans_nan)]
Entier = Annotated[int | None, BeforeValidator(_sans_nan)]
Texte = Annotated[str | None, BeforeValidator(_sans_nan)]


class _Schema(BaseModel):
    model_config = ConfigDict(extra="forbid")


class VariableSociodem(_Schema):
    nom: str
    description: str
    categorie: Literal["indices", "pourcentages", "population", "revenus"]


class VariablesSociodem(_Schema):
    action: Literal["list_variables"] = "list_variables"
    variables: list[VariableSociodem]


class ProfilSociodem(_Schema):
    action: Literal["profile"] = "profile"
    territoire: str
    commune_code: str
    nb_bureaux: int
    valeurs: dict[str, Nombre] | None  # None : aucun bureau trouvé, voir `note`
    note: str | None = None
    source: str


class IndicesBureau(_Schema):
    id_brut_miom: str
    code_commune: str
    indice_vieillissement: Nombre
    indice_bourgeoisie: Nombre
    indice_precarite: Nombre
    indice_cosmopolitisme: Nombre
    taux_chomage: Nombre
    pct_cadres: Nombre
    pct_ouvriers: Nombre
    pct_diplomes_sup: Nombre
    pct_proprietaires: Nombre
    pct_locataires_hlm: Nombre
    pop_estimee: Nombre


class IndicesSociodem(_Schema):
    action: Literal["indices"] = "indices"
    commune_code: str
    bureaux: list[IndicesBureau]
    note: str | None = None
    source: str


class BureauClasse(_Schema):
    id_brut_miom: str
    code_commune: str
    valeur: Nombre
    pop_estimee: Nombre


class ClassementSociodem(_Schema):
    action: Literal["rank"] = "rank"
    variable: str
    commune_code: str
    ordre: Literal["asc", "desc"]
    limite: int
    bureaux: list[BureauClasse]
    note: str | None = None
    source: str


class TerritoireCompare(_Schema):
    territoire: str
    nb_bureaux: int
    valeurs: dict[str, Nombre]


class ComparaisonSociodem(_Schema):
    action: Literal["compare"] = "compare"
    territoires: list[TerritoireCompare]
    source: str


ResultatSociodem = (
    VariablesSociodem | ProfilSociodem | IndicesSociodem | ClassementSociodem | ComparaisonSociodem
)


# --- query_admin : mêmes noms de champs que `query_admin.py --json` ---


class CommuneTrouvee(_Schema):
    code: str
    nom: str
    departement_code: Texte
    departement_nom: Texte
    region_code: Texte
    region_nom: Texte
    code_epci: Texte
    nom_epci: Texte
    type_epci: Texte
    population: Entier
    zone: Texte
    anciens_noms: Texte


class CommunesTrouvees(_Schema):
    action: Literal["search_commune"] = "search_commune"
    search_term: str
    results: list[CommuneTrouvee]
    limite: int
    note: str | None = None


class CirconscriptionCommune(_Schema):
    code_circonscription: str
    intitule: Texte
    is_partial: bool


class Mairie(_Schema):
    nom: Texte
    adresse: Texte
    telephone: Texte
    courriel: Texte
    site_internet: Texte
    horaires: Texte
    url_annuaire: Texte


class Commune(_Schema):
    code: str
    nom: str
    type: Texte = None
    zone: Texte = None
    population: Entier = None
    departement_code: Texte = None
    departement_nom: Texte = None
    region_code: Texte = None
    region_nom: Texte = None
    arrondissement: Texte = None
    code_epci: Texte = None
    nom_epci: Texte = None
    type_epci: Texte = None
    codes_postaux: Texte = None
    siren: Texte = None
    anciens_codes: Texte = None
    anciens_noms: Texte = None
    circonscriptions: list[CirconscriptionCommune]
    mairie: Mairie | None


class FicheCommune(_Schema):
    action: Literal["get_commune"] = "get_commune"
    commune: Commune


class CommuneCodePostal(_Schema):
    code: str
    nom: str
    departement_nom: Texte
    region_nom: Texte
    nom_epci: Texte
    population: Entier
    codes_postaux: str


class CommunesCodePostal(_Schema):
    action: Literal["search_postal"] = "search_postal"
    postal_code: str
    results: list[CommuneCodePostal]
    note: str | None = None


class EpciListe(_Schema):
    code: str
    nom: str
    type: Texte
    population_municipale: Entier
    nb_membres: Entier


class ListeEpci(_Schema):
    action: Literal["list_epci"] = "list_epci"
    departement: str | None
    results: list[EpciListe]
    limite: int | None  # None : liste complète du département
    note: str | None = None


class CommuneMembre(_Schema):
    code: str
    nom: str
    departement_nom: Texte
    population: Entier


class Epci(_Schema):
    code: str
    nom: str
    type: Texte = None
    mode_financement: Texte = None
    population_totale: Entier = None
    population_municipale: Entier = None
    nb_membres: Entier = None
    communes_membres: list[CommuneMembre]


class FicheEpci(_Schema):
    action: Literal["get_epci"] = "get_epci"
    epci: Epci


class Canton(_Schema):
    code_departement: str
    code_canton: str
    nom_canton: str


class ListeCantons(_Schema):
    action: Literal["list_cantons"] = "list_cantons"
    departement: str | None
    results: list[Canton]
    note: str | None = None


class Departement(_Schema):
    code: str
    nom: str
    region_nom: Texte
    nb_communes: int


class ListeDepartements(_Schema):
    action: Literal["list_departements"] = "list_departements"
    results: list[Departement]


class Region(_Schema):
    code: str
    nom: str
    nb_departements: int
    nb_communes: int
    population_totale: Entier


class ListeRegions(_Schema):
    action: Literal["list_regions"] = "list_regions"
    results: list[Region]


ResultatAdmin = (
    CommunesTrouvees | FicheCommune | CommunesCodePostal | ListeEpci | FicheEpci
    | ListeCantons | ListeDepartements | ListeRegions
)


# --- query_elus : noms des colonnes BRÉF, comme `query_elus.py --json` ---


class EluTrouve(_Schema):
    IndividualId: str
    LastName: Texte
    FirstName: Texte
    Gender: Texte
    BirthDate: Texte
    nb_mandats: int
    types_mandats: Texte


class ElusTrouves(_Schema):
    action: Literal["search_elu"] = "search_elu"
    search_term: str
    results: list[EluTrouve]
    limite: int
    note: str | None = None


class TypeMandat(_Schema):
    MandateType: Texte
    nb_mandats: int
    nb_individus: int
    premiere_date: Texte
    derniere_date: Texte


class TypesMandats(_Schema):
    action: Literal["list_mandate_types"] = "list_mandate_types"
    results: list[TypeMandat]


class Mandat(_Schema):
    IndividualId: str
    LastName: Texte
    FirstName: Texte
    Gender: Texte
    MandateType: Texte
    MandateStartDate: Texte
    MandateEndDate: Texte
    IndividualUsedName: Texte
    AreaName: Texte
    AreaType: Texte
    AreaCode: Texte
    PoliticalNuanceName: Texte
    ProfessionName: Texte
    Fonctions: Texte
    CircoDescription: Texte


class ListeElus(_Schema):
    action: Literal["list_elus"] = "list_elus"
    results: list[Mandat]
    limite: int
    note: str | None = None


ResultatElus = ElusTrouves | TypesMandats | ListeElus


# --- query_dlp : mêmes noms de champs que `query_dlp.py --json` ---


class _PartsClasses(_Schema):
    pct_cdom: Nombre
    pct_cmoy: Nombre
    pct_csub: Nombre
    pct_ret: Nombre
    pct_autres: Nombre


class LigneSyntheseDlp(_PartsClasses):
    nb_candidats: int
    nb_communes: int
    nb_departements: int
    nb_listes: int
    nb_femmes: int
    nb_hommes: int
    pct_femmes: Nombre
    nb_sortants: int
    pct_sortants: Nombre
    nb_cdom: int
    nb_cmoy: int
    nb_csub: int
    nb_ret: int
    nb_autres: int


class SyntheseDlp(_Schema):
    action: Literal["summary"] = "summary"
    results: list[LigneSyntheseDlp]
    note: str | None = None


class LigneCompositionDlp(_PartsClasses):
    """Les effectifs par classe ne sont calculés qu'à la commune."""
    code_commune: Texte = None
    code_departement: Texte = None
    nb_candidats: int
    nb_communes: Entier = None
    nb_departements: Entier = None
    nb_listes: Entier = None
    nb_femmes: Entier = None
    nb_hommes: Entier = None
    pct_femmes: Nombre
    nb_cdom: Entier = None
    nb_cmoy: Entier = None
    nb_csub: Entier = None
    nb_ret: Entier = None
    nb_autres: Entier = None
    nb_sortants: Entier = None
    pct_sortants: Nombre


class CompositionDlp(_Schema):
    action: Literal["composition"] = "composition"
    territoire: str
    results: list[LigneCompositionDlp]
    note: str | None = None


class LignePariteDlp(_Schema):
    sexe: Texte
    classe_sociale: Texte
    nb: int
    pct_dans_sexe: Nombre
    pct_total: Nombre


class PariteDlp(_Schema):
    action: Literal["parite"] = "parite"
    results: list[LignePariteDlp]
    note: str | None = None


class LigneListeDlp(_PartsClasses):
    code_commune: Texte
    code_departement: Texte
    numero_panneau: Entier
    liste_nom: Texte
    nb_candidats: int
    nb_femmes: int
    pct_femmes: Nombre
    nb_sortants: int


class ListesDlp(_Schema):
    action: Literal["listes"] = "listes"
    results: list[LigneListeDlp]
    limite: int
    note: str | None = None


class CandidatDlp(_Schema):
    code_commune: Texte
    code_departement: Texte
    numero_panneau: Entier
    liste_nom: Texte
    nom: Texte
    prenom: Texte
    sexe: Texte
    classe_sociale: Texte
    profession_brute: Texte
    tete_de_liste: bool | None
    rang_liste: Entier
    sortant: bool | None
    etiquette_politique: Texte


class CandidatsDlp(_Schema):
    action: Literal["candidats"] = "candidats"
    results: list[CandidatDlp]
    limite: int
    note: str | None = None


class LigneProfessionDlp(_Schema):
    profession_brute: Texte
    classe_sociale: Texte
    nb: int
    pct: Nombre


class ProfessionsDlp(_Schema):
    action: Literal["professions"] = "professions"
    results: list[LigneProfessionDlp]
    limite: int
    note: str | None = None


class LigneSortantsDlp(_Schema):
    classe_sociale: Texte
    sexe: Texte
    nb: int
    pct_total: Nombre
    nb_tetes_de_liste: int


class SortantsDlp(_Schema):
    action: Literal["sortants"] = "sortants"
    results: list[LigneSortantsDlp]
    note: str | None = None


ResultatDlp = (
    SyntheseDlp | CompositionDlp | PariteDlp | ListesDlp | CandidatsDlp | ProfessionsDlp | SortantsDlp
)


# --- simulate_fusions : mêmes noms de champs que `fusion_simulator.py` ---


class StatutListe(_Schema):
    name: str
    nuance: str
    votes_t1: int
    pct_exprimes_t1: float
    status: Literal["maintien", "fusion_possible", "eliminee"]


class StatutsListes(_Schema):
    action: Literal["status"] = "status"
    election_id: str
    commune_code: str
    statuses: list[StatutListe]


class SiegesListe(_Schema):
    list_name: str
    prime_seats: int
    proportional_seats: int
    total_seats: int
    has_majority: bool


class ScenarioFusion(_Schema):
    description: str
    maintained_lists: list[str]
    fusions: dict[str, list[str]]
    estimated_votes_t2: dict[str, int]
    seat_allocation: list[SiegesListe]
    majority_list: str | None


class SimulationFusions(_Schema):
    action: Literal["simulate"] = "simulate"
    election_id: str
    commune_code: str
    report_rate: float
    acquise_au_premier_tour: bool
    scenarios: list[ScenarioFusion]
    note: str | None = None


ResultatFusions = StatutsListes | SimulationFusions


# --- query_elections : mêmes noms de champs que `query_elections.py --json` ---

# Ligne dont les colonnes dépendent de la demande (score_<scrutin>, pct_<nuance>…).
Cellule = Annotated[bool | int | float | str | None, BeforeValidator(_sans_nan)]
# Schéma déclaré sans le type des cellules, que Pydantic contrôle déjà : chaque appel est revalidé
# contre toutes les formes de réponse, ce qui prenait 1,5 s pour 1 000 lignes.
Ligne = Annotated[dict[str, Cellule], WithJsonSchema({"type": "object"})]


class LigneComparaison(_Schema):
    groupe: str
    voix_base: Nombre
    pct_base: Nombre
    voix_compare: Nombre
    pct_compare: Nombre
    delta_pp: Nombre


class ComparaisonElections(_Schema):
    action: Literal["compare_elections"] = "compare_elections"
    base_election: str
    compare_to: str
    territory: str
    groupby: Literal["famille", "candidate"]
    results: list[LigneComparaison]
    scrutins_sans_donnees: list[str]
    note: str


class VainqueurCirconscription(_Schema):
    circonscription_code: str
    circonscription_intitule: Texte
    candidat: Texte
    prenom: Texte
    Nuance: Texte
    total_voix: Entier
    pct_exprimes: Nombre


class VainqueursCirconscriptions(_Schema):
    action: Literal["query_all_circonscriptions"] = "query_all_circonscriptions"
    election_id: str
    territory: str
    n_circonscriptions: int
    winners: list[VainqueurCirconscription]
    circonscriptions_sans_resultat: list[str]
    note: str


class AgregatReserve(_Schema):
    score_moyen_exp: Nombre
    abst_moyen: Nombre


class ReserveVoix(_Schema):
    action: Literal["vote_reserve"] = "vote_reserve"
    commune: str
    famille: str
    scrutins: list[str]
    n_bureaux: int
    aggregats_par_scrutin: dict[str, AgregatReserve]
    bureaux_echantillon: list[Ligne]
    data_file: str
    note: str


class SelectionCommunes(_Schema):
    action: Literal["select_communes"] = "select_communes"
    n_communes: int
    metric: str | list[str] | None
    critères: Ligne
    communes: list[Ligne]
    data_file: str | None = None  # panel complet, au-delà de 200 communes
    note: str | None = None


class EvolutionSujet(_Schema):
    """Un sujet : `ensemble`. Plusieurs : `sujets`, `ensembles`, et une colonne `sujet`."""
    action: Literal["cross_election_panel"] = "cross_election_panel"
    sujet: str
    scrutins: list[str]
    perimetre: Literal["national", "filtré"]
    n_communes: int
    communes: list[Ligne]
    ensemble: dict[str, Nombre] | None = None
    sujets: list[str] | None = None
    ensembles: dict[str, dict[str, Nombre]] | None = None
    sujets_sans_donnees: list[str] | None = None
    group_by: Literal["region", "departement"] | None = None
    groupes: list[Ligne] | None = None
    data_file: str | None = None
    note: str


class PivotBureaux(_Schema):
    action: Literal["bureau_breakdown"] = "bureau_breakdown"
    commune: str
    election_id: str
    nuances: list[str]
    n_bureaux: int
    bureaux: list[Ligne]
    data_file: str | None = None
    note: str


ResultatPanel = (
    ComparaisonElections | VainqueursCirconscriptions | ReserveVoix | SelectionCommunes
    | EvolutionSujet | PivotBureaux
)


class _Resultats(_Schema):
    results: list[Ligne]
    avis: str | None = None  # codage FERD activé d'office ou indisponible, jointure impossible
    note: str | None = None  # pourquoi `results` est vide


class ListeScrutins(_Resultats):
    action: Literal["list_elections", "list_ferd_elections", "list_candidature_elections"]


class ListeTerritoires(_Resultats):
    action: Literal["list_bureaux", "list_circonscriptions", "list_cantons"]
    election_id: str
    commune_code: str | None = None
    departement_code: str | None = None
    departement: str | None = None


class ResultatsScrutin(_Resultats):
    """Voix par candidat, ou par famille avec `by_family`, sur un territoire."""
    action: Literal["query_results", "query_bureau", "query_circonscription", "query_canton"]
    niveau: Literal["national", "region", "departement", "circonscription", "canton", "commune", "bureau"]
    election_id: str
    region_code: str | None = None
    region: str | None = None
    departement_code: str | None = None
    departement: str | None = None
    circonscription_code: str | None = None
    composition: str | None = None
    canton_code: str | None = None
    canton: str | None = None
    commune_code: str | None = None
    bureau_id: str | None = None
    by_family: bool
    ferd: bool
    nuance_level: int | None
    pct_note: str | None = None  # pourcentages absents ou partiels, données manquantes


class CodageFerd(_Schema):
    enabled: bool
    level: int


class ResultatsParBureau(_Resultats):
    action: Literal["query_by_bureau"] = "query_by_bureau"
    election_id: str
    territory: str
    by_family: bool
    candidate: str | None = None
    ferd: CodageFerd | None = None
    limit: int | None
    result_count: int


class ClassementBureaux(_Resultats):
    action: Literal["rank_bureaux"] = "rank_bureaux"
    election_id: str
    territory: str
    metric: Literal["participation", "abstention", "candidate", "family"]
    ordered_by: str
    candidate: str | None = None
    family: str | None = None
    limit: int | None
    result_count: int


class CandidatTrouve(_Schema):
    election_id: str
    nom: Texte
    prenom: Texte
    nuance: Texte
    liste: Texte
    binome: Texte
    total_voix: int
    nb_bureaux: int
    territoire: dict[str, str]


class RechercheCandidat(_Schema):
    action: Literal["search_candidate"] = "search_candidate"
    query: str
    fuzzy: bool
    matches: list[CandidatTrouve]
    note: str | None = None


class Candidatures(_Resultats):
    action: Literal["query_candidatures"] = "query_candidatures"
    election_id: str
    commune_code: str | None
    departement_code: str | None
    total: int  # candidats correspondants ; `results` en montre `limit` à partir de `offset`
    offset: int
    limit: int


ResultatElections = (
    ResultatPanel | ListeScrutins | ListeTerritoires | ResultatsScrutin | ResultatsParBureau
    | ClassementBureaux | RechercheCandidat | Candidatures
)
