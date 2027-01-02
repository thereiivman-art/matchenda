#!/usr/bin/env python3
"""Met à jour events.json à partir d'API gratuites, sans IA.

Sources : TheSportsDB (rugby, Ligue des Champions) et l'API du site MotoGP.
ESPN (API non officielle) vérifie les scores et fournit toute la Formule 1, le tennis, la Ligue 1 et l'UFC.
Wikipédia donne les affiches et les scores du Mondial de handball.
PandaScore (LoL) demande une clé gratuite, lue dans la variable PANDASCORE_TOKEN ;
sans elle, le LoL est ignoré. Ne jamais écrire la clé ici : le dépôt est public.

Règles de prudence, parce que TheSportsDB se trompe parfois :
- un horaire de TheSportsDB ne remplace jamais un horaire déjà connu : l'écart est noté dans
  maj/rapport.json, relu chaque semaine par Claude ;
- un score contredit par ESPN n'est pas publié, l'écart est noté aussi ;
- un horaire manquant ("--:--") est complété, sauf s'il ressemble à un horaire
  provisoire (toute une journée de championnat à la même heure) ;
- les affiches des phases finales remplacent les évènements « à confirmer »
  seulement quand le tour est complet et que toutes les équipes sont connues.

Usage : python3 maj/maj.py [--essai] [--tennis]
  --essai : affiche sans rien écrire ; --tennis : seulement le Grand Chelem en cours, s'il y en a un.
"""
import json
import os
import re
import sys
import time
import unicodedata
import urllib.parse
import urllib.request
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

RACINE = Path(__file__).resolve().parent.parent
EVENTS = RACINE / "events.json"
RAPPORT = RACINE / "maj" / "rapport.json"
PARIS = ZoneInfo("Europe/Paris")
INCONNU = "--:--"

TSDB = "https://www.thesportsdb.com/api/v1/json/123/eventsround.php"
ESPN = "https://site.api.espn.com/apis/site/v2/sports/"
MOTOGP = "https://api.motogp.pulselive.com/motogp/v1/"
PAUSE_TSDB = 2.1  # clé gratuite : 30 requêtes par minute

# À revoir à chaque nouvelle saison (fait par la revue hebdomadaire).
# ajoute : toutes les affiches sont voulues, celles qui manquent sont ajoutées (sinon, seulement signalées).
# tours : phases finales, {numéro du tour chez TheSportsDB: (nom, nombre de matchs)}.
COMPETITIONS = {
    "six-nations": {"ligue": 4714, "espn": "rugby/180659", "saison": "2027", "journees": range(1, 6),
        "tours": {}},
    "top14": {"ligue": 4430, "espn": "rugby/270559", "saison": "2026-2027", "journees": range(13, 27),
        "nom": "Top 14", "ajoute": True, "tours": {125: ("barrage", 2), 150: ("demi-finale", 2), 200: ("finale", 1)}},
    "champcup": {"ligue": 4550, "espn": "rugby/271937", "saison": "2026-2027", "journees": range(3, 5),
        "nom": "Champions Cup", "ajoute": True, "tours": {16: ("8e de finale", 8), 125: ("quart de finale", 4),
                  150: ("demi-finale", 2), 200: ("finale", 1)}},
    "challengecup": {"ligue": 5418, "espn": "rugby/272073", "saison": "2026-2027", "journees": range(3, 5),
        "nom": "Challenge Cup", "ajoute": True, "tours": {200: ("finale", 1)}},
    "cdm-rugby": {"ligue": 4574, "espn": "rugby/164205", "saison": "2027", "journees": range(1, 4),
        "nom": "Coupe du monde 2027", "tours": {16: ("8e de finale", 8), 125: ("quart de finale", 4),
                  150: ("demi-finale", 2), 200: ("finale", 1)}},
    "ldc": {"ligue": 4480, "espn": "soccer/uefa.champions", "saison": "2026-2027", "journees": range(7, 9),
        "nom": "Ligue des Champions", "tours": {32: ("barrage", 16), 16: ("8e de finale", 16), 125: ("quart de finale", 8),
                  150: ("demi-finale", 4), 200: ("finale", 1)}},
}

# Nom affiché dans l'appli : autres écritures (TheSportsDB ou anciens évènements).
EQUIPES = {
    "rugby": {
        "Angleterre": ["England"], "France": [], "Irlande": ["Ireland"], "Italie": ["Italy"],
        "Pays de Galles": ["Wales"], "Écosse": ["Scotland"], "Afrique du Sud": ["South Africa"],
        "Argentine": ["Argentina"], "Australie": ["Australia"], "Canada": [], "Chili": ["Chile"],
        "Espagne": ["Spain"], "Fidji": ["Fiji"], "Géorgie": ["Georgia"], "Hong Kong": [],
        "Japon": ["Japan"], "Nouvelle-Zélande": ["New Zealand"], "Portugal": [],
        "Roumanie": ["Romania"], "Samoa": [], "Tonga": [], "Uruguay": [], "Zimbabwe": [],
        "États-Unis": ["USA", "United States of America"],
        "ASM Clermont": ["ASM Clermont Auvergne", "Clermont Auvergne"], "Aviron Bayonnais": ["Bayonne"],
        "Castres Olympique": [], "LOU Rugby": ["Lyon OU", "Lyon"],
        "Montpellier HR": ["Montpellier Hérault Rugby"], "RC Toulon": ["RC Toulonnais", "Toulon"],
        "RC Vannes": ["Vannes"], "Racing 92": ["Racing Métro 92"], "Section Paloise": ["Pau"],
        "Stade Français Paris": [], "Stade Rochelais": ["La Rochelle"], "Stade Toulousain": [],
        "USA Perpignan": ["Perpignan"], "Union Bordeaux-Bègles": ["Bordeaux Bègles", "Bordeaux"],
        "Bath Rugby": [], "Benetton Rugby": ["Benetton Treviso"], "Black Lion": [], "Bristol Bears": ["Bristol"], "Bulls": [],
        "Cardiff Rugby": ["Cardiff Blues"], "Cheetahs": [], "Connacht": [], "Dragons": [], "Edinburgh Rugby": [],
        "Exeter Chiefs": [], "Glasgow Warriors": ["Glasgow"], "Gloucester Rugby": [],
        "Harlequins": [], "Leicester Tigers": [], "Leinster": [], "Lions": ["Emirates Lions"],
        "Munster": [], "Newcastle Red Bulls": ["Newcastle Falcons"], "Northampton Saints": [], "Ospreys": [],
        "Sale Sharks": [], "Saracens": [], "Scarlets": [], "Sharks": ["The Sharks"],
        "Stormers": [], "Ulster": [], "Zebre": [],
    },
    "football": {
        "AEK Athènes": ["AEK Athens"], "AS Roma": ["Roma"], "Arsenal": [], "Aston Villa": [],
        "Atlético Madrid": [], "Bayern Munich": [], "Bodø/Glimt": ["Bodo/Glimt"], "Borussia Dortmund": [],
        "Club Bruges": ["Club Brugge"], "Como 1907": ["Como"], "FC Barcelone": ["Barcelona"],
        "FC Porto": ["Porto"], "Fenerbahçe": [], "Feyenoord": ["Feyenoord Rotterdam"], "Galatasaray": [],
        "Inter Milan": ["Internazionale"], "LASK Linz": ["LASK"], "Lille OSC": ["Lille"], "Liverpool": [],
        "Manchester City": [], "Manchester United": [], "Napoli": [], "PSV Eindhoven": [],
        "Paris Saint-Germain": [], "RB Leipzig": [], "RC Lens": ["Lens"], "Real Betis": [],
        "Real Madrid": [], "Sabah FK": ["Sabah Baku"], "Shakhtar Donetsk": [],
        "Slavia Prague": [], "Slovan Bratislava": [], "Sporting CP": [],
        "VfB Stuttgart": ["Stuttgart"], "Viking FK": ["Viking"], "Villarreal": [],
        "AJ Auxerre": ["Auxerre"], "AS Monaco": ["Monaco"], "Angers SCO": ["Angers"], "ESTAC Troyes": ["Troyes"],
        "FC Lorient": ["Lorient"], "Le Havre AC": ["Le Havre"], "Le Mans FC": ["Le Mans"], "OGC Nice": ["Nice"],
        "Olympique de Marseille": ["Marseille"], "Olympique Lyonnais": ["Lyon"], "Paris FC": [],
        "RC Strasbourg": ["Strasbourg"], "Stade Brestois": ["Brest"], "Stade Rennais": ["Rennes"],
        "Toulouse FC": ["Toulouse"],
    },
}
FRANCAIS = {"France", "ASM Clermont", "Aviron Bayonnais", "Castres Olympique", "LOU Rugby",
            "Montpellier HR", "RC Toulon", "RC Vannes", "Racing 92", "Section Paloise",
            "Stade Français Paris", "Stade Rochelais", "Stade Toulousain", "USA Perpignan",
            "Union Bordeaux-Bègles", "Lille OSC", "Paris Saint-Germain", "RC Lens",
            "AS Monaco", "Olympique de Marseille", "Olympique Lyonnais", "Paris FC", "Stade Rennais"}

# Statut TheSportsDB d'un match terminé : précision ajoutée au score.
TERMINE = {"FT": "", "AET": " (a.p.)", "AOT": " (a.p.)", "AP": " (t.a.b.)", "PEN": " (t.a.b.)"}

GP = {"Thaïlande": "THAILAND", "Qatar": "QATAR", "Brésil": "BRAZIL", "Argentine": "ARGENTINA",
      "États-Unis": "THE UNITED STATES", "Espagne": "SPAIN", "France": "FRANCE", "Italie": "ITALY",
      "Catalogne": "CATALONIA", "Pays-Bas": "THE NETHERLANDS", "Allemagne": "GERMANY",
      "Tchéquie": "CZECHIA", "Grande-Bretagne": "GREAT BRITAIN", "Autriche": "AUSTRIA",
      "Saint-Marin": "SAN MARINO", "Aragon": "ARAGON", "Portugal": "PORTUGAL", "Japon": "JAPAN",
      "Malaisie": "MALAYSIA", "Indonésie": "INDONESIA", "Australie": "AUSTRALIA",
      "Valence": "VALENCIA"}


def lire(url, **entetes):
    """Télécharge un JSON, avec quatre nouveaux essais (après une minute si le quota est atteint)."""
    requete = urllib.request.Request(url, headers={"User-Agent": "matchenda/1.0", **entetes})
    for essai in range(5):
        try:
            with urllib.request.urlopen(requete, timeout=30) as reponse:
                return json.load(reponse)
        except (OSError, ValueError) as erreur:
            if essai == 4 or getattr(erreur, "code", None) == 404:  # introuvable : insister n'y change rien
                raise
            time.sleep(65 if getattr(erreur, "code", None) == 429 else 10)


# ---------- Noms, titres, dates ----------

def simplifie(nom):
    nom = unicodedata.normalize("NFKD", nom.lower())
    nom = "".join(c if c.isalnum() else " " for c in nom if not unicodedata.combining(c))
    return " ".join(m for m in nom.split() if m != "rugby")


ALIAS = {sport: {simplifie(n): affiche for affiche, autres in noms.items() for n in [affiche, *autres]}
         for sport, noms in EQUIPES.items()}


def equipe(sport, nom):
    return ALIAS[sport].get(simplifie(nom or ""))


def affiche(evenement):
    """(domicile, extérieur) d'après le titre, ou None si ce n'est pas un match connu."""
    noms = evenement["title"].split(" (")[0].split(" – ")
    if len(noms) != 2 or evenement["sport"] not in ALIAS:
        return None
    paire = tuple(equipe(evenement["sport"], n) for n in noms)
    return paire if all(paire) else None


def titre_confirme(titre):
    """Retire des parenthèses les mentions d'horaire ou de date à confirmer."""
    def nettoie(m):
        garde = [p for p in m.group(1).split(" ; ")
                 if not ("confirmer" in p and re.search(r"horaire|jour|date|programme", p))
                 and not p.startswith("week-end d")]
        return " (" + " ; ".join(garde) + ")" if garde else ""
    return re.sub(r" \(([^()]*)\)", nettoie, titre)


def heure_paris(iso):
    moment = datetime.fromisoformat(iso)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    moment = moment.astimezone(PARIS)
    return moment.date().isoformat(), moment.strftime("%H:%M")


def jours(a, b):
    return abs((date.fromisoformat(a) - date.fromisoformat(b)).days)


# ---------- TheSportsDB ----------

def match_tsdb(brut, sport):
    """Convertit un match TheSportsDB. L'heure vaut None si elle n'est pas donnée."""
    if brut.get("strTime") and brut["strTime"] != "00:00:00":
        jour, heure = heure_paris(f"{brut['dateEvent']}T{brut['strTime'][:8]}")
    else:
        jour, heure = brut["dateEvent"], None
    score = None
    if brut.get("strStatus") in TERMINE and None not in (brut.get("intHomeScore"), brut.get("intAwayScore")):
        score = f"{brut['intHomeScore']} – {brut['intAwayScore']}"
        if brut.get("intHomeScoreExtra") and brut["strStatus"] in ("AP", "PEN"):
            score += f" ({brut['intHomeScoreExtra']}-{brut['intAwayScoreExtra']} t.a.b.)"
        else:
            score += TERMINE[brut["strStatus"]]
    return {"id": brut["idEvent"], "lieu": brut.get("strVenue") or "", "date": jour, "heure": heure,
            "score": score, "brut": f"{brut.get('strHomeTeam')} – {brut.get('strAwayTeam')}",
            "paire": (equipe(sport, brut.get("strHomeTeam")), equipe(sport, brut.get("strAwayTeam")))}


def retire_horaires_provisoires(matchs):
    """Cinq matchs ou plus d'une journée au même instant : l'horaire est provisoire."""
    instants = Counter((m["date"], m["heure"]) for m in matchs if not m["score"])
    for m in matchs:
        if instants[(m["date"], m["heure"])] >= 5:
            m["heure"] = None


def compare(evenements, comp, matchs, ecarts):
    """Reporte horaires et scores sur les matchs déjà présents."""
    connus = [(e, affiche(e)) for e in evenements if e["competition"] == comp]
    for m in matchs:
        if not all(m["paire"]):
            continue
        # 20 jours : assez pour un report proche, trop peu pour confondre avec
        # la même affiche rejouée en phase finale.
        proches = [e for e, p in connus if p == m["paire"] and jours(e["date"], m["date"]) <= 20]
        if not proches:
            for e, p in connus:
                if p == m["paire"][::-1] and jours(e["date"], m["date"]) <= 3:
                    ecarts.append(f"{e['id']} : domicile et extérieur inversés chez TheSportsDB")
            continue
        e = min(proches, key=lambda e: jours(e["date"], m["date"]))
        if e["status"] == "finished" and e.get("result"):
            continue
        if m["heure"]:
            if e["time"] == INCONNU:
                e.update(date=m["date"], time=m["heure"], title=titre_confirme(e["title"]))
            elif (e["date"], e["time"]) != (m["date"], m["heure"]):
                ecarts.append(f"{e['id']} : {e['date']} {e['time']} ici, "
                              f"{m['date']} {m['heure']} chez TheSportsDB")
        if m["score"]:
            e.update(status="finished", result=m["score"], title=titre_confirme(e["title"]))
        elif m.get("conteste"):
            e["status"] = "finished"


def ajoute_absents(evenements, comp, config, journee, matchs, ecarts):
    """Ajoute les matchs d'une journée que le calendrier n'a pas, ou les signale.

    Une équipe ne joue pas deux fois en trois jours : ce serait une affiche mal saisie, seulement signalée.
    """
    connus = [(affiche(e), e["date"]) for e in evenements if e["competition"] == comp and affiche(e)]
    for m in matchs:
        if not all(m["paire"]):
            ecarts.append(f"{comp}, J{journee} : équipe inconnue du script ({m['brut']})")
            continue
        if any(set(p) == set(m["paire"]) and jours(j, m["date"]) <= 20 for p, j in connus):
            continue
        nom = f"{m['date']} {' – '.join(m['paire'])}"
        if not config.get("ajoute") or any(set(p) & set(m["paire"]) and jours(j, m["date"]) <= 2 for p, j in connus):
            ecarts.append(f"{comp}, J{journee} : {nom} chez TheSportsDB, absent ici")
            continue
        domicile = [e["venue"] for e in evenements if (affiche(e) or [None])[0] == m["paire"][0]
                    and "finale" not in e["title"].lower() and "confirmer" not in e["venue"]]
        etape = f"J{journee}" if comp == "top14" else f"{config['nom']}, J{journee}"
        evenement = {"id": f"evt-tsdb-{m['id']}", "sport": "rugby", "competition": comp,
                     "title": f"{' – '.join(m['paire'])} ({etape}{'' if m['heure'] else ' ; jour et horaire à confirmer'})",
                     "venue": domicile[-1] if domicile else m["lieu"], "date": m["date"], "time": m["heure"] or INCONNU,
                     "status": "finished" if m["score"] or m.get("conteste") else "upcoming"}
        if m["score"]:
            evenement["result"] = m["score"]
        evenement["important"] = False
        evenements.append(evenement)
        connus.append((m["paire"], m["date"]))


def complete_scores(config, sport, matchs, cache, aujourdhui):
    """Score d'ESPN quand TheSportsDB ne l'a pas encore : il arrive dès la fin du match."""
    for m in matchs:
        if m["score"] or not all(m["paire"]) or not 0 <= jours_depuis(m["date"], aujourdhui) <= 2:
            continue
        m["score"] = next((score for jour, score in scores_espn(config, sport, m["date"][:7].replace("-", ""), cache).get(m["paire"], [])
                           if jours(jour, m["date"]) <= 1), None)


def jours_depuis(jour, aujourdhui):
    return (aujourdhui - date.fromisoformat(jour)).days


def scores_espn(config, sport, mois, cache):
    """{(domicile, extérieur): [(date, score)]} des matchs terminés du mois, vide si ESPN ne répond pas."""
    cle = (config["espn"], mois)
    if cle not in cache:
        cache[cle] = {}
        try:
            bruts = lire(f"{ESPN}{config['espn']}/scoreboard?limit=200&dates={mois}").get("events", [])
            for b in bruts:
                if not b["status"]["type"]["completed"]:
                    continue
                cotes = {c["homeAway"]: c for c in b["competitions"][0]["competitors"]}
                paire = tuple(equipe(sport, cotes[c]["team"]["displayName"]) for c in ("home", "away"))
                score = f"{cotes['home']['score']} – {cotes['away']['score']}"
                cache[cle].setdefault(paire, []).append((b["date"][:10], score))
        except (OSError, ValueError, KeyError) as erreur:
            print("ESPN indisponible, scores non vérifiés :", erreur)
    return cache[cle]


def verifie_scores(evenements, comp, config, sport, matchs, cache, ecarts):
    """Retire un score qu'ESPN contredit, pour les matchs encore sans résultat."""
    deja = [(affiche(e), e["date"]) for e in evenements if e["competition"] == comp and e.get("result")]
    for m in matchs:
        if not m["score"] or any(p == m["paire"] and jours(j, m["date"]) <= 20 for p, j in deja):
            continue
        espn = scores_espn(config, sport, m["date"][:7].replace("-", ""), cache).get(m["paire"], [])
        for jour, score in espn:
            if jours(jour, m["date"]) <= 1 and m["score"].split(" (")[0] != score:
                ecarts.append(f"{comp} {m['date']} {' – '.join(m['paire'])} : score {m['score']} "
                              f"chez TheSportsDB, {score} chez ESPN, non publié")
                m["score"], m["conteste"] = None, True


MOTIFS = {"barrage": r"barrages?\b", "8e de finale": r"8es? de finale", "quart de finale": r"quarts? de finale",
          "demi-finale": r"demi-finales?", "finale": r"(?<!demi-)(?<!de )\bfinale\b"}


def ajoute_tour(evenements, comp, config, tour, matchs, ecarts):
    """Remplace les évènements « à confirmer » d'un tour par les vraies affiches."""
    nom, attendus = config["tours"][tour]
    nouveaux = [m for m in matchs if not any(
        e["competition"] == comp and affiche(e) == m["paire"] and jours(e["date"], m["date"]) <= 3
        for e in evenements)]
    if not nouveaux:
        return
    inconnues = [m["brut"] for m in matchs if not all(m["paire"])]
    if len(matchs) != attendus or inconnues:
        if inconnues and len(matchs) == attendus:
            ecarts.append(f"{comp}, {nom} : équipes inconnues du script ({', '.join(inconnues)})")
        return
    debut, fin = min(m["date"] for m in matchs), max(m["date"] for m in matchs)
    provisoires = [e for e in evenements if e["competition"] == comp and not affiche(e)
                   and e["status"] == "upcoming" and re.search(MOTIFS[nom], e["title"].lower())
                   and (jours(e["date"], debut) <= 3 or jours(e["date"], fin) <= 3
                        or debut <= e["date"] <= fin)]
    if not provisoires:
        ecarts.append(f"{comp}, {nom} : affiches connues mais aucun évènement provisoire à remplacer")
        return
    aller_retour = Counter(frozenset(m["paire"]) for m in matchs)
    vus = set()
    for m in sorted(nouveaux, key=lambda m: (m["date"], m["heure"] or "")):
        cle = frozenset(m["paire"])
        etape = nom
        if aller_retour[cle] == 2:
            etape += " retour" if cle in vus else " aller"
            vus.add(cle)
        domicile = [e for e in evenements if (affiche(e) or [None])[0] == m["paire"][0]
                    and e["competition"] in COMPETITIONS and "finale" not in e["title"].lower() and "confirmer" not in e["venue"]]
        if attendus == 1:
            lieu = provisoires[0]["venue"]
        elif domicile and nom not in ("demi-finale", "finale") and comp != "cdm-rugby":
            lieu = domicile[-1]["venue"]
        else:
            lieu = m["lieu"] or provisoires[0]["venue"]
        evenement = {"id": f"evt-tsdb-{m['id']}", "sport": provisoires[0]["sport"], "competition": comp,
                     "title": f"{m['paire'][0]} – {m['paire'][1]} ({config['nom']}, {etape})",
                     "venue": lieu, "date": m["date"], "time": m["heure"] or INCONNU,
                     "status": "finished" if m["score"] else "upcoming"}
        if m["score"]:
            evenement["result"] = m["score"]
        evenement["important"] = nom in ("demi-finale", "finale") or bool(FRANCAIS & set(m["paire"]))
        for cle_diffuseur in ("watch", "watchUnsure"):
            if attendus == 1 and cle_diffuseur in provisoires[0]:
                evenement[cle_diffuseur] = provisoires[0][cle_diffuseur]
        evenements.append(evenement)
    for e in provisoires:
        evenements.remove(e)


def tours_proches(attente, config, aujourdhui):
    """Tours de phase finale à moins de 60 jours : les autres useraient le quota pour rien."""
    return [tour for tour, (nom, _) in config["tours"].items() if any(
        re.search(MOTIFS[nom], e["title"].lower()) and jours(e["date"], aujourdhui.isoformat()) <= 60
        for e in attente)]


def maj_tsdb(evenements, aujourdhui, ecarts, finis=None):
    """finis : seulement les journées de ces évènements, pour avoir vite leur résultat."""
    cache_espn = {}
    for comp, config in COMPETITIONS.items():
        attente = [e for e in evenements if e["competition"] == comp and not e.get("result")
                   and jours(e["date"], aujourdhui.isoformat()) <= 120]
        if finis is not None:
            attente = [e for e in attente if e in finis]
        if not attente:
            continue
        sport = attente[0]["sport"]
        journees = config["journees"]
        if finis is not None:
            numeros = [re.search(r"\bJ(\d+)\b", e["title"]) for e in attente]
            if all(numeros):
                journees = sorted({int(n.group(1)) for n in numeros})
        for tour in [*journees, *tours_proches(attente, config, aujourdhui)]:
            url = f"{TSDB}?id={config['ligue']}&r={tour}&s={config['saison']}"
            bruts = lire(url).get("events") or []
            time.sleep(PAUSE_TSDB)
            matchs = [match_tsdb(b, sport) for b in bruts]
            if comp == "top14" and tour in config["journees"]:
                retire_horaires_provisoires(matchs)
            if tour in config["journees"]:  # en phase finale, ESPN ne dit pas s'il y a eu prolongation
                complete_scores(config, sport, matchs, cache_espn, aujourdhui)
            verifie_scores(evenements, comp, config, sport, matchs, cache_espn, ecarts)
            if tour in config["tours"]:
                ajoute_tour(evenements, comp, config, tour, matchs, ecarts)
            compare(evenements, comp, matchs, ecarts)
            if tour in config["journees"]:
                ajoute_absents(evenements, comp, config, tour, matchs, ecarts)


# ---------- MotoGP ----------

# Compétition : son sigle au calendrier officiel et son numéro dans les résultats.
CATEGORIES_MOTO = {"motogp": ("MGP", 3), "moto2": ("MT2", 2), "moto3": ("MT3", 1)}


def courses_moto2_moto3(evenements):
    """Ajoute les courses de Moto2 et Moto3 des mêmes week-ends que celles de MotoGP."""
    connus = {e["id"] for e in evenements}
    for e in list(evenements):
        if e["competition"] != "motogp" or e["status"] != "upcoming" or "Course," not in e["title"] or not grand_prix(e):
            continue
        for comp, nom in (("moto2", "Moto2"), ("moto3", "Moto3")):
            identifiant = e["id"].replace("motogp", comp + "-")
            if identifiant not in connus:
                titre = f"{nom} — Course, GP : {re.search(r'GP : ([^(]+)', e['title']).group(1).strip()} (horaire à confirmer)"
                evenements.insert(evenements.index(e), dict(e, id=identifiant, competition=comp, title=titre,
                                                            time=INCONNU, important=False))


def qualifs_sprint(evenements):
    """Ajoute la qualification du sprint, le vendredi, à chaque week-end de MotoGP (nouveauté de 2027)."""
    connus = {e["id"] for e in evenements}
    for e in list(evenements):
        identifiant = e["id"].replace("-course", "-qs")
        if (e["competition"] == "motogp" and e["status"] == "upcoming" and "Course," in e["title"] and grand_prix(e)
                and e["date"] >= "2027" and identifiant not in connus):
            jour = date.fromisoformat(e["date"]) - timedelta(days=2)
            titre = e["title"].replace("Course,", "Qualification du sprint,")
            if "à confirmer" not in titre:
                titre += " (horaire à confirmer)"
            evenements.insert(evenements.index(e), dict(e, id=identifiant, title=titre, date=jour.isoformat(), time=INCONNU, important=False))


def grand_prix(evenement):
    """Nom anglais du Grand Prix d'un évènement « ..., GP : Pays » ou None."""
    m = re.search(r"GP : ([^(]+)", evenement["title"])
    return GP.get(m.group(1).strip()) if m else None


def horaires_motogp(evenements, calendrier):
    """Dates et horaires officiels : ils remplacent toujours les nôtres."""
    par_nom = {}
    for gp in calendrier:
        if gp.get("kind") == "GP":
            par_nom[gp["name"].upper().split(" OF ", 1)[-1].strip()] = gp
    for e in list(evenements):
        nom = grand_prix(e) if e["competition"] in CATEGORIES_MOTO and e["status"] == "upcoming" else None
        gp = next((g for n, g in par_nom.items() if nom and n.startswith(nom)), None)
        if not gp or gp["date_start"][:4] != e["date"][:4]:
            continue
        seances = {b.get("shortname"): b["date_start"] for b in gp.get("broadcasts") or []
                   if (b.get("category") or {}).get("acronym") == CATEGORIES_MOTO[e["competition"]][0]}
        dernier = date.fromisoformat(gp["date_end"][:10])
        if "Course," in e["title"]:
            code, jour = "RAC", dernier
        elif "Qualification du sprint" in e["title"]:
            code, jour = "SPQ", dernier - timedelta(days=2)
        elif "sprint" in e["title"]:
            code, jour = "SPR", dernier - timedelta(days=1)
        else:
            code, jour = "Q2", dernier - timedelta(days=1)
        if code not in seances:
            if e["time"] == INCONNU:
                e["date"] = jour.isoformat()
            continue
        if "Qualifications et sprint" in e["title"]:
            if "Q2" in seances:
                qualif = dict(e, id=e["id"].replace("-sprint", "-q"), important=False,
                              title=titre_confirme(e["title"]).replace("Qualifications et sprint", "Qualifications"))
                qualif["date"], qualif["time"] = heure_paris(seances["Q2"])
                evenements.insert(evenements.index(e), qualif)
                e["title"] = e["title"].replace("Qualifications et sprint", "Course sprint")
            e["title"] = titre_confirme(e["title"])
        e["date"], e["time"] = heure_paris(seances[code])
        e["title"] = titre_confirme(e["title"])


def podium(classement):
    noms = []
    for ligne in classement[:3]:
        prenom, _, nom = ligne["rider"]["full_name"].partition(" ")
        noms.append(f"{ligne['position']}. {prenom[0]}. {nom}")
    return " — ".join(noms)


def resultats_motogp(evenements, aujourdhui):
    attente = [e for e in evenements if e["competition"] in CATEGORIES_MOTO and not e.get("result")
               and grand_prix(e) and e["date"] <= aujourdhui.isoformat()
               and jours(e["date"], aujourdhui.isoformat()) <= 30]
    if not attente:
        return
    base = MOTOGP + "results/"
    saisons = {s["year"]: s["id"] for s in lire(base + "seasons")}
    for e in attente:
        saison = saisons.get(int(e["date"][:4]))
        gp = next((g for g in lire(f"{base}events?seasonUuid={saison}&isFinished=true")
                   if not g["test"] and g["date_start"] <= e["date"] <= g["date_end"]), None) if saison else None
        if not gp:
            continue
        categorie = next(c["id"] for c in lire(f"{base}categories?eventUuid={gp['id']}") if c["legacy_id"] == CATEGORIES_MOTO[e["competition"]][1])
        # "SPQ" : sigle du calendrier ; à vérifier dans les résultats après le premier Grand Prix de 2027.
        voulu = ("RAC", None) if "Course," in e["title"] else ("SPQ", None) if "Qualification du sprint" in e["title"] else ("SPR", None) if "sprint" in e["title"] else ("Q", 2)
        for s in lire(f"{base}sessions?eventUuid={gp['id']}&categoryUuid={categorie}"):
            if (s["type"], s.get("number")) == voulu and s["status"] == "FINISHED":
                lignes = lire(f"{base}session/{s['id']}/classification?test=false").get("classification") or []
                if len(lignes) >= 3:
                    e.update(status="finished", result=podium(lignes))


def maj_motogp(evenements, aujourdhui, ecarts):
    annees = {e["date"][:4] for e in evenements if e["competition"] == "motogp" and e["status"] == "upcoming"}
    courses_moto2_moto3(evenements)
    qualifs_sprint(evenements)
    for annee in sorted(annees):
        horaires_motogp(evenements, lire(f"{MOTOGP}events?seasonYear={annee}"))
    resultats_motogp(evenements, aujourdhui)


# ---------- Formule 1 (ESPN) ----------

# Mot du nom anglais : (nom français, circuit). Les noms portent aussi celui d'un sponsor.
GP_F1 = {
    "Emilia Romagna": ("Émilie-Romagne", "Imola"),
    "Bahrain": ("Bahreïn", "Circuit international de Bahreïn, Sakhir"),
    "Saudi Arabian": ("Arabie saoudite", "Circuit urbain de Djeddah"),
    "Australian": ("Australie", "Albert Park, Melbourne"),
    "Japanese": ("Japon", "Suzuka"),
    "Chinese": ("Chine", "Circuit international de Shanghai"),
    "Miami": ("Miami", "Autodrome international de Miami, États-Unis"),
    "Canadian": ("Canada", "Circuit Gilles-Villeneuve, Montréal"),
    "Monaco": ("Monaco", "Circuit de Monaco"),
    "Portuguese": ("Portugal", "Autódromo Internacional do Algarve, Portimão"),
    "British": ("Grande-Bretagne", "Silverstone"),
    "Austrian": ("Autriche", "Red Bull Ring, Spielberg"),
    "Belgian": ("Belgique", "Spa-Francorchamps"),
    "Hungarian": ("Hongrie", "Hungaroring, Budapest"),
    "Italian": ("Italie", "Monza"),
    "Spanish": ("Espagne", "Madring, Madrid"),
    "Azerbaijan": ("Azerbaïdjan", "Circuit urbain de Bakou"),
    "Turkish": ("Turquie", "Istanbul Park, Istanbul"),
    "Singapore": ("Singapour", "Circuit urbain de Marina Bay"),
    "United States": ("États-Unis", "Circuit des Amériques, Austin"),
    "Mexico City": ("Mexico", "Autodromo Hermanos Rodríguez, Mexico"),
    "São Paulo": ("São Paulo", "Interlagos, Brésil"),
    "Las Vegas": ("Las Vegas", "Circuit urbain de Las Vegas, États-Unis"),
    "Qatar": ("Qatar", "Circuit international de Lusail"),
    "Abu Dhabi": ("Abou Dhabi", "Yas Marina, Émirats arabes unis"),
    "Barcelona-Catalunya": ("Barcelone", "Circuit de Barcelone-Catalogne"),
    "Dutch": ("Pays-Bas", "Zandvoort"),
}
SEANCES_F1 = {"Qual": ("q", "Qualifications"), "SR": ("sprint", "Course sprint"), "Race": ("course", "Course")}


def lieu_f1(gp):
    """(nom français, circuit) d'un Grand Prix ; à défaut, le nom et le circuit donnés par ESPN."""
    # Le sponsor vient avant : « Qatar Airways Australian Grand Prix » est en Australie.
    nom = gp["name"].split(" Grand Prix")[0]
    cle = next((c for c in sorted(GP_F1, key=len, reverse=True) if nom.endswith(c)), None)
    return GP_F1[cle] if cle else (nom, (gp.get("circuit") or {}).get("fullName") or "")


def seances_f1(evenements, calendrier, aujourdhui, ecarts):
    """Qualifications, sprint et course de chaque Grand Prix : dates et horaires d'ESPN remplacent les nôtres."""
    connus = {e["id"]: e for e in evenements}
    for gp in calendrier:
        nom, circuit = lieu_f1(gp)
        for seance in gp["competitions"]:
            if seance["type"]["abbreviation"] not in SEANCES_F1:
                continue
            code, titre = SEANCES_F1[seance["type"]["abbreviation"]]
            identifiant = f"evt-f1-{gp['id']}-{code}"
            e, etat = connus.get(identifiant), seance["status"]["type"]
            if etat["name"] in ("STATUS_CANCELED", "STATUS_POSTPONED"):
                if e and e["status"] != "finished":
                    evenements.remove(e)
                    ecarts.append(f"F1 : {titre.lower()} du GP {nom} annulée ou reportée, retirée du calendrier")
                continue
            jour, heure = heure_paris(seance["date"])
            if e is None:
                if jour < aujourdhui.isoformat():
                    continue
                e = {"id": identifiant, "sport": "f1", "competition": "f1", "title": f"Formule 1 — {titre}, GP : {nom}",
                     "venue": circuit, "date": jour, "time": INCONNU, "status": "upcoming", "important": code == "course"}
                evenements.append(e)
            if e["status"] == "finished":
                continue
            e["date"], e["time"] = jour, heure if seance.get("timeValid", True) else INCONNU
            if etat.get("completed") and len(seance.get("competitors") or []) >= 3:
                premiers = sorted(seance["competitors"], key=lambda c: c["order"])[:3]
                e.update(status="finished", result=" — ".join(
                    f"{i}. {c['athlete']['shortName']}" for i, c in enumerate(premiers, 1)))


def maj_f1(evenements, aujourdhui, ecarts):
    # La saison suivante est vide tant qu'elle n'est pas publiée.
    for annee in (aujourdhui.year, aujourdhui.year + 1):
        calendrier = lire(f"{ESPN}racing/f1/scoreboard?limit=100&dates={annee}").get("events", [])
        seances_f1(evenements, calendrier, aujourdhui, ecarts)


# ---------- Tennis (ESPN) ----------

# Les quatre Grands Chelems, en simple. milieu : mois et jour toujours pendant le tournoi, pour le retrouver chez ESPN.
# debut : jours entre l'ouverture et la finale messieurs (Wimbledon commence un lundi).
TOURNOIS_TENNIS = {
    "open-australie": {"id": "154", "nom": "Open d'Australie", "milieu": "0125", "debut": 14,
                       "lieu": "Melbourne Park, Melbourne", "zone": "Australia/Melbourne"},
    "roland-garros": {"id": "172", "nom": "Roland-Garros", "milieu": "0601", "debut": 14,
                      "lieu": "Stade Roland-Garros, Paris", "zone": "Europe/Paris"},
    "wimbledon": {"id": "188", "nom": "Wimbledon", "milieu": "0705", "debut": 13,
                  "lieu": "All England Club, Londres", "zone": "Europe/London"},
    "us-open": {"id": "189", "nom": "US Open", "milieu": "0907", "debut": 14,
                "lieu": "Flushing Meadows, New York", "zone": "America/New_York"},
}
TOURS_TENNIS = {"Round 1": "1er tour", "Round 2": "2e tour", "Round 3": "3e tour", "Round 4": "8e de finale",
                "Quarterfinal": "quart de finale", "Semifinal": "demi-finale", "Final": "finale"}
GRANDS_TOURS = ("quart de finale", "demi-finale", "finale")
SIMPLES = {"mens-singles": "messieurs", "womens-singles": "dames"}


def finale_tennis(tournoi):
    """Jour de la finale messieurs : la fin du tournoi, qu'ESPN écrit à minuit heure de New York."""
    return (datetime.fromisoformat(tournoi["endDate"]) - timedelta(hours=12)).date()


def provisoires_tennis(comp, tournoi):
    """[(suffixe d'identifiant, titre, jour, tour, tableau)] : les rendez-vous en attendant les affiches."""
    fin = finale_tennis(tournoi)
    return [(suffixe, titre, fin - timedelta(days=avant), tour, tableau) for suffixe, titre, avant, tour, tableau in (
        ("debut", "Début du tournoi", TOURNOIS_TENNIS[comp]["debut"], None, None),
        ("quarts-1", "Quarts de finale", 5, "quart de finale", None),
        ("quarts-2", "Quarts de finale", 4, "quart de finale", None),
        ("demies-dames", "Demi-finales dames", 3, "demi-finale", "dames"),
        ("demies-messieurs", "Demi-finales messieurs", 2, "demi-finale", "messieurs"),
        ("finale-dames", "Finale dames", 1, "finale", "dames"),
        ("finale-messieurs", "Finale messieurs", 0, "finale", "messieurs"))]


def resultat_tennis(rencontre, joueurs):
    """« 3 – 1 (6-4 3-6 7-6 6-2) », ou qui passe en cas d'abandon ou de forfait : les sets ne le disent pas."""
    etat = rencontre["status"]["type"]["name"]
    sets = list(zip(*(j.get("linescores") or [] for j in joueurs)))
    jeux = " ".join(f"{int(a['value'])}-{int(b['value'])}" for a, b in sets)
    if etat == "STATUS_FINAL" and sets:
        gagnes = [sum(bool(manche[i].get("winner")) for manche in sets) for i in (0, 1)]
        return f"{gagnes[0]} – {gagnes[1]} ({jeux})"
    gagnant = next((j["athlete"]["displayName"] for j in joueurs if j.get("winner")), None)
    if not gagnant:
        return None
    raison = {"STATUS_RETIRED": "abandon", "STATUS_WALKOVER": "forfait"}.get(etat)
    return f"{gagnant} vainqueur" + (f" par {raison}" if raison else "") + (f" ({jeux})" if jeux else "")


def match_tennis(comp, tableau, rencontre):
    """L'évènement d'un match, ou None : qualifications, joueurs pas encore connus, match pas encore programmé."""
    tour = TOURS_TENNIS.get(rencontre["round"]["displayName"])
    joueurs = sorted(rencontre["competitors"], key=lambda j: j["order"])
    # ESPN donne un numéro négatif aux places encore libres (« TBD »).
    if not tour or len(joueurs) != 2 or any(str(j["id"]).startswith("-") for j in joueurs):
        return None
    programme = rencontre.get("timeValid", True)
    if not programme and tour not in ("demi-finale", "finale"):
        return None  # ESPN met alors tout le tour au même jour
    tournoi, noms = TOURNOIS_TENNIS[comp], [j["athlete"]["displayName"] for j in joueurs]
    jour, heure = heure_paris(rencontre["date"])
    court = rencontre.get("venue", {}).get("court")
    francais = any((j["athlete"].get("flag") or {}).get("href", "").endswith("/fra.png") for j in joueurs)
    e = {"id": f"evt-tennis-{rencontre['id']}", "sport": "tennis", "competition": comp,
         "title": f"{' – '.join(noms)} ({tournoi['nom']}, {tour} {tableau})",
         "venue": f"{court}, {tournoi['lieu']}" if court else tournoi["lieu"],
         "date": jour, "time": heure if programme else INCONNU, "status": "upcoming",
         "important": tour in ("demi-finale", "finale") or tour == "quart de finale" and francais}
    if tour not in GRANDS_TOURS:
        e["followOnly"] = True  # l'appli ne le montre qu'à ceux qui suivent un des deux joueurs
    if comp == "roland-garros":
        if tour in ("demi-finale", "finale"):
            e["watch"] = ["francetv", "prime"]
        elif programme and heure >= "20:00" and "Chatrier" in (court or ""):
            e["watch"] = ["prime"]  # session de soirée, en exclusivité
    if rencontre["status"]["type"].get("completed"):
        e["status"], resultat = "finished", resultat_tennis(rencontre, joueurs)
        if resultat:
            e["result"] = resultat
    return e


def tournoi_tennis(evenements, comp, tournoi, aujourdhui):
    """Remplace tout ce qu'on sait d'un tournoi par ce qu'en dit ESPN."""
    annee, zone = tournoi["id"].split("-")[1], ZoneInfo(TOURNOIS_TENNIS[comp]["zone"])
    prefixe = f"evt-tennis-{comp}-{annee}-"
    connus = {e["id"]: e for e in evenements}
    affiches = Counter()  # affiches connues, par tour et tableau, et par jour sur place
    for groupe in tournoi.get("groupings", []):
        tableau = SIMPLES.get(groupe["grouping"]["slug"])
        for rencontre in groupe["competitions"] if tableau else []:
            e = match_tennis(comp, tableau, rencontre)
            if not e:
                continue
            tour = TOURS_TENNIS[rencontre["round"]["displayName"]]
            affiches[tour, tableau] += 1
            affiches[tour, datetime.fromisoformat(rencontre["date"]).astimezone(zone).date()] += 1
            ancien = connus.get(e["id"])
            if ancien is None:
                evenements.append(e)
            elif not (ancien["status"] == "finished" and e["status"] != "finished"):
                ancien.clear()  # le diffuseur peut disparaître avec l'horaire
                ancien.update(e)
    for suffixe, titre, jour, tour, tableau in provisoires_tennis(comp, tournoi):
        identifiant = prefixe + suffixe
        if tour == "quart de finale":
            complet = affiches[tour, jour] >= 4
        else:
            complet = tour is not None and affiches[tour, tableau] >= (2 if tour == "demi-finale" else 1)
        ancien = connus.get(identifiant)
        if complet or jour < aujourdhui:
            if ancien:
                evenements.remove(ancien)
            continue
        e = {"id": identifiant, "sport": "tennis", "competition": comp,
             "title": f"{TOURNOIS_TENNIS[comp]['nom']} — {titre}", "venue": TOURNOIS_TENNIS[comp]["lieu"],
             "date": jour.isoformat(), "time": INCONNU, "status": "upcoming", "important": tour in ("demi-finale", "finale")}
        if comp == "roland-garros" and e["important"]:
            e["watch"] = ["francetv", "prime"]
        if ancien:
            ancien.update(e)
        else:
            evenements.append(e)


def allege_tennis(evenements):
    """Ne garde les premiers tours que du dernier tournoi : ils pèsent plus que tout le reste."""
    premiers = [e for e in evenements if e.get("followOnly") and e["sport"] == "tennis"]
    dernier = max((e["date"] for e in premiers), default=None)
    for e in premiers:
        if jours(e["date"], dernier) > 30:
            evenements.remove(e)


def maj_tennis(evenements, aujourdhui, ecarts, en_cours=False):
    """en_cours : seulement les tournois qui se jouent (de l'ouverture moins trois jours au lendemain de la finale)."""
    for annee in (aujourdhui.year, aujourdhui.year + 1):
        for comp, config in TOURNOIS_TENNIS.items():
            milieu = date(annee, int(config["milieu"][:2]), int(config["milieu"][2:]))
            ecart = (milieu - aujourdhui).days
            if ecart < -21 or en_cours and ecart > 21:
                continue
            bruts = lire(f"{ESPN}tennis/atp/scoreboard?dates={annee}{config['milieu']}").get("events", [])
            tournoi = next((t for t in bruts if t["id"] == f"{config['id']}-{annee}"), None)
            if not tournoi:  # pas encore publié
                continue
            fin = finale_tennis(tournoi)
            if en_cours and not fin - timedelta(days=config["debut"] + 3) <= aujourdhui <= fin + timedelta(days=1):
                continue
            tournoi_tennis(evenements, comp, tournoi, aujourdhui)
    allege_tennis(evenements),
# ---------- Ligue 1 (ESPN) ----------

GRANDES_AFFICHES = {"Paris Saint-Germain", "Olympique de Marseille", "Olympique Lyonnais"}  # entre eux : à ne pas manquer
STADES = {"ESTAC Troyes": "Stade de l'Aube, Troyes"}  # ESPN se trompe de ville
DEBUT_BEIN = "2027-07-01"  # beIN Sports remplace Ligue 1+ à partir de la saison 2027-2028


def matchs_ligue1(evenements, calendrier, ecarts):
    """Ajoute et met à jour les matchs. ESPN dit (timeValid) si l'horaire est fixé ou provisoire."""
    connus = {e["id"]: e for e in evenements}
    for brut in calendrier:
        match, etat = brut["competitions"][0], brut["status"]["type"]
        cotes = {c["homeAway"]: c for c in match["competitors"]}
        noms = [cotes[c]["team"]["displayName"] for c in ("home", "away")]
        for i, nom in enumerate(noms):
            noms[i] = equipe("football", nom) or nom
            if not equipe("football", nom):
                ecarts.append(f"Ligue 1 : équipe inconnue du script ({nom})")
        identifiant = f"evt-l1-{brut['id']}"
        e = connus.get(identifiant)
        if e and e["status"] == "finished":
            continue
        jour, heure = heure_paris(brut["date"])
        reporte = etat["name"] in ("STATUS_POSTPONED", "STATUS_CANCELED", "STATUS_ABANDONED")
        fixe = match.get("timeValid", True) and not reporte
        if e is None:
            stade = match.get("venue") or {}
            nom, ville = stade.get("fullName") or "", (stade.get("address") or {}).get("city") or ""
            e = {"id": identifiant, "sport": "football", "competition": "ligue1", "title": "",
                 "venue": STADES.get(noms[0]) or (nom if not ville or ville in nom else f"{nom}, {ville}"),
                 "date": jour, "time": INCONNU, "status": "upcoming", "important": GRANDES_AFFICHES >= set(noms)}
            if jour >= DEBUT_BEIN:
                e["watch"] = ["bein"]
            evenements.append(e)
            connus[identifiant] = e
        note = "" if fixe else " (match reporté ; jour et horaire à confirmer)" if reporte else " (jour et horaire à confirmer)"
        e.update(title=" – ".join(noms) + note, date=jour, time=heure if fixe else INCONNU)
        if etat.get("completed") and not reporte:
            e.update(status="finished", title=" – ".join(noms), time=heure,
                     result=f"{cotes['home']['score']} – {cotes['away']['score']}")


def mois_ligue1(evenements, aujourdhui):
    """Du mois dernier à dans dix mois ; toute la saison en cours si aucun match n'est encore connu."""
    numero = aujourdhui.year * 12 + aujourdhui.month - 1
    debut = numero - 1
    if not any(e["competition"] == "ligue1" for e in evenements):
        debut = numero - (aujourdhui.month - 8) % 12
    return [f"{n // 12}{n % 12 + 1:02}" for n in range(debut, numero + 11)]


def maj_ligue1(evenements, aujourdhui, ecarts):
    for mois in mois_ligue1(evenements, aujourdhui):
        calendrier = lire(f"{ESPN}soccer/fra.1/scoreboard?limit=200&dates={mois}").get("events", [])
        matchs_ligue1(evenements, calendrier, ecarts)


# ---------- Mondial de handball (Wikipédia) ----------

# Page et genre des prochains Mondiaux. TheSportsDB les couvre aussi, mais ses horaires sont provisoires.
MONDIAUX_HAND = {"2027 World Men's Handball Championship": "hommes",
                 "2027 World Women's Handball Championship": "femmes"}
WIKIPEDIA = "https://en.wikipedia.org/w/api.php?"
# Code de Wikipédia : nom affiché dans l'appli.
NATIONS_HAND = {
    "ALG": "Algérie", "ANG": "Angola", "ARG": "Argentine", "AUT": "Autriche", "BHR": "Bahreïn", "BRA": "Brésil",
    "CGO": "Congo", "CHI": "Chili", "CHN": "Chine", "CPV": "Cap-Vert", "CRO": "Croatie", "CUB": "Cuba",
    "CZE": "Tchéquie", "DEN": "Danemark", "DRC": "RD Congo", "EGY": "Égypte", "ESP": "Espagne", "FRA": "France",
    "FRO": "Îles Féroé", "GER": "Allemagne", "GRE": "Grèce", "GRL": "Groenland", "GUI": "Guinée", "HUN": "Hongrie",
    "IRI": "Iran", "ISL": "Islande", "ITA": "Italie", "JPN": "Japon", "KAZ": "Kazakhstan", "KOR": "Corée du Sud",
    "KSA": "Arabie saoudite", "KUW": "Koweït", "MKD": "Macédoine du Nord", "MNE": "Monténégro", "NED": "Pays-Bas",
    "NOR": "Norvège", "PAR": "Paraguay", "POL": "Pologne", "POR": "Portugal", "QAT": "Qatar", "ROU": "Roumanie",
    "SEN": "Sénégal", "SLO": "Slovénie", "SRB": "Serbie", "SUI": "Suisse", "SVK": "Slovaquie", "SWE": "Suède",
    "TUN": "Tunisie", "TUR": "Turquie", "URU": "Uruguay", "USA": "États-Unis"}
# Partie de la page : étape affichée, et mots de l'évènement « à confirmer » qu'elle remplace.
# Le reste (Coupe du Président, matchs de classement) n'est pas dans l'appli.
TOURS_HAND = {"Main round": ("tour principal", "Tour principal"), "Quarterfinals": ("quart de finale", "Quarts de finale"),
              "Semifinals": ("demi-finale", "Demi-finales"), "Third place game": ("3e place", None), "Final": ("finale", "— Finale")}


def matchs_hand(page, ecarts):
    """Matchs d'une page : étape, date, heure, équipes, score et salle. Les équipes pas encore connues valent None."""
    matchs = []
    for section in re.split(r"^==(?!=)", page, flags=re.M)[1:]:
        grande = section.split("==")[0].strip()
        for partie in re.split(r"^===(?!=)", section, flags=re.M):
            petite = partie.split("===")[0].strip()
            etape = (f"groupe {petite[-1]}" if grande == "Preliminary round" and re.fullmatch(r"Group [A-H]", petite)
                     else grande if grande == "Main round" else petite if grande == "Final round" and petite in TOURS_HAND else None)
            if not etape:
                continue
            for boite in re.split(r"\{\{handballbox", partie, flags=re.I)[1:]:
                champs = {c: v.strip() for c, v in re.findall(r"^\|\s*(date|time|team1|team2|score|stadium)\s*=(.*)$", boite, re.M)}
                try:
                    jour = datetime.strptime(champs["date"], "%d %B %Y").date().isoformat()
                except (KeyError, ValueError):
                    continue
                noms = []
                for c in ("team1", "team2"):
                    code = re.match(r"\{\{hbw?(?:-rt)?\|([A-Z]{3})\b", champs.get(c, ""))
                    if code and code.group(1) not in NATIONS_HAND:
                        ecarts.append(f"Mondial de handball : code inconnu du script ({code.group(1)})")
                    noms.append(NATIONS_HAND.get(code.group(1)) if code else None)
                heure = re.match(r"([01]?\d|2[0-3]):[0-5]\d", champs.get("time", ""))
                score = re.match(r"(\d\d)\s*[–-]\s*(\d\d)\b", champs.get("score", ""))
                matchs.append({"etape": etape, "date": jour, "heure": heure.group().zfill(5) if heure else None, "noms": noms,
                               "score": score.groups() if score else None,
                               "salle": re.sub(r"\[\[(?:[^|\]]*\|)?([^\]]*)\]\]|<.*", r"\1", champs.get("stadium", "")).strip() or "Lieu à confirmer"})
    return matchs


def reporte_hand(evenements, matchs, genre, aujourdhui, ecarts):
    """Scores des matchs connus, et vraies affiches à la place des lignes « à confirmer »."""
    def notre(e):
        return e["competition"] == "mondial-hand" and f"Mondial {genre}" in e["title"]
    connus = [(e, e["title"].split(" (")[0].split(" – ")) for e in evenements if notre(e)]
    annee = matchs[0]["date"][:4] if matchs else ""
    for m in matchs:
        if None in m["noms"]:
            continue
        e, noms = next(((e, n) for e, n in connus if len(n) == 2 and set(n) == set(m["noms"]) and jours(e["date"], m["date"]) <= 1),
                       (None, None))
        if e is None:
            if m["etape"] not in TOURS_HAND:
                ecarts.append(f"Mondial {genre} : {m['date']} {' – '.join(m['noms'])} chez Wikipédia, absent ici")
                continue
            etape, noms = TOURS_HAND[m["etape"]][0], m["noms"]
            identifiant = "-".join(simplifie(" ".join([etape, *noms])).split())
            e = {"id": f"evt-hand{annee[2:]}{genre[0]}-{identifiant}", "sport": "handball", "competition": "mondial-hand",
                 "title": f"{' – '.join(noms)} (Mondial {genre}, {etape}{'' if m['heure'] else ' ; horaire à confirmer'})",
                 "venue": next((x["venue"] for x in evenements if x["sport"] == "handball" and simplifie(x["venue"]).startswith(simplifie(m["salle"].split(",")[0]))),
                               m["salle"]), "date": m["date"], "time": m["heure"] or INCONNU, "status": "upcoming",
                 "important": "France" in noms or etape in ("demi-finale", "finale")}
            if "France" in noms and etape == "tour principal" or etape in ("3e place", "finale"):
                e["watch"] = ["lequipe", "bein"]
            elif etape in ("quart de finale", "demi-finale"):  # L'Équipe en diffuse un de chaque
                e.update(watch=["bein", "lequipe"] if "France" in noms else ["bein"], **({"watchUnsure": True} if "France" in noms else {}))
            evenements.append(e)
            connus.append((e, noms))
        if e["status"] == "finished" and e.get("result"):
            continue
        if m["heure"] and e["time"] == INCONNU:
            e.update(date=m["date"], time=m["heure"], title=titre_confirme(e["title"]))
        elif m["heure"] and (e["date"], e["time"]) != (m["date"], m["heure"]):
            ecarts.append(f"{e['id']} : {e['date']} {e['time']} ici, {m['date']} {m['heure']} chez Wikipédia")
        if m["score"] and m["date"] <= aujourdhui.isoformat():
            buts = m["score"] if noms == m["noms"] else m["score"][::-1]
            e.update(status="finished", result=" – ".join(buts), title=titre_confirme(e["title"]))
    for tour, (_, mots) in TOURS_HAND.items():
        for e in [e for e in evenements if mots and notre_provisoire(e, genre, mots)]:
            du_jour = [m for m in matchs if m["etape"] == tour and m["date"] == e["date"]]
            if du_jour and all(None not in m["noms"] for m in du_jour):
                evenements.remove(e)


def notre_provisoire(e, genre, mots):
    return e["competition"] == "mondial-hand" and e["title"].startswith(f"Mondial {genre} ") and mots in e["title"]


def maj_handball(evenements, aujourdhui, ecarts):
    for page, genre in MONDIAUX_HAND.items():
        if not any(e["competition"] == "mondial-hand" and f"Mondial {genre}" in e["title"] and not e.get("result")
                   and jours(e["date"], aujourdhui.isoformat()) <= 20 for e in evenements):
            continue
        texte = lire(WIKIPEDIA + urllib.parse.urlencode({"action": "parse", "prop": "wikitext", "format": "json", "formatversion": 2,
                                                         "redirects": 1, "page": page}))["parse"]["wikitext"]
        matchs = matchs_hand(re.sub(r"<!--.*?-->", "", texte, flags=re.S), ecarts)
        if len(matchs) < 40:
            raise ValueError(f"mise en forme inattendue, {len(matchs)} matchs lus")
        reporte_hand(evenements, matchs, genre, aujourdhui, ecarts)


# ---------- UFC (ESPN) ----------

def cle_ufc(titre):
    """Numéro d'une soirée (« UFC 336 »), ou None pour une Fight Night."""
    numero = re.match(r"UFC (\d+)", titre)
    return numero.group(1) if numero else None


def resultat_ufc(combat, duel):
    """« Kopylov bat Adesanya (décision) » : noms de l'affiche, méthode, round et temps."""
    combattants = combat["competitors"]
    gagnant = next((c for c in combattants if c.get("winner")), None)
    if not gagnant:
        return None
    perdant = next(c for c in combattants if c is not gagnant)
    methode = next((texte for d in combat.get("details") or [] for mot, texte in (
        ("Decision", "décision"), ("Submission", "soumission"), ("Kotko", "KO/TKO"), ("KO", "KO/TKO"))
        if d["type"]["text"].startswith("Unofficial Winner") and mot in d["type"]["text"]), "")
    if methode in ("KO/TKO", "soumission"):
        methode += f", round {combat['status']['period']}, {combat['status']['displayClock']}"
    affiche_ufc = noms_ufc(duel)
    noms = [next((n for n in affiche_ufc if f" {simplifie(n)} " in f" {simplifie(c['athlete']['displayName'])} "),
                 c["athlete"]["displayName"]) for c in (gagnant, perdant)]
    return " bat ".join(noms) + (f" ({methode})" if methode else "")


def noms_ufc(duel):
    """« Strickland vs. Imavov 2 » : les deux noms, sans le numéro de la revanche."""
    return re.sub(r" \d$", "", duel).split(" vs. ")


def soirees_ufc(evenements, calendrier, ecarts):
    """Date, heure de la carte principale, affiche et résultat des soirées de l'UFC.

    Tant que l'affiche n'est pas connue, l'horaire d'ESPN est provisoire : il n'est pas repris.
    """
    connus = [e for e in evenements if e["competition"] == "ufc"]
    for soiree in calendrier:
        tete, _, duel = soiree["name"].partition(": ")
        combat = soiree["competitions"][-1]
        if " vs" not in duel or any("TBA" in c["athlete"]["displayName"] for c in combat["competitors"]):
            continue
        duel = re.sub(r" vs\.? ", " vs. ", duel)
        # ESPN donne à chaque combat l'heure de sa partie de soirée : celle du dernier est la carte principale.
        jour, heure = heure_paris(combat["date"])
        if not combat.get("timeValid", True):
            heure = INCONNU
        numero = cle_ufc(tete)
        e = next((x for x in connus if jours(x["date"], jour) <= (15 if numero else 1) and cle_ufc(x["title"]) == numero), None)
        etat = combat["status"]["type"]
        if e is None:
            if etat.get("completed"):
                continue
            lieu = combat.get("venue") or {}
            adresse = lieu.get("address") or {}
            e = {"id": f"evt-ufc-{soiree['id']}", "sport": "mma", "competition": "ufc", "title": f"{tete} — {duel}",
                 "venue": ", ".join(filter(None, (lieu.get("fullName"), adresse.get("city")))),
                 "date": jour, "time": heure, "status": "upcoming", "important": bool(numero)}
            evenements.append(e)
            connus.append(e)
        if e["status"] == "finished":
            continue
        if not all(f" {simplifie(nom)} " in f" {simplifie(e['title'])} " for nom in noms_ufc(duel)):
            if "affiche" not in e["title"]:
                ecarts.append(f"{e['id']} : affiche changée, {duel} chez ESPN")
            e["title"] = f"{tete} — {duel}"
        if heure != INCONNU:
            e.update(date=jour, time=heure, title=re.sub(r" [—;] horaire[^—;()]*confirmer$", "", titre_confirme(e["title"])))
        if etat.get("completed"):
            e["status"], resultat = "finished", resultat_ufc(combat, duel)
            if resultat:
                e["result"] = resultat


def maj_ufc(evenements, aujourdhui, ecarts):
    periode = f"{aujourdhui - timedelta(days=10):%Y%m%d}-{aujourdhui + timedelta(days=150):%Y%m%d}"
    soirees_ufc(evenements, lire(f"{ESPN}mma/ufc/scoreboard?limit=100&dates={periode}").get("events", []), ecarts)


# ---------- LoL (PandaScore) ----------

# LCK et LPL jouent presque chaque jour : leurs phases finales sont pour tous, leur saison régulière
# (« followOnly ») seulement pour qui suit une des deux équipes.
LOL = {
    4197: {"comp": "lec", "nom": "LEC", "lieu": "Riot Games Arena, Berlin"},
    4198: {"comp": "lcs", "nom": "LCS", "lieu": "États-Unis"},
    293: {"comp": "lck", "nom": "LCK", "lieu": "Corée du Sud", "finales_seulement": True},
    294: {"comp": "lpl", "nom": "LPL", "lieu": "Chine", "finales_seulement": True},
    297: {"comp": "worlds", "nom": "Worlds", "lieu": "Lieu à confirmer"},
}
SAISONS = {"Winter": "Hiver", "Spring": "Printemps", "Summer": "Été"}


def affiche_lol(titre):
    """Les deux équipes d'un titre « LEC Hiver 2027 — A – B (playoffs) », ou None."""
    noms = re.sub(r" \([^()]*\)$", "", titre.split(" — ", 1)[-1]).split(" : ")[-1].split(" – ")
    return [simplifie(n) for n in noms] if len(noms) == 2 else None


def jour_lol(comp, iso):
    """Jour de la rencontre sur place : une soirée américaine finit après minuit à Paris."""
    moment = datetime.fromisoformat(iso).astimezone(PARIS)
    return (moment - timedelta(hours=8 if comp in ("lcs", "worlds") else 0)).date().isoformat()


def titre_lol(ligue, m, noms):
    saison = " ".join(SAISONS.get(mot, mot) for mot in m["serie"]["full_name"].split())
    titre = f"{ligue['nom']} {saison} — "
    if m["name"].lower().startswith("grand final:") and m["tournament"]["name"] == "Playoffs":
        return titre + "Finale : " + " – ".join(noms)
    return titre + " – ".join(noms) + (" (playoffs)" if m["tournament"]["name"] == "Playoffs" else "")


def reporte_lol(evenements, matchs):
    """Reporte les matchs PandaScore : horaires, scores, nouvelles affiches."""
    incomplets = {(m["league"]["id"], jour_lol("", m["scheduled_at"])) for m in matchs
                  if m["status"] == "not_started" and len(m["opponents"]) != 2}
    utilises, remplaces = set(), {}
    for m in matchs:
        ligue = LOL[m["league"]["id"]]
        comp = ligue["comp"]
        if len(m["opponents"]) != 2 or m["status"] not in ("not_started", "running", "finished"):
            continue
        noms = [o["opponent"]["name"] for o in m["opponents"]]
        cles = [simplifie(n) for n in noms]
        jour, heure = heure_paris(m["scheduled_at"])
        prevus = {jour, heure_paris(m.get("original_scheduled_at") or m["scheduled_at"])[0]}
        ident = f"evt-ps-{m['id']}"
        e = next((e for e in evenements if e["id"] == ident), None)
        if not e:
            proches = [x for x in evenements if x["competition"] == comp and x["id"] not in utilises
                       and not x["id"].startswith("evt-ps-")
                       and sorted(affiche_lol(x["title"]) or []) == sorted(cles)
                       and min(jours(x["date"], j) for j in prevus) <= 1]
            e = min(proches, key=lambda x: jours(x["date"], jour), default=None)
        if not e:
            if m["status"] != "not_started" or "Promotion" in m["serie"]["full_name"]:
                continue
            discret = bool(ligue.get("finales_seulement")) and m["tournament"]["name"] != "Playoffs"
            sur_place = jour_lol(comp, m["scheduled_at"])
            provisoires = remplaces.get((comp, sur_place))
            if provisoires is None:
                provisoires = [x for x in evenements if x["competition"] == comp and x["date"] == sur_place
                               and x["status"] == "upcoming" and not affiche_lol(x["title"])]
            # Tant qu'une affiche du jour manque, la ligne provisoire reste.
            if provisoires and (m["league"]["id"], jour_lol("", m["scheduled_at"])) in incomplets:
                continue
            remplaces[(comp, sur_place)] = provisoires
            lieux = [x["venue"] for x in provisoires if "confirmer" not in x["venue"]]
            titre = titre_lol(ligue, m, noms)
            e = {"id": ident, "sport": "esport", "competition": comp, "title": titre,
                 "venue": lieux[0] if lieux else ligue["lieu"], "date": jour, "time": heure,
                 "status": "upcoming", "important": " — Finale : " in titre}
            if discret:
                e["followOnly"] = True
            position = evenements.index(provisoires[0]) if provisoires and provisoires[0] in evenements else len(evenements)
            evenements.insert(position, e)
        utilises.add(e["id"])
        if e["status"] == "finished" and e.get("result"):
            continue
        if m["status"] == "not_started":
            e.update(date=jour, time=heure)
        elif m["status"] == "finished":
            points = {simplifie(o["opponent"]["name"]): next(
                (r["score"] for r in m["results"] if r["team_id"] == o["opponent"]["id"]), None)
                for o in m["opponents"]}
            scores = [points[c] for c in affiche_lol(e["title"])]
            e["status"] = "finished"
            if None not in scores:
                e["result"] = f"{scores[0]} – {scores[1]}"
    a_retirer = {x["id"] for provisoires in remplaces.values() for x in provisoires}
    evenements[:] = [e for e in evenements if e["id"] not in a_retirer]


def maj_lol(evenements, aujourdhui, ecarts):
    cle = os.environ.get("PANDASCORE_TOKEN", "").strip()
    if not cle:
        print("PANDASCORE_TOKEN absent : LoL ignoré")
        return
    matchs, page = [], 1
    while True:
        lot = lire("https://api.pandascore.co/lol/matches?" + urllib.parse.urlencode({
            "filter[league_id]": ",".join(map(str, LOL)), "sort": "scheduled_at", "per_page": 100, "page": page,
            "range[scheduled_at]": f"{aujourdhui - timedelta(days=10)}T00:00:00Z,"
                                   f"{aujourdhui + timedelta(days=400)}T00:00:00Z"}),
            Authorization=f"Bearer {cle}")
        matchs += [m for m in lot if m["scheduled_at"]]
        if len(lot) < 100 or page == 20:
            break
        page += 1
    reporte_lol(evenements, matchs)
    allege_lol(evenements, aujourdhui)


def allege_lol(evenements, aujourdhui):
    """La saison régulière de LCK et de LPL ne reste que six semaines : assez pour le « dernier match » d'une équipe suivie."""
    limite = (aujourdhui - timedelta(days=42)).isoformat()
    evenements[:] = [e for e in evenements if not (e.get("followOnly") and e["sport"] == "esport" and e["date"] < limite)]


# ---------- Contrôles et écriture ----------

def verifie(avant, apres):
    """Refuse d'écrire un calendrier visiblement abîmé."""
    ids = [e["id"] for e in apres]
    assert len(ids) == len(set(ids)), "identifiants en double"
    # Les premiers tours de tennis partent en bloc au tournoi suivant : voir allege_tennis.
    avant, restants = ([e for e in liste if not e.get("followOnly")] for liste in (avant, apres))
    assert len(restants) >= len(avant) - 20, "trop d'évènements supprimés"
    for e in apres:
        date.fromisoformat(e["date"])
        assert re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d|--:--", e["time"]), f"heure invalide : {e['id']}"
        assert e["title"] and e["status"] in ("upcoming", "live", "finished"), f"invalide : {e['id']}"


def suivi_pannes(anciennes, pannes, aujourdhui):
    """Date de début de chaque panne, et s'il faut alerter.

    Une source refuse parfois les requêtes quelques minutes : la mise à jour du
    lendemain rattrape. L'action n'échoue, avec un mail de GitHub, qu'après 3 jours.
    """
    depuis = {nom: anciennes.get(nom, aujourdhui.isoformat()) for nom in pannes}
    return depuis, any(jours(debut, aujourdhui.isoformat()) >= 3 for debut in depuis.values())


def ecrit(chemin, texte, essai):
    ancien = chemin.read_text(encoding="utf-8") if chemin.exists() else ""
    if texte != ancien and not essai:
        chemin.write_text(texte, encoding="utf-8")


def commences(evenements, maintenant):
    """Évènements commencés depuis moins de 12 heures, encore sans résultat."""
    limites = [(maintenant - timedelta(hours=h)).strftime("%Y-%m-%d %H:%M") for h in (12, 0)]
    return [e for e in evenements if e["status"] != "finished" and e["time"] != INCONNU
            and limites[0] <= f"{e['date']} {e['time']}" <= limites[1]]


def sources_des(finis, sources):
    """Seulement les sources des évènements qui viennent de finir."""
    comps = {"MotoGP": {"motogp", "moto2", "moto3"}, "Formule 1": {"f1"}, "Ligue 1": {"ligue1"}, "UFC": {"ufc"},
             "Handball": {"mondial-hand"}, "PandaScore": {c["comp"] for c in LOL.values()}, "TheSportsDB": set(COMPETITIONS)}
    return {nom: (lambda evenements, *args: maj_tsdb(evenements, *args, commences(evenements, datetime.now(PARIS))))
            if nom == "TheSportsDB" else source
            for nom, source in sources.items() if comps.get(nom, set()) & {e["competition"] for e in finis}}


def main():
    essai = "--essai" in sys.argv
    aujourdhui = datetime.now(PARIS).date()
    donnees = json.loads(EVENTS.read_text(encoding="utf-8"))
    avant = donnees["events"]
    evenements = json.loads(json.dumps(avant))
    ecarts, pannes = [], {}
    sources = {"MotoGP": maj_motogp, "Formule 1": maj_f1, "Ligue 1": maj_ligue1, "Tennis": maj_tennis,
               "PandaScore": maj_lol, "UFC": maj_ufc, "Handball": maj_handball, "TheSportsDB": maj_tsdb}
    seulement_tennis = "--tennis" in sys.argv
    if seulement_tennis:
        sources = {"Tennis": lambda *args: maj_tennis(*args, en_cours=True)}
    seulement_resultats = "--resultats" in sys.argv
    if seulement_resultats:
        sources = sources_des(commences(evenements, datetime.now(PARIS)), sources)
    for nom, source in sources.items():
        copie, notes = json.loads(json.dumps(evenements)), []
        try:
            source(copie, aujourdhui, notes)
        except Exception as erreur:  # une source en panne ne doit pas bloquer l'autre
            pannes[nom] = f"{type(erreur).__name__} {erreur}"
            continue
        evenements, ecarts = copie, ecarts + notes
    verifie(avant, evenements)

    anciens = {e["id"]: e for e in avant}
    for e in evenements:
        if e != anciens.pop(e["id"], None):
            print("modifié :", e["date"], e["time"], e["title"], "|", e.get("result", ""))
    for e in anciens.values():
        print("retiré  :", e["date"], e["title"])
    print("\n".join(["Écarts :", *ecarts]) if ecarts else "Aucun écart")

    if evenements != avant:
        maintenant = datetime.now(PARIS).isoformat(timespec="seconds")
        lignes = ",\n".join(json.dumps(e, ensure_ascii=False) for e in evenements)
        ecrit(EVENTS, f'{{"updatedAt":"{maintenant}","events":[\n{lignes}\n]}}\n', essai)
    if seulement_tennis or seulement_resultats:  # le rapport reste celui de la mise à jour quotidienne, qui signale les pannes durables
        for erreur in pannes.values():
            print(f"::warning::Source en panne : {erreur}")
        return 0
    ancien = json.loads(RAPPORT.read_text(encoding="utf-8")) if RAPPORT.exists() else {}
    if "TheSportsDB" in pannes:  # source des écarts : les anciens restent valables
        ecarts = ancien.get("ecarts", [])
    depuis, alerte = suivi_pannes(ancien.get("pannes", {}), pannes, aujourdhui)
    hier = (aujourdhui - timedelta(days=1)).isoformat()
    sans_resultat = [e["id"] for e in evenements if e["date"] < hier and e["status"] != "finished"]
    rapport = {"ecarts": sorted(set(ecarts)), "passes_non_termines": sorted(sans_resultat), "pannes": depuis}
    ecrit(RAPPORT, json.dumps(rapport, ensure_ascii=False, indent=2) + "\n", essai)
    for nom, erreur in pannes.items():
        print(f"::warning::{nom} en panne depuis le {depuis[nom]} : {erreur}")
    return 1 if alerte else 0


if __name__ == "__main__":
    sys.exit(main())
