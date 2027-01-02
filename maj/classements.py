#!/usr/bin/env python3
"""Écrit classements.json à partir des mêmes API gratuites que maj.py, sans IA.

- Top 14 : calculé à partir des matchs d'ESPN (scores et essais, pour les bonus), car ESPN ne
  tient plus son classement à jour. Un calendrier incomplet n'est jamais publié.
- Coupes d'Europe, 6 Nations, Coupe du monde, Ligue des Champions... : classements d'ESPN.
- MotoGP, Moto2, Moto3 : classement officiel du site MotoGP.
- Formule 1 : pilotes et constructeurs, chez ESPN.
- Tennis : classements ATP et WTA d'ESPN ; leurs 150 joueurs sont aussi ceux qu'on peut suivre.
- LoL : PandaScore (variable PANDASCORE_TOKEN), phases de championnat seulement.
- Handball et volley : calculé à partir des résultats d'events.json ; avant le premier match, la liste des groupes.
- UFC, PFL, ONE et boxe : voir combat.py.

Un classement vide (saison pas commencée) ou en panne laisse le précédent en place.
Usage : python3 maj/classements.py [--essai]   (--essai : affiche sans rien écrire)
"""
import json
import os
import re
import unicodedata
import sys
import urllib.error
import urllib.parse
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta

import combat
import maj

FICHIER = maj.RACINE / "classements.json"
ESPN = "https://site.api.espn.com/apis/"

# saison : la plus ancienne acceptée (ESPN ressert parfois celle d'avant), les suivantes passent seules.
# paliers : {dernier rang concerné: ce qu'il donne}. garde : début du nom des groupes à garder.
TABLES_ESPN = {
    "six-nations": {"espn": "rugby/180659", "saison": 2027},
    "rugby-championship": {"espn": "rugby/244293", "saison": 2027},
    "champcup": {"espn": "rugby/271937", "saison": 2027, "paliers": {4: "Qualifiés pour les 8es"}},
    "challengecup": {"espn": "rugby/272073", "saison": 2027},
    "cdm-rugby": {"espn": "rugby/164205", "saison": 2027},
    "ldc": {"espn": "soccer/uefa.champions", "saison": 2026,
            "paliers": {8: "Qualifiés pour les 8es", 24: "Barrages"}},
    "ligue-nations": {"espn": "soccer/uefa.nations", "saison": 2026, "garde": "Group A",
                      "paliers": {2: "Quarts de finale"}},
    "euro": {"espn": "soccer/uefa.euroq", "saison": 2027},
    # Les places européennes dépendent aussi des coupes : ESPN les tient à jour (notes).
    "ligue1": {"espn": "soccer/fra.1", "saison": 2026, "notes": True},
}
NOTES_FOOT = {"Champions League": "Ligue des Champions", "Champions League qualifying": "Qualifications de la Ligue des Champions",
              "Europa League": "Ligue Europa", "Europa League qualifying": "Qualifications de la Ligue Europa",
              "Conference League": "Ligue Conférence", "Conference League qualifying": "Qualifications de la Ligue Conférence",
              "": "Maintien", "Relegation playoff": "Barrage de relégation", "Relegation": "Relégation"}
PALIERS_TOP14 = {2: "Demi-finales", 6: "Barrages"}
URL_F1 = f"{ESPN}v2/sports/racing/f1/standings"
MOTO = {"motogp": "MotoGP", "moto2": "Moto2", "moto3": "Moto3"}

NATIONS = {
    "Albania": "Albanie", "Algeria": "Algérie", "Andorra": "Andorre", "Armenia": "Arménie", "Austria": "Autriche",
    "Azerbaijan": "Azerbaïdjan", "Belarus": "Biélorussie", "Belgium": "Belgique", "Benin": "Bénin",
    "Bosnia-Herzegovina": "Bosnie-Herzégovine", "Bulgaria": "Bulgarie", "Cameroon": "Cameroun",
    "Cape Verde": "Cap-Vert", "Central African Republic": "Centrafrique", "Chad": "Tchad", "Comoros": "Comores",
    "Congo DR": "RD Congo", "Croatia": "Croatie", "Cyprus": "Chypre", "Czechia": "Tchéquie", "Denmark": "Danemark",
    "Egypt": "Égypte", "England": "Angleterre", "Equatorial Guinea": "Guinée équatoriale", "Estonia": "Estonie",
    "Ethiopia": "Éthiopie", "Faroe Islands": "Îles Féroé", "Finland": "Finlande", "Gambia": "Gambie",
    "Georgia": "Géorgie", "Germany": "Allemagne", "Greece": "Grèce", "Guinea": "Guinée",
    "Guinea-Bissau": "Guinée-Bissau", "Hungary": "Hongrie", "Iceland": "Islande", "Israel": "Israël",
    "Italy": "Italie", "Ivory Coast": "Côte d'Ivoire", "Latvia": "Lettonie", "Libya": "Libye",
    "Lithuania": "Lituanie", "Malta": "Malte", "Mauritania": "Mauritanie", "Moldova": "Moldavie",
    "Montenegro": "Monténégro", "Morocco": "Maroc", "Namibia": "Namibie", "Netherlands": "Pays-Bas",
    "North Macedonia": "Macédoine du Nord", "Northern Ireland": "Irlande du Nord", "Norway": "Norvège",
    "Poland": "Pologne", "Republic of Ireland": "Irlande", "Romania": "Roumanie", "San Marino": "Saint-Marin",
    "Scotland": "Écosse", "Senegal": "Sénégal", "Serbia": "Serbie", "Slovakia": "Slovaquie",
    "Slovenia": "Slovénie", "South Africa": "Afrique du Sud", "South Sudan": "Soudan du Sud", "Spain": "Espagne",
    "Sudan": "Soudan", "Sweden": "Suède", "Switzerland": "Suisse", "Tanzania": "Tanzanie", "Tunisia": "Tunisie",
    "Türkiye": "Turquie", "Turkey": "Turquie", "Uganda": "Ouganda", "Wales": "Pays de Galles", "Zambia": "Zambie",
}


def lignes_paliers(paliers):
    return [{"rang": rang, "texte": texte} for rang, texte in sorted(paliers.items())]


def signe(n):
    return f"+{n}" if n > 0 else str(n)


# ---------- Classements d'ESPN ----------

def table_espn(donnees, config, sport):
    """Convertit une réponse d'ESPN ; None si la saison est ancienne ou pas commencée."""
    groupes, joues, saison, notes = [], 0, "", {}
    for enfant in donnees.get("children", []):
        table = enfant.get("standings") or {}
        if table.get("season", 0) < config["saison"] or not table.get("entries"):
            continue
        if not enfant["name"].startswith(config.get("garde", "")):
            continue
        lignes = []
        for entree in table["entries"]:
            stats = {s["name"]: s.get("displayValue", "") for s in entree["stats"]}
            nom = entree["team"]["displayName"]
            nom = maj.equipe(sport, nom) or (NATIONS.get(nom) if sport == "football" else None) or nom
            diff = stats.get("pointsDifference") or stats.get("pointDifferential") or "0"
            lignes.append({"rang": int(stats["rank"]), "nom": nom,
                           "valeurs": [int(stats["gamesPlayed"]), diff, int(stats["points"])]})
            joues += int(stats["gamesPlayed"])
            note = (entree.get("note") or {}).get("description") or ""
            notes[int(stats["rank"])] = NOTES_FOOT.get(note, note)
        lettre = re.fullmatch(r"(?:Group|Pool) (\w+)", enfant["name"])
        groupes.append({"nom": f"{'Poule' if sport == 'rugby' else 'Groupe'} {lettre.group(1)}" if lettre else "",
                        "lignes": sorted(lignes, key=lambda l: l["rang"])})
        annees = re.match(r"\d{4}(?:-\d\d)?", table.get("seasonDisplayName") or "")
        saison = annees.group() if annees else str(table["season"])
    if not joues:
        return None
    paliers = config.get("paliers", {})
    if config.get("notes"):  # le dernier rang de chaque suite de notes identiques
        paliers = {rang: note for rang, note in notes.items() if notes.get(rang + 1) != note}
    return {"saison": saison, "colonnes": ["J", "Diff", "Pts"], "paliers": lignes_paliers(paliers), "groupes": groupes}


# ---------- Top 14 ----------

ACTIONS = {"try": 5, "conversion": 2, "penalty goal": 3, "drop goal": 3}


def essais(rencontre, cote):
    """Essais d'une équipe. ESPN ne détaille pas les essais de pénalité : 7 points manquent alors au compte."""
    actions = Counter(d["type"]["text"] for d in rencontre.get("details") or [] if d["team"]["id"] == cote["team"]["id"])
    manque = int(cote["score"]) - sum(points * actions[a] for a, points in ACTIONS.items())
    if manque < 0 or manque % 7:
        raise ValueError(f"détail du score faux chez ESPN : {cote['team']['displayName']}, {rencontre.get('date')}")
    return actions["try"] + manque // 7


def matchs_top14(evenements):
    """Matchs terminés de la phase régulière : [{date, equipes, points, essais}]."""
    matchs, vus = [], set()
    for e in sorted(evenements, key=lambda e: e["date"]):
        if not e["status"]["type"]["completed"]:
            continue
        rencontre = e["competitions"][0]
        cotes = sorted(rencontre["competitors"], key=lambda c: c["homeAway"] != "home")
        equipes = tuple(maj.equipe("rugby", c["team"]["displayName"]) for c in cotes)
        # Chaque affiche se joue une fois : la revoir, c'est la phase finale.
        if not all(equipes) or equipes in vus:
            continue
        vus.add(equipes)
        matchs.append({"date": e["date"][:10], "equipes": equipes, "points": [int(c["score"]) for c in cotes],
                       "essais": [essais(rencontre, c) for c in cotes]})
    return matchs


def bareme_top14(pour, contre, marques, encaisses):
    """4 points la victoire, 2 le nul ; bonus à trois essais d'écart ou défaite de 5 points au plus."""
    if pour > contre:
        return 4 + (marques - encaisses >= 3)
    return 2 if pour == contre else int(contre - pour <= 5)


def cumul(matchs, bareme):
    """{équipe: [joués, différence, points]}"""
    total = defaultdict(lambda: [0, 0, 0])
    for m in matchs:
        for i, equipe in enumerate(m["equipes"]):
            pour, contre = m["points"][i], m["points"][1 - i]
            t = total[equipe]
            t[0] += 1
            t[1] += pour - contre
            t[2] += bareme(pour, contre, m["essais"][i], m["essais"][1 - i])
    return total


def range_equipes(matchs, bareme):
    """Lignes triées : points, puis (article 2067 de la LNR) points pris entre équipes à égalité,
    différence générale, différence entre elles."""
    total = cumul(matchs, bareme)
    lignes = []
    for points in sorted({t[2] for t in total.values()}, reverse=True):
        egales = {e for e, t in total.items() if t[2] == points}
        entre_elles = cumul([m for m in matchs if set(m["equipes"]) <= egales], bareme)
        lignes += sorted(egales, key=lambda e: (-entre_elles[e][2], -total[e][1], -entre_elles[e][1], e))
    return [{"rang": i, "nom": e, "valeurs": [total[e][0], signe(total[e][1]), total[e][2]]}
            for i, e in enumerate(lignes, 1)]


def dates_top14(aujourdhui):
    """Mois de la saison, plus leur dernier jour, qu'ESPN oublie dans une recherche par mois."""
    annee = aujourdhui.year if aujourdhui.month >= 8 else aujourdhui.year - 1
    dates, mois = [], date(annee, 8, 1)
    while mois <= aujourdhui:
        suivant = (mois + timedelta(days=32)).replace(day=1)
        dates.append(f"{mois:%Y%m}")
        if suivant <= aujourdhui + timedelta(days=1):
            dates.append(f"{suivant - timedelta(days=1):%Y%m%d}")
        mois = suivant
    return annee, dates


def table_top14(matchs, annee):
    if not matchs:
        return None
    lignes = range_equipes(matchs, bareme_top14)
    joues = [l["valeurs"][0] for l in lignes]
    if len(matchs) >= 28 and (len(lignes) != 14 or max(joues) - min(joues) > 2):
        raise ValueError(f"Top 14 incomplet chez ESPN : {len(lignes)} équipes, de {min(joues)} à {max(joues)} matchs")
    if len(lignes) != 14:
        return None  # première journée en cours
    return {"saison": f"{annee}-{(annee + 1) % 100:02d}", "colonnes": ["J", "Diff", "Pts"],
            "paliers": lignes_paliers(PALIERS_TOP14), "groupes": [{"nom": "", "lignes": lignes}]}


def top14(aujourdhui):
    annee, dates = dates_top14(aujourdhui)
    evenements = {e["id"]: e for d in dates for e in
                  maj.lire(f"{ESPN}site/v2/sports/rugby/270559/scoreboard?limit=200&dates={d}").get("events", [])}
    return table_top14(matchs_top14(evenements.values()), annee)


# ---------- MotoGP ----------

def table_moto(classement, annee):
    lignes = [{"rang": l["position"], "nom": l["rider"]["full_name"], "detail": l.get("team_name") or "",
               "pays": l["rider"]["country"]["iso"], "valeurs": [int(l["points"]) if l["points"] == int(l["points"]) else l["points"]]}
              for l in classement if l["points"]]
    if not lignes:
        return None
    return {"saison": str(annee), "colonnes": ["Pts"], "paliers": [], "groupes": [{"nom": "", "lignes": lignes}]}


def classement_moto(url):
    """Pilotes classés. Avant la première course, l'API répond « introuvable » : ce n'est pas une panne."""
    try:
        return (maj.lire(url).get("classification") or {}).get("rider") or []
    except urllib.error.HTTPError as erreur:
        if erreur.code != 404:
            raise
        return []


def moto(aujourdhui):
    base = maj.MOTOGP + "results/"
    saisons = {s["year"]: s["id"] for s in maj.lire(base + "seasons")}
    tables = {}
    # La saison à venir est déjà listée : tant qu'elle est vide, on garde celle d'avant.
    for annee in (aujourdhui.year - 1, aujourdhui.year):
        if annee not in saisons:
            continue
        categories = {c["name"].strip("™"): c["id"] for c in maj.lire(f"{base}categories?seasonUuid={saisons[annee]}")}
        for comp, nom in MOTO.items():
            if nom in categories:
                url = (f"{maj.MOTOGP.replace('/v1/', '/v2/')}results/world-standings?type=rider"
                       f"&season={saisons[annee]}&category={categories[nom]}")
                tables[comp] = table_moto(classement_moto(url), annee) or tables.get(comp)
    return tables


# Plateaux annoncés par les équipes, tant que l'API ne donne pas les titulaires de la saison : {année: {catégorie: {nom: pays}}}.
# Une catégorie n'est plus lue dès que l'API en donne 15. Sources (1er janvier 2027) : ffmoto.org, motogp.com et
# Wikipédia, « 2027 Moto3 World Championship » et « 2027 Moto2 World Championship ». Noms écrits comme dans l'API.
ANNONCES = {2027: {
    "moto2": {
        "Alberto Ferrandez": "ES", "Alvaro Carpe": "ES", "Luca Lunetta": "IT", "Guido Pini": "IT", "Tony Arbolino": "IT", "Adrian Huertas": "ES",
        "Filip Salac": "CZ", "Joe Roberts": "US", "Celestino Vietti": "IT", "Maximo Quiles": "ES", "Alonso Lopez": "ES", "David Muñoz": "ES",
        "Alex Escrig": "ES", "Daniel Muñoz": "ES", "David Almansa": "ES", "Deniz Öncü": "TR", "Milan Pawelec": "PL", "Ivan Ortola": "ES",
        "Angel Piqueras": "ES", "Collin Veijer": "NL", "Jose Antonio Rueda": "ES", "Barry Baltus": "BE", "Aron Canet": "ES"},
    "moto3": {
        "Eddie O'shea": "GB", "Joel Kelso": "AU", "Leonardo Zanni": "IT", "David Gonzalez": "ES", "David Da Costa": "FR", "Guillem Planques": "FR",
        "Ruche Moodley": "ZA", "Casey O'gorman": "IE", "Hakim Danish": "MY", "Valentin Perrone": "AR", "Marco Morelli": "AR", "Carlos Cano": "ES",
        "Enzo Bellon": "FR", "Cormac Buchanan": "NZ", "Giulio Pugliese": "IT", "Leo Rammerstorfer": "AT", "Beñat Fernandez": "ES",
        "Jesus Rios": "ES", "Fernando Bujosa": "ES", "Rico Salmela": "FI", "Brian Uriarte": "ES", "Adrian Fernandez": "ES", "Kristian Daniel Jr.": "US"},
}}


def sans_accent(nom):
    return unicodedata.normalize("NFD", nom).encode("ascii", "ignore").decode().lower()


def pilotes(liste, tables, annonces=None):
    """Pilotes à suivre par catégorie : les titulaires, sinon les annonces des équipes, sinon ceux du dernier classement.

    Donne aussi leur pays, {nom: code à deux lettres}, comme les fichiers de drapeaux/.
    """
    par_nom = {nom: comp for comp, nom in MOTO.items()}
    trouves, pays = {comp: [] for comp in MOTO}, {}
    for p in liste:
        etape = p.get("current_career_step") or {}
        comp = par_nom.get((etape.get("category") or {}).get("name", "").strip("™"))
        if comp and etape.get("type") == "Official":
            nom = " ".join(f"{p['name']} {p['surname']}".split())
            trouves[comp].append(nom)
            pays[nom] = p["country"]["iso"]
    for comp, grille in (annonces or {}).items():
        if len(trouves[comp]) < 15:
            deja = {sans_accent(nom) for noms in trouves.values() for nom in noms}
            # Un pilote déjà classé garde l'écriture du classement : c'est elle que l'appli suit.
            connus = {sans_accent(l["nom"]): l["nom"] for t in tables.values() for g in t["groupes"] for l in g["lignes"]}
            for nom, code in grille.items():
                if sans_accent(nom) not in deja:
                    nom = connus.get(sans_accent(nom), nom)
                    trouves[comp].append(nom)
                    pays[nom] = code
    pris = {nom for noms in trouves.values() for nom in noms}
    for comp, noms in trouves.items():
        if not noms and tables.get(comp):  # grille pas encore publiée
            lignes = [l for g in tables[comp]["groupes"] for l in g["lignes"] if l["nom"] not in pris]
            noms += [l["nom"] for l in lignes]
            pays.update({l["nom"]: l["pays"] for l in lignes if l.get("pays")})
    return {comp: sorted(noms) for comp, noms in trouves.items() if noms}, dict(sorted(pays.items()))


# ---------- Formule 1 ----------

# Code de drapeau d'ESPN : code à deux lettres, comme les fichiers de drapeaux/. Sert aussi au tennis.
PAYS_ESPN = {
    "arg": "AR", "aus": "AU", "aut": "AT", "bel": "BE", "bra": "BR", "can": "CA", "chn": "CN", "col": "CO", "den": "DK",
    "esp": "ES", "est": "EE", "fin": "FI", "fra": "FR", "gbr": "GB", "ger": "DE", "ind": "IN", "irl": "IE", "ita": "IT",
    "jpn": "JP", "mex": "MX", "mon": "MC", "ned": "NL", "nor": "NO", "nzl": "NZ", "par": "PY", "pol": "PL", "por": "PT",
    "rsa": "ZA", "sui": "CH", "swe": "SE", "tha": "TH", "usa": "US",
    "and": "AD", "arm": "AM", "bdi": "BI", "bih": "BA", "blr": "BY", "bol": "BO", "bul": "BG", "chi": "CL", "cro": "HR",
    "cze": "CZ", "ecu": "EC", "egy": "EG", "geo": "GE", "gre": "GR", "hkg": "HK", "hun": "HU", "ina": "ID", "kaz": "KZ",
    "kor": "KR", "lat": "LV", "lib": "LB", "lie": "LI", "ltu": "LT", "lux": "LU", "mkd": "MK", "mne": "ME", "per": "PE",
    "phi": "PH", "rom": "RO", "rus": "RU", "ser": "RS", "slo": "SI", "svk": "SK", "tpo": "TW", "tun": "TN", "tur": "TR",
    "ukr": "UA", "uru": "UY", "uzb": "UZ",
}


def pays_f1(pilote):
    code = re.search(r"/(\w+)\.png", (pilote.get("flag") or {}).get("href", ""))
    return PAYS_ESPN.get(code[1]) if code else None


def table_f1(donnees):
    """Pilotes et constructeurs ; None tant que la saison n'a pas commencé."""
    groupes, saison = [], ""
    for enfant in donnees.get("children", []):
        lignes = []
        for entree in enfant["standings"].get("entries", []):
            stats = {s["name"]: s.get("value") or 0 for s in entree["stats"]}
            points = stats["championshipPts"] if "championshipPts" in stats else stats["points"]
            if not points:
                continue
            pilote = entree.get("athlete")
            ligne = {"rang": int(stats["rank"]), "nom": (pilote or entree["team"])["displayName"],
                     "valeurs": [int(points) if points == int(points) else points]}
            if pilote and pays_f1(pilote):
                ligne["pays"] = pays_f1(pilote)
            lignes.append(ligne)
        if lignes:
            saison = str(enfant["standings"]["season"])
            groupes.append({"nom": "Pilotes" if enfant["name"].startswith("Driver") else "Constructeurs",
                            "lignes": sorted(lignes, key=lambda l: l["rang"])})
    return {"saison": saison, "colonnes": ["Pts"], "paliers": [], "groupes": groupes} if groupes else None


def pilotes_f1(donnees):
    """({"f1": noms}, {nom: pays}) : tous ceux du classement, même sans point."""
    liste = [e["athlete"] for enfant in donnees.get("children", []) for e in enfant["standings"].get("entries", []) if e.get("athlete")]
    return ({"f1": sorted(p["displayName"] for p in liste)} if liste else {},
            {p["displayName"]: pays_f1(p) for p in liste if pays_f1(p)})


# ---------- Tennis ----------

TENNIS = ("atp", "wta")
RANG_TENNIS = 50  # lignes affichées ; on peut suivre tous les joueurs reçus


def lire_tennis(circuit):
    """Le classement d'ESPN, ou None entre deux saisons : la liste est alors vide, on garde le précédent."""
    classements = maj.lire(f"{ESPN}site/v2/sports/tennis/{circuit}/rankings")["rankings"]
    return classements[0] if classements else None


def pays_tennis(joueur):
    code = re.search(r"/(\w+)\.png", joueur.get("flag") or "")
    return PAYS_ESPN.get(code[1]) if code else None


def table_tennis(classement):
    if not classement:
        return None
    lignes = []
    for rang in classement["ranks"][:RANG_TENNIS]:
        ligne = {"rang": rang["current"], "nom": rang["athlete"]["displayName"], "valeurs": [int(rang["points"])]}
        if pays_tennis(rang["athlete"]):
            ligne["pays"] = pays_tennis(rang["athlete"])
        lignes.append(ligne)
    return {"saison": combat.jour(classement["update"][:10]), "colonnes": ["Pts"], "paliers": [],
            "groupes": [{"nom": "", "lignes": lignes}]} if lignes else None


def joueurs_tennis():
    """({"atp": noms, "wta": noms}, {nom: pays}) : les 150 premiers de chaque classement."""
    listes = {circuit: [r["athlete"] for r in (lire_tennis(circuit) or {"ranks": []})["ranks"]] for circuit in TENNIS}
    return ({circuit: sorted(j["displayName"] for j in liste) for circuit, liste in listes.items() if liste},
            {j["displayName"]: pays_tennis(j) for liste in listes.values() for j in liste if pays_tennis(j)})


# ---------- LoL (PandaScore) ----------

PHASES = {"Regular Season": "", "Swiss Stage": "Phase suisse", "Group Stage": "Phase de groupes"}


def nom_phase(nom):
    """Nom français d'une phase PandaScore ; les noms propres (Rise, Ascend...) restent."""
    if nom in PHASES:
        return PHASES[nom]
    m = re.fullmatch(r"(?:Rounds? (\d)(?:-(\d))?)?\s*(?:Group (.+)|(.+) Group)?", nom)
    if not m:
        return nom
    tours = m[1] and (f"Tours {m[1]} et {m[2]}" if m[2] else f"Tour {m[1]}")
    groupe = m[3] or m[4]
    return ", ".join(p for p in (tours, groupe and f"{'groupe' if tours else 'Groupe'} {groupe}") if p) or nom


def choix_lol(tournois):
    """Phases de championnat (sans arbre) de la dernière saison commencée d'une ligue."""
    utiles = [t for t in tournois if not t.get("has_bracket") and t.get("begin_at")
              and "Promotion" not in t["serie"]["full_name"]]
    if not utiles:
        return []
    derniere = max(utiles, key=lambda t: t["begin_at"])["serie"]["id"]
    return sorted((t for t in utiles if t["serie"]["id"] == derniere), key=lambda t: (t["begin_at"], t["name"]))


def table_lol(phases):
    """phases : [(tournoi, classement PandaScore)]"""
    groupes = []
    for tournoi, classement in phases:
        lignes = [{"rang": l["rank"], "nom": l["team"]["name"], "valeurs": [l["wins"], l["losses"]]}
                  for l in classement if l.get("rank") and l.get("wins") is not None and l.get("losses") is not None]
        if any(sum(l["valeurs"]) for l in lignes):
            groupes.append({"nom": nom_phase(tournoi["name"]),
                            "lignes": sorted(lignes, key=lambda l: l["rang"])})
    if not groupes:
        return None
    saison = " ".join(maj.SAISONS.get(mot, mot) for mot in phases[0][0]["serie"]["full_name"].split())
    return {"saison": saison, "colonnes": ["V", "D"], "paliers": [], "groupes": groupes}


def lol(aujourdhui):
    cle = os.environ.get("PANDASCORE_TOKEN", "").strip()
    if not cle:
        print("PANDASCORE_TOKEN absent : LoL ignoré")
        return {}
    tables = {}
    for ligue, config in maj.LOL.items():
        # Par ligue : /lol/tournaments refuse filter[league_id] (erreur 400).
        tournois = maj.lire(f"https://api.pandascore.co/leagues/{ligue}/tournaments?" + urllib.parse.urlencode({
            "per_page": 100, "range[begin_at]": f"{aujourdhui - timedelta(days=300)}T00:00:00Z,{aujourdhui + timedelta(days=1)}T00:00:00Z"}),
            Authorization=f"Bearer {cle}")
        phases = [(t, maj.lire(f"https://api.pandascore.co/tournaments/{t['id']}/standings?per_page=100",
                               Authorization=f"Bearer {cle}")) for t in choix_lol(tournois)]
        tables[config["comp"]] = table_lol(phases)
    return tables


# ---------- Handball et volley ----------

def lignes_handball(matchs):
    """2 points la victoire, 1 le nul."""
    return range_equipes(matchs, lambda pour, contre, *_: 2 * (pour > contre) + (pour == contre))


def lignes_volley(matchs):
    """Règle de la FIVB : victoires, points (3 la victoire, 2 en cinq sets, 1 la défaite en cinq sets), sets."""
    total = defaultdict(lambda: [0, 0, 0, 0, 0])  # joués, victoires, sets gagnés, sets perdus, points
    for m in matchs:
        for i, nom in enumerate(m["equipes"]):
            pour, contre = m["points"][i], m["points"][1 - i]
            points = (3 if contre < 2 else 2) if pour > contre else int(pour == 2)
            total[nom] = [a + b for a, b in zip(total[nom], (1, pour > contre, pour, contre, points))]

    def rang(nom):
        _, victoires, gagnes, perdus, points = total[nom]
        return -victoires, -points, -(gagnes / perdus if perdus else float("inf")), nom
    return [{"rang": i, "nom": nom, "valeurs": [total[nom][0], total[nom][1], signe(total[nom][2] - total[nom][3]), total[nom][4]]}
            for i, nom in enumerate(sorted(total, key=rang), 1)]


def table_poules(evenements, aujourdhui, comp, tournoi, colonnes, classe):
    """Poules du dernier tournoi commencé, classées par classe(matchs joués).

    Tant qu'aucun n'a de résultat : les groupes du prochain, sans rang ni points.
    Une poule sans matchs publiés tient en un évènement, ses équipes dans le champ athletes.
    """
    tournois = defaultdict(lambda: defaultdict(list))
    for e in evenements:
        poule = re.search(rf"\({tournoi} (hommes|femmes), groupe ([A-Z])\b", e["title"])
        if e["competition"] != comp or not poule:
            continue
        score = re.match(r"(\d+) – (\d+)", e.get("result") or "")
        tournois[(e["date"][:4], poule.group(1))][poule.group(2)].append(
            {"date": e["date"], "equipes": e.get("athletes") or e["title"].split(" (")[0].split(" – "), "essais": [0, 0],
             "points": [int(p) for p in score.groups()] if score else None})
    debuts = {t: min(m["date"] for p in poules.values() for m in p) for t, poules in tournois.items()}
    commences = [t for t, poules in tournois.items() if any(m["points"] for p in poules.values() for m in p)]
    a_venir = [t for t in tournois if debuts[t] >= aujourdhui.isoformat()]
    if not commences and not a_venir:
        return None
    annee, genre = max(commences) if commences else min(a_venir, key=debuts.get)
    groupes = []
    for lettre, matchs in sorted(tournois[(annee, genre)].items()):
        joues = [m for m in matchs if m["points"]]
        lignes = classe(joues)
        presentes = {l["nom"] for l in lignes}
        for nom in sorted({n for m in matchs for n in m["equipes"]} - presentes, key=maj.simplifie):
            lignes.append({"rang": len(lignes) + 1, "nom": nom, "valeurs": [0] * (len(colonnes) - 2) + ["0", 0]} if commences
                          else combat.ligne(nom))
        groupes.append({"nom": f"Groupe {lettre}", "lignes": lignes})
    saison = f"{genre} {annee}"
    if not commences:
        saison += f" · début le {combat.jour(debuts[(annee, genre)]).rsplit(' ', 1)[0]}"
    return {"saison": saison[0].upper() + saison[1:], "colonnes": colonnes if commences else [],
            "paliers": [], "groupes": groupes}


def table_handball(evenements, aujourdhui):
    return table_poules(evenements, aujourdhui, "mondial-hand", "Mondial", ["J", "Diff", "Pts"], lignes_handball)


def table_volley(evenements, aujourdhui):
    return table_poules(evenements, aujourdhui, "mondial-volley", "Coupe du monde", ["J", "V", "Sets", "Pts"], lignes_volley)


# ---------- Écriture ----------

def sources(aujourdhui, evenements):
    """{nom de la source: fonction qui donne {compétition: classement ou None}}"""
    def espn(comp, config):
        sport = "rugby" if config["espn"].startswith("rugby") else "football"
        return lambda: {comp: table_espn(maj.lire(f"{ESPN}v2/sports/{config['espn']}/standings"), config, sport)}
    return {"Top 14": lambda: {"top14": top14(aujourdhui)},
            **{comp: espn(comp, config) for comp, config in TABLES_ESPN.items()},
            "MotoGP": lambda: moto(aujourdhui), "PandaScore": lambda: lol(aujourdhui),
            "Formule 1": lambda: {"f1": table_f1(maj.lire(URL_F1))},
            "Tennis": lambda: {circuit: table_tennis(lire_tennis(circuit)) for circuit in TENNIS},
            "Handball": lambda: {"mondial-hand": table_handball(evenements, aujourdhui)},
            "Volley": lambda: {"mondial-volley": table_volley(evenements, aujourdhui)},
            "UFC": combat.ufc, "PFL": combat.pfl, "ONE": combat.one, "Boxe": combat.boxe}


def enregistre(donnees, essai):
    """Écrit classements.json : une ligne par classement, pour des changements lisibles."""
    corps = ",\n".join(f"{json.dumps(c)}:{json.dumps(t, ensure_ascii=False)}" for c, t in sorted(donnees["classements"].items()))
    tete = ",\n".join(f"{json.dumps(c)}:{json.dumps(v, ensure_ascii=False)}" for c, v in donnees.items() if c != "classements")
    maj.ecrit(FICHIER, f'{{{tete},\n"classements":{{\n{corps}\n}}}}\n', essai)


def main():
    aujourdhui = datetime.now(maj.PARIS).date()
    ancien = json.loads(FICHIER.read_text(encoding="utf-8")) if FICHIER.exists() else {}
    tables, pannes = dict(ancien.get("classements", {})), {}
    evenements = json.loads(maj.EVENTS.read_text(encoding="utf-8"))["events"]
    for nom, source in sources(aujourdhui, evenements).items():
        try:
            nouvelles = {comp: t for comp, t in source().items() if t}
        except Exception as erreur:  # une source en panne ne doit pas bloquer les autres
            pannes[nom] = f"{type(erreur).__name__} {erreur}"
            continue
        for comp, table in nouvelles.items():
            if table != tables.get(comp):
                print("modifié :", comp, table["saison"], "| premier :", table["groupes"][0]["lignes"][0]["nom"])
            tables[comp] = table
    grille, pays = ancien.get("pilotes", {}), ancien.get("pays", {})
    for nom, source in (("Pilotes", lambda: pilotes(maj.lire(f"{maj.MOTOGP}riders?seasonYear={aujourdhui.year}"), tables, ANNONCES.get(aujourdhui.year))),
                        ("Pilotes de F1", lambda: pilotes_f1(maj.lire(URL_F1))),
                        ("Joueurs de tennis", joueurs_tennis)):
        try:
            nouvelle, drapeaux = source()
            grille, pays = {**grille, **nouvelle}, dict(sorted({**pays, **drapeaux}.items()))
        except Exception as erreur:
            pannes[nom] = f"{type(erreur).__name__} {erreur}"
    depuis, alerte = maj.suivi_pannes(ancien.get("pannes", {}), pannes, aujourdhui)
    enregistre({**ancien, "pannes": depuis, "pilotes": grille, "pays": pays, "classements": tables}, "--essai" in sys.argv)
    for nom, erreur in pannes.items():
        print(f"::warning::classement {nom} en panne depuis le {depuis[nom]} : {erreur}")
    return 1 if alerte else 0


if __name__ == "__main__":
    sys.exit(main())
