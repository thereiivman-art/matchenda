#!/usr/bin/env python3
"""Cherche les résumés vidéo des évènements terminés, sans dévoiler le résultat.

Pour chaque évènement terminé sans résumé, cherche sur les chaînes YouTube de
SOURCES et écrit resumes.json : {id de l'évènement: {url, source, titre}}.

Un titre n'est accepté que si, une fois retirés les noms des participants, tous ses
mots figurent dans NEUTRES. Un mot inconnu, un score, une couronne ou un titre coupé
suffisent à l'écarter : mieux vaut aucun lien qu'un lien qui donne le vainqueur.

Top 14 : à défaut du résumé officiel, celui d'un des deux clubs, puis en attendant la
vidéo de toute la journée (« provisoire », remplacée dès qu'un résumé du match sort).

Ligue 1 : les titres de la chaîne officielle donnent le score. L'entrée porte « score »,
et l'appli ne montre le lien qu'une fois le résultat affiché.
Ligue des Champions : la vidéo de tous les buts de la journée, au titre neutre.

Une entrée ajoutée à la main dans resumes.json n'est jamais remplacée.
Pas de source pour l'UFC : ses vidéos sont bloquées en France (vérifié le 28/12/2026).

Usage : python3 maj/resumes.py [--essai] [--tout]
  --essai : affiche sans rien écrire ; --tout : reprend tous les évènements passés.
"""
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta

from maj import ALIAS, EVENTS, GP_F1, PARIS, RACINE, affiche, ecrit, equipe, simplifie

RESUMES = RACINE / "resumes.json"
YOUTUBE = "https://www.youtube.com/"
PAUSE = 1.0
JOURS = 21          # au-delà, on ne cherche plus
JOURS_MOTOGP = 120  # le résumé complet d'une course sort plusieurs semaines après

TOP14 = ("TOP 14 - Officiel", "UCWrD2VhZdO-_W8QDBxiXmeg")
CANAL_RUGBY = ("CANAL+ Rugby", "UCHilbnRvR6JFqYTeczzk_mA")
# Chaînes de clubs dont les titres ne donnent pas le score : (source, recherche).
CLUBS = {
    "RC Toulon": (("RC Toulon", "UCpRec0XiokU9S7rnRQmheLA"), "Le résumé de Top 14"),
    "Stade Français Paris": (("Stade Français Paris", "UC9HI0fd8SE_IfSaFkVKfPLA"), "Le Grand Format de"),
    "Section Paloise": (("Section Paloise", "UCeGLBtBoQeyCbGgdb6J7ufA"), "Résumé Saison"),
}
NOMS_COURTS = {"Stade Toulousain": ["toulouse"], "Section Paloise": ["section"], "ASM Clermont": ["clermont"],
               "Castres Olympique": ["castres"], "Montpellier HR": ["montpellier"], "Stade Français Paris": ["paris"],
               "Union Bordeaux-Bègles": ["ubb"]}
FFR = ("France Rugby", "UCnH0bSmQqDBfNj9kZzCaINw")
NATIONS = ("Nations Championship", "UCMDN3VEKhM1LIJTDtGd7_Hw")
SIX_NATIONS = ("Six Nations", "UCL5bAcVfbxSAs-UM5f5ncWg")
EPCR = ("Champions Cup & Challenge Cup", "UCqn9RhigXvnvVUkKm5iAjxg")
MOTOGP = ("MotoGP", "UC8pYaQzbBBXg9GIOHRvTmDQ")
F1 = ("FORMULA 1", "UCB_qr75-ydFVKSF9Dmo6izg")
WSBK = ("WorldSBK", "UCeQf8mZkzUswAL42uQs84iA")
KAZA = ("Kaza LoL Highlights", "UC3Lh8yZe1MD-jCIXhBcVtqQ")
ONE = ("ONE Championship", "UCiormkBf3jm6mfb7k0yPbKA")
PFL = ("PFL", "UCPrONRG9hO1f-OrxW-WH-xg")
DAZN = ("DAZN Boxing", "UCurvRE5fGcdUgCYWgh-BDsg")
PBC = ("Premier Boxing Champions", "UCWXYAGB9SadlL6p5Bb66wWw")
LIGUE1 = ("Ligue 1 McDonald's", "UCQsH5XtIc9hONE1BQjucM0g")
UEFA = ("UEFA", "UCyGa1YEx9ST66rYrJTGIKOw")
NETFLIX = ("Netflix Sports", "UC_UJdqZuFhRXfeYXYrhwgJA")

# Chaînes officielles par compétition, de la préférée à la dernière.
SOURCES = {
    "top14": [TOP14], "nations": [FFR, NATIONS], "xvfrance": [FFR, NATIONS],
    "six-nations": [FFR, SIX_NATIONS], "champcup": [EPCR], "challengecup": [EPCR],
    "ligue1": [LIGUE1], "ldc": [UEFA],
    "f1": [F1], "motogp": [MOTOGP], "wsbk": [WSBK], "one": [ONE], "pfl": [PFL],
    **{c: [KAZA] for c in ("worlds", "lec", "lck", "lpl", "lcs")},
    **{c: [DAZN, PBC, NETFLIX] for c in ("wbc", "wba", "ibf", "wbo", "card-boxe")},
}

# Un de ces groupes de mots doit figurer dans le titre.
RESUME = ("resume", "resumes", "grand format", "highlights", "temps forts", "moments forts", "meilleurs moments",
          "faits saillants", "faits marquants", "points forts", "a la une", "moments")

NEUTRES = set("""
    a au aux avec c contre d de des du en et l la le les of on sur the to un une v vs x
    resume resumes complet complets highlights highlight extended instant full fight fights
    temps forts fort meilleurs moments moment faits saillants marquants points une best top officiels official
    match rencontre combat combats carte course race sprint tissot superpole game games all tous jeux grand
    prix gp motogp worldsbk netflix pbc dazn one night pfl
    top14 saison season summer spring winter hiver printemps ete split playoffs lock in cup coupe
    champions championnat championship nations six tournoi guinness mens men s investec epcr challenge
    lec lck lpl lcs worlds swiss stage day semaine week quarter quarterfinals quarts quart semifinals
    semi final finals finale finales demi grande phase poule poules pool round journee
    janvier fevrier mars avril mai juin juillet aout septembre octobre novembre decembre
    january february march april may june july august september october november december
    austrian japanese indonesian australian malaysian qatar portuguese valencia thai brazilian americas
    spanish french italian catalan dutch german czech british aragon san marino argentine hungarian
    phillip island portimao assen balaton park cremona cremone most donington misano magny cours estoril jerez
    10bet dhl toyota vodacom hollywoodbets emirates auvergne parma
    format boxing
    many so tries essais essai thriller scoring high end stunning frantic finish close contest quality nine eight seven
    matchup epic drama dramatic battle bataille two titans sensational extraordinary big hits bigger
    chaos press play for worth another watch rollercoaster choc duel spectacle festival palpitante
    palpitant epique serre haletant denouement attaque bout enorme memorable
    dans allianz arena action intense folie russes dubai pour titre mondial monde wbc wba ibf wbo
    gallois galloise ecossais ecossaise capitale londres paris lyon udine genes dublin cardiff edimbourg turin
""".split())
MOIS = "january|february|march|april|may|june|july|august|september|october|november|december"
INTERDITS = "👑🏆🥇🎉🍾😢😭💔"

LOL = {"g2 esports": "g2", "movistar koi": "mkoi", "karmine corp": "kc", "team vitality": "vit",
       "natus vincere": "navi", "team heretics": "th", "fnatic": "fnc", "sk gaming": "sk",
       "giantx": "gx", "shifters": "shft", "gen g": "gen", "hanwha life esports": "hle",
       "bilibili gaming": "blg", "top esports": "tes", "invictus gaming": "ig", "dplus kia": "dk",
       "anyone s legend": "al", "team liquid": "tl"}
LOL_AUTRES = {"gen g": ["geng"], "giantx": ["giant x"], "dplus kia": ["dplus"], "anyone s legend": ["anyones legend"]}

GP_YOUTUBE = {"autriche": "austrian", "japon": "japanese", "indonesie": "indonesian", "australie": "australian",
              "malaisie": "malaysian", "qatar": "qatar", "portugal": "portuguese", "valence": "valencia",
              "thailande": "thai", "bresil": "brazilian", "etats unis": "americas", "espagne": "spanish",
              "france": "french", "italie": "italian", "catalogne": "catalan", "pays bas": "dutch",
              "allemagne": "german", "tchequie": "czech", "grande bretagne": "british", "aragon": "aragon",
              "saint marin": "san marino", "argentine": "argentine", "hongrie": "hungarian"}


# ---------- Ce qu'on cherche ----------

def dans(mots, texte):
    return f" {mots} " in f" {texte} "


def adversaires(evenement):
    """Les deux noms du titre, sans la compétition ni les parenthèses, ou None."""
    titre = re.sub(r" \([^()]*\)", "", evenement["title"]).split(" ; ")[0]
    titre = re.split(r" — | : ", titre)[-1]
    noms = re.split(r" – | vs\.? ", titre)
    return noms if len(noms) == 2 else None


def recherches(evenement):
    """[(requête, groupes, provisoire)] : le titre doit contenir un nom de chaque groupe."""
    comp, annee = evenement["competition"], evenement["date"][:4]
    titre = simplifie(evenement["title"])
    if comp == "motogp":
        gp = next((en for fr, en in GP_YOUTUBE.items() if dans(fr, titre)), None)
        if not gp or "qualification" in titre or not ("course" in titre or "sprint" in titre):
            return []
        lieu = [f"{annee} {gp} gp"]
        if "sprint" in titre:
            return [(f"Top 3 Tissot Sprint Moments {annee} {gp} GP", [lieu, ["sprint moments"]], False)]
        return [(f"MotoGP HIGHLIGHTS {annee} {gp} GP", [lieu, ["motogp highlights"]], False),
                (f"Best MotoGP Moments {annee} {gp} GP", [lieu, ["best motogp moments"]], True)]
    if comp == "f1":
        gp = grand_prix_f1(evenement)
        return [(f"{NATURES_F1[nature_f1(evenement)][0]} {annee} {gp[0]} Grand Prix", [], False)] if gp else []
    if comp == "wsbk":
        course = "1" if "samedi" in titre else "2"
        ville = re.search(r"Manche (?:de |d'|finale, )(\w+)", evenement["title"])
        pays = next((en for fr, en in GP_YOUTUBE.items() if dans(fr, titre)), None)
        lieu = simplifie(ville.group(1)) if ville else f"{pays}worldsbk" if pays else None
        if not lieu:
            return []
        return [(f"Résumé complet Course {course} {lieu} {annee}",
                 [[lieu, lieu.replace("cremona", "cremone")], [f"course {course}", f"race {course}"],
                  ["resume complet", "full highlights", "meilleurs moments"], [annee]], False)]
    if comp == "one":
        soiree = re.match(r"ONE (?:Fight Night|Samurai) \d+", evenement["title"])
        return [(f"Moments forts {soiree.group()}", [[simplifie(soiree.group())]], False)] if soiree else []

    paire = affiche(evenement) or affiche({**evenement, "title": " – ".join(adversaires(evenement) or [])})
    if paire:
        noms = noms_rugby(evenement, paire)
        plus = {"top14": f"Résumé {annee}", "xvfrance": f"résumé {annee}"}.get(comp, f"highlights {annee}")
        return [(f"{plus} {paire[0]} {paire[1]}", noms, False)]
    noms = adversaires(evenement)
    if not noms or evenement["sport"] not in ("esport", "boxe", "mma"):
        return []
    if evenement["sport"] == "esport":
        simples = [simplifie(n) for n in noms]
        groupes = [[n, *LOL_AUTRES.get(n, []), *([LOL[n]] if n in LOL else [])] for n in simples]
        return [(f"{groupes[0][-1]} vs {groupes[1][-1]} Highlights ALL GAMES {comp} {annee}",
                 [*groupes, [comp]], False)]
    # Combats : le nom de famille doit y être, le prénom peut y être.
    groupes = [[simplifie(n), simplifie(n).split()[-1]] for n in noms]
    return [(f"{noms[0]} vs {noms[1]} highlights", groupes, False)]


def noms_rugby(evenement, paire):
    return [[a for a, nom in ALIAS[evenement["sport"]].items() if nom == equipe] for equipe in paire]


def recours_top14(evenement):
    """[(source, requête, groupes, journée entière)] quand le résumé officiel manque."""
    paire = affiche(evenement)
    if evenement["competition"] != "top14" or not paire:
        return []
    annee = evenement["date"][:4]
    noms = [n + NOMS_COURTS.get(club, []) for n, club in zip(noms_rugby(evenement, paire), paire)]
    courts = " ".join(NOMS_COURTS.get(club, [club])[0] for club in paire)
    recours = [(CLUBS[club][0], f"{CLUBS[club][1]} {courts}", noms, False)
               for club in paire if club in CLUBS]
    return recours + [
        (TOP14, f"Résumé de journée Saison {annee}", [["resume de journee"], ["top 14"]], True),
        (CANAL_RUGBY, "Tous les résumés de la journée du Top 14", [["tous les resumes de la"], ["top 14"]], True)]


# ---------- Formule 1 ----------

# Séance : (recherche, début de titre admis). Les titres sont traduits ou non selon les vidéos.
NATURES_F1 = {
    "course": ("Race Highlights", r"(race )?highlights|meilleurs moments|resume de la course"),
    "sprint": ("Sprint Highlights", r"sprint highlights|meilleurs moments de la course sprint( f1)?"),
    "q": ("Qualifying Highlights", r"qualifying highlights|meilleurs moments des qualifications( f1)?"),
}
AUTRES_F1 = {"Abu Dhabi": ["abou dabi"], "Mexico City": ["mexique"], "Barcelona-Catalunya": ["barcelone catalogne"]}


def nature_f1(evenement):
    return evenement["id"].rsplit("-", 1)[-1]


def grand_prix_f1(evenement):
    """Nom anglais du Grand Prix, puis ses autres écritures ; None s'il est inconnu."""
    nom = evenement["title"].split("GP : ")[-1]
    return next(([en, simplifie(en), simplifie(fr), *AUTRES_F1.get(en, [])] for en, (fr, _) in GP_F1.items() if fr == nom), None)


def titre_f1(titre, evenement):
    """Vrai si le titre dit seulement la séance et le Grand Prix : tout autre mot pourrait trahir le résultat."""
    lieu, annee = "|".join(map(re.escape, grand_prix_f1(evenement)[1:])), evenement["date"][:4]
    seance = NATURES_F1[nature_f1(evenement)][1]
    gp = rf"{annee} ({lieu}) grand prix|grand prix (d|de|du|des|de l) ({lieu}) {annee}"
    return re.fullmatch(rf"({seance}) ({gp})|({gp}) ({seance})", simplifie(titre)) is not None


# ---------- Football ----------

# Noms des clubs dans les titres de la chaîne de la Ligue 1, quand ALIAS ne les a pas.
CLUBS_LIGUE1 = {"losc lille": "Lille OSC", "paris football club": "Paris FC", "stade brestois 29": "Stade Brestois",
                "stade rennais fc": "Stade Rennais", "rc strasbourg alsace": "RC Strasbourg", "angers sco": "Angers SCO"}


def saison_de(jour):
    annee = int(jour[:4]) - (jour[5:] < "07-01")
    return f"{annee % 100}/{(annee + 1) % 100}"


def club_ligue1(nom):
    return CLUBS_LIGUE1.get(simplifie(nom)) or equipe("football", nom)


def resume_ligue1(evenement, cherche):
    """« RC LENS - LE HAVRE AC (0-1) | 13e journée - Ligue 1 McDonald's 26/27 » : clubs, score et saison doivent coller."""
    paire, saison = affiche(evenement), saison_de(evenement["date"])
    score = (evenement.get("result") or "").split(" (")[0].split(" – ")
    if not paire or len(score) != 2:
        return None
    for v in cherche(LIGUE1[1], f"{paire[0]} {paire[1]} {saison}"):
        m = re.match(r"(.+?) [-–] (.+?) \((\d+) ?[-–] ?(\d+)\) \|.*Ligue 1.* (\d\d/\d\d)$", v["titre"])
        if m and v["duree"] >= 90 and m.group(5) == saison and [m.group(3), m.group(4)] == score \
                and (club_ligue1(m.group(1)), club_ligue1(m.group(2))) == tuple(paire):
            return {"url": f"{YOUTUBE}watch?v={v['id']}", "source": LIGUE1[0], "titre": v["titre"], "score": True}
    return None


def journee_ldc(evenement, evenements):
    """Numéro de la journée de phase de ligue : les dates de la saison, regroupées par semaine. None ensuite."""
    jour = evenement["date"]
    debut = f"{int(jour[:4]) - (jour[5:] < '07-01')}-07-01"
    fin = f"{int(debut[:4]) + 1}-02-05"
    if not debut <= jour < fin:
        return None
    numero, precedent = 0, None
    for d in sorted({e["date"] for e in evenements if e["competition"] == "ldc" and debut <= e["date"] <= jour} | {jour}):
        if precedent is None or date.fromisoformat(d) - date.fromisoformat(precedent) > timedelta(days=4):
            numero += 1
        precedent = d
    return numero


def resume_ldc(evenement, evenements, aujourdhui, cherche):
    numero = journee_ldc(evenement, evenements)
    if not numero:
        return None
    for v in cherche(UEFA[1], f"Every Champions League Goal From Matchday {numero}"):
        if re.fullmatch(rf"every champions league goal from matchday {numero}( highlights)?", simplifie(v["titre"])) \
                and v["duree"] >= 90 and bonne_date(v["publie"], evenement["date"], [], aujourdhui, 45):
            return {"url": f"{YOUTUBE}watch?v={v['id']}", "source": UEFA[0], "titre": v["titre"], "journee": True}
    return None


# ---------- Titres et dates ----------

def sans_prenoms(titre, groupes):
    """« Vadim Nemkov c. Sergei Bilostenniy » -> « Nemkov c Bilostenniy »."""
    a, b = ("|".join(map(re.escape, g)) for g in groupes[:2])
    morceaux = [simplifie(m) for m in re.split(r"[|:!]| - ", titre)]
    return " ".join(re.sub(rf"^(?:\w+ )?({x}) (vs|v|c|contre) (?:\w+ )?({y})\b", r"\1 \2 \3", m)
                    for m in morceaux for x, y in [(a, b) if re.search(rf"^(?:\w+ )?({a}) ", m) else (b, a)])


def neutre(titre, groupes, combat=False):
    """Vrai si le titre désigne bien l'évènement et ne dit rien du résultat."""
    if titre.rstrip().endswith(("...", "…")) or any(c in titre for c in INTERDITS):
        return False
    texte = sans_prenoms(titre, groupes) if combat else simplifie(titre)
    if not any(dans(r, texte) for r in RESUME) or not all(any(dans(n, texte) for n in g) for g in groupes):
        return False
    reste = f" {texte} "
    for nom in sorted((n for g in groupes for n in g), key=len, reverse=True):
        while f" {nom} " in reste:
            reste = reste.replace(f" {nom} ", " ", 1)
    # Nombres admis : années, saisons, journées, manches. Tout autre nombre peut être un score.
    reste = re.sub(r" (20\d\d( 20\d\d| 2\d(?= ))?|j\d+|top (3|14)|(course|race|jour|day|week|round|journee|night) \d+"
                   rf"|({MOIS}) \d+"
                   r"|\d+(e|eme|ere) journee)(?= )", " ", reste)
    return all(m in NEUTRES or m.endswith("worldsbk") for m in reste.split())


UNITES = {"s": 0, "sec": 0, "min": 0, "h": 1 / 24, "j": 1, "sem": 7, "m": 30.4, "a": 365}


def age(texte):
    """« il y a 2 sem. » -> (14, 21) : âge minimal et maximal en jours, ou None."""
    m = re.fullmatch(r"il y a (\d+)\s(\w+)\.?", (texte or "").replace("\xa0", " "))
    if not m or m.group(2) not in UNITES:
        return None  # inconnu, ou « Diffusé il y a… » : une émission en direct
    n, unite = int(m.group(1)), UNITES[m.group(2)]
    return n * unite, (n + 1) * unite


def bonne_date(publie, jour, autres, aujourdhui, retard):
    """La vidéo est sortie après l'évènement, et pas plus de `retard` jours après.

    autres : dates de la même affiche. YouTube arrondit les dates : au moindre doute
    entre deux matchs, on refuse, car la vidéo du second dévoilerait qu'il a eu lieu.
    """
    def anciennete(j):
        return (aujourdhui - date.fromisoformat(j)).days
    intervalle = age(publie)
    if not intervalle or intervalle[0] > anciennete(jour) + 1 or intervalle[1] < anciennete(jour) - retard:
        return False
    for autre in autres:
        if autre > jour and intervalle[0] <= anciennete(autre) + 1:
            return False
        if autre < jour and intervalle[1] > anciennete(jour) + 1:
            return False
    return True


def date_de_journee(publie, jour, aujourdhui):
    """La vidéo d'une journée ne nomme pas les matchs : la date, connue au jour près, doit suffire."""
    intervalle, anciennete = age(publie), (aujourdhui - date.fromisoformat(jour)).days
    return bool(intervalle) and intervalle[1] - intervalle[0] <= 1 and anciennete - 3 <= intervalle[0] <= anciennete + 1


def finale(texte):
    return any(dans(m, simplifie(texte)) for m in ("finale", "final", "finals", "finales"))


def duree(texte):
    secondes = 0
    for partie in (texte or "0").split(":"):
        secondes = secondes * 60 + int(partie)
    return secondes


# ---------- YouTube ----------

def videos(objet):
    if isinstance(objet, dict):
        if "videoRenderer" in objet:
            yield objet["videoRenderer"]
        for valeur in objet.values():
            yield from videos(valeur)
    elif isinstance(objet, list):
        for valeur in objet:
            yield from videos(valeur)


def cherche(chaine, requete):
    """Résultats de la recherche d'une chaîne, avec les titres tels qu'affichés en France."""
    url = f"{YOUTUBE}channel/{chaine}/search?hl=fr&gl=FR&query={urllib.parse.quote(requete)}"
    entetes = {"User-Agent": "Mozilla/5.0 (compatible; matchenda/1.0)", "Accept-Language": "fr-FR,fr", "Cookie": "SOCS=CAI"}
    for essai in range(2):  # YouTube renvoie parfois une page vide
        with urllib.request.urlopen(urllib.request.Request(url, headers=entetes), timeout=30) as reponse:
            page = reponse.read().decode("utf-8")
        donnees = re.search(r"var ytInitialData = (\{.*?\});</script>", page, re.S)
        if donnees:
            break
        time.sleep(5)
    else:
        raise ValueError("page YouTube illisible")
    return [{"id": v["videoId"], "titre": "".join(r["text"] for r in v["title"]["runs"]),
             "publie": v.get("publishedTimeText", {}).get("simpleText"),
             "duree": duree(v.get("lengthText", {}).get("simpleText"))} for v in videos(json.loads(donnees.group(1)))]


def trouve(evenement, evenements, aujourdhui, cherche=cherche):
    if evenement["competition"] == "ligue1":
        return resume_ligue1(evenement, cherche)
    if evenement["competition"] == "ldc":
        return resume_ldc(evenement, evenements, aujourdhui, cherche)
    noms = [set(map(simplifie, adversaires(e) or [])) for e in (evenement, *evenements)]
    autres = [e["date"] for e, n in zip(evenements, noms[1:])
              if n and n == noms[0] and e["competition"] in SOURCES and e["date"] != evenement["date"]]
    combat = evenement["sport"] in ("boxe", "mma") and evenement["competition"] != "one"
    for requete, groupes, provisoire in recherches(evenement):
        retard = JOURS_MOTOGP if evenement["competition"] == "motogp" else 45
        for source, chaine in SOURCES[evenement["competition"]]:
            bonnes = [v for v in cherche(chaine, requete) if v["duree"] >= 90
                      and (titre_f1(v["titre"], evenement) if evenement["competition"] == "f1" else neutre(v["titre"], groupes, combat))
                      and (finale(evenement["title"]) or not finale(v["titre"]))
                      # Le titre de la vidéo dit « finale » : pas de confusion possible.
                      and bonne_date(v["publie"], evenement["date"], [] if finale(v["titre"]) else autres,
                                     aujourdhui, retard)]
            if bonnes:
                # À titre égal, la version longue.
                meilleure = max(bonnes, key=lambda v: v["duree"])
                entree = {"url": f"{YOUTUBE}watch?v={meilleure['id']}", "source": source, "titre": meilleure["titre"]}
                return {**entree, "provisoire": True} if provisoire else entree
    for (source, chaine), requete, groupes, journee in recours_top14(evenement):
        for v in cherche(chaine, requete):
            if v["duree"] >= 90 and neutre(v["titre"], groupes) and (
                    date_de_journee(v["publie"], evenement["date"], aujourdhui) if journee
                    else bonne_date(v["publie"], evenement["date"], autres, aujourdhui, 45)):
                entree = {"url": f"{YOUTUBE}watch?v={v['id']}", "source": source, "titre": v["titre"]}
                return {**entree, "provisoire": True, "journee": True} if journee else entree
    return None


def a_chercher(evenement, resumes, aujourdhui, tout):
    if evenement["competition"] not in SOURCES or evenement["status"] != "finished":
        return False
    actuel = resumes.get(evenement["id"])
    if actuel and not actuel.get("provisoire"):
        return False
    limite = JOURS_MOTOGP if evenement["competition"] == "motogp" else JOURS
    return tout or (aujourdhui - date.fromisoformat(evenement["date"])).days <= limite


def main():
    essai, tout = "--essai" in sys.argv, "--tout" in sys.argv
    aujourdhui = datetime.now(PARIS).date()
    evenements = json.loads(EVENTS.read_text(encoding="utf-8"))["events"]
    resumes = json.loads(RESUMES.read_text(encoding="utf-8")) if RESUMES.exists() else {}
    pannes = 0
    for e in evenements:
        if not a_chercher(e, resumes, aujourdhui, tout):
            continue
        try:
            entree = trouve(e, evenements, aujourdhui)
            pannes = 0
        except (OSError, ValueError, KeyError) as erreur:
            print("PANNE", e["id"], type(erreur).__name__, erreur, file=sys.stderr)
            pannes += 1
            if pannes == 3:  # YouTube ne répond plus : on garde ce qu'on a
                break
            continue
        finally:
            time.sleep(PAUSE)
        if entree and entree != resumes.get(e["id"]):
            resumes[e["id"]] = entree
            print("trouvé :", e["date"], e["title"], "|", entree["titre"])
        elif not entree:
            print("aucun  :", e["date"], e["title"])
    lignes = ",\n".join(f"{json.dumps(i)}: {json.dumps(r, ensure_ascii=False)}" for i, r in sorted(resumes.items()))
    ecrit(RESUMES, f"{{\n{lignes}\n}}\n", essai)
    return 1 if pannes else 0


if __name__ == "__main__":
    sys.exit(main())
