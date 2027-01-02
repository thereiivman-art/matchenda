"""Tests hors ligne : python3 -m unittest discover maj"""
import unittest
import urllib.error
from datetime import date
from unittest import mock

import classements as c


def espn(jour, dom, ext, score, essais=(0, 0), fini=True):
    """Match d'ESPN dont le reste des points vient de pénalités."""
    details = []
    for i, n in enumerate(essais):
        details += [{"type": {"text": "try"}, "team": {"id": str(i)}}] * n
        details += [{"type": {"text": "penalty goal"}, "team": {"id": str(i)}}] * ((score[i] - 5 * n) // 3)
    return {"date": jour + "T20:00Z", "status": {"type": {"completed": fini}}, "competitions": [{
        "details": details, "competitors": [
            {"homeAway": cote, "score": str(score[i]), "team": {"id": str(i), "displayName": nom}}
            for i, (cote, nom) in enumerate((("home", dom), ("away", ext)))]}]}


class Top14(unittest.TestCase):
    def test_bareme(self):
        self.assertEqual(c.bareme_top14(30, 10, 4, 1), 5)
        self.assertEqual(c.bareme_top14(30, 10, 4, 2), 4)
        self.assertEqual(c.bareme_top14(20, 20, 3, 0), 2)
        self.assertEqual(c.bareme_top14(20, 25, 1, 2), 1)
        self.assertEqual(c.bareme_top14(20, 26, 1, 2), 0)

    def test_essai_de_penalite(self):
        # Castres – Bordeaux, 27/12/2026 : ESPN détaille 38 des 45 points, le 6e essai donne le bonus.
        m = espn("2026-12-27", "Castres Olympique", "Bordeaux Begles", (15, 28), (3, 5))
        m["competitions"][0]["competitors"][1]["score"] = "35"
        self.assertEqual(c.matchs_top14([m])[0]["essais"], [3, 6])
        m["competitions"][0]["competitors"][1]["score"] = "33"
        with self.assertRaises(ValueError):
            c.matchs_top14([m])

    def test_phase_finale_et_matchs_a_venir_ignores(self):
        bruts = [espn("2027-06-19", "Pau", "Toulon", (9, 3)), espn("2026-10-24", "Pau", "Toulon", (3, 9)),
                 espn("2027-01-02", "Toulon", "Pau", (0, 0), fini=False)]
        self.assertEqual([m["date"] for m in c.matchs_top14(bruts)], ["2026-10-24"])

    def test_egalite_confrontation_directe(self):
        matchs = [{"equipes": e, "points": p, "essais": [0, 0]} for e, p in (
            (("A", "B"), (10, 0)), (("B", "C"), (60, 0)), (("C", "A"), (10, 0)), (("D", "C"), (20, 10)))]
        self.assertEqual([l["nom"] for l in c.range_equipes(matchs, c.bareme_top14)], ["B", "D", "A", "C"])
        matchs = [{"equipes": e, "points": p, "essais": [0, 0]} for e, p in ((("A", "B"), (10, 0)), (("B", "C"), (60, 0)))]
        self.assertEqual([l["nom"] for l in c.range_equipes(matchs, c.bareme_top14)], ["A", "B", "C"])

    def test_calendrier_incomplet_refuse(self):
        matchs = [{"equipes": ("A", "B"), "points": (10, 0), "essais": [0, 0]}] * 30
        with self.assertRaises(ValueError):
            c.table_top14(matchs, 2026)

    def test_dates(self):
        self.assertEqual(c.dates_top14(date(2026, 10, 31)),
                         (2026, ["202608", "20260831", "202609", "20260930", "202610", "20261031"]))
        self.assertEqual(c.dates_top14(date(2027, 1, 5))[1][-1], "202701")


class Autres(unittest.TestCase):
    def reponse(self, saison, joues):
        stats = {"rank": "1", "gamesPlayed": joues, "pointsDifference": "+51", "points": "10"}
        return {"children": [{"name": "Pool 1", "standings": {"season": saison, "seasonDisplayName": "2026-27", "entries": [
            {"team": {"displayName": "Pau"}, "stats": [{"name": n, "displayValue": v} for n, v in stats.items()]}]}}]}

    def test_espn(self):
        t = c.table_espn(self.reponse(2027, "2"), {"saison": 2027}, "rugby")
        self.assertEqual((t["saison"], t["groupes"]), ("2026-27", [{"nom": "Poule 1", "lignes": [
            {"rang": 1, "nom": "Section Paloise", "valeurs": [2, "+51", 10]}]}]))
        self.assertIsNone(c.table_espn(self.reponse(2026, "2"), {"saison": 2027}, "rugby"))
        self.assertIsNone(c.table_espn(self.reponse(2027, "0"), {"saison": 2027}, "rugby"))

    def test_lol(self):
        def tournoi(id, nom, debut, serie, arbre=False):
            return {"id": id, "name": nom, "begin_at": debut, "has_bracket": arbre,
                    "serie": {"id": serie, "full_name": "Winter 2027"}}
        tournois = [tournoi(1, "Regular Season", "2027-01-15", 9), tournoi(2, "Playoffs", "2027-02-20", 9, True),
                    tournoi(3, "Regular Season", "2026-07-01", 8)]
        choix = c.choix_lol(tournois)
        self.assertEqual([t["id"] for t in choix], [1])
        t = c.table_lol([(choix[0], [{"rank": 2, "wins": 1, "losses": 1, "team": {"name": "Fnatic"}},
                                     {"rank": 1, "wins": 2, "losses": 0, "team": {"name": "G2 Esports"}}])])
        self.assertEqual(t["saison"], "Hiver 2027")
        self.assertEqual([l["nom"] for l in t["groupes"][0]["lignes"]], ["G2 Esports", "Fnatic"])
        self.assertIsNone(c.table_lol([(choix[0], [{"rank": 1, "wins": 0, "losses": 0, "team": {"name": "Fnatic"}}])]))

    def test_noms_de_phase(self):
        for nom, attendu in (("Regular Season", ""), ("Group Stage", "Phase de groupes"), ("Rounds 1-2", "Tours 1 et 2"),
                             ("Round 3-4 Rise Group", "Tours 3 et 4, groupe Rise"), ("Round 5", "Tour 5"),
                             ("Group Ascend", "Groupe Ascend"), ("Knights Rivals", "Knights Rivals")):
            self.assertEqual(c.nom_phase(nom), attendu)

    def test_handball(self):
        def ev(titre, **autres):
            return {"competition": "mondial-hand", "date": "2027-01-14", "title": titre, **autres}
        matchs = [ev("France – Koweït (Mondial hommes, groupe D ; horaire à confirmer)", result="40 – 20"),
                  ev("Argentine – Brésil (Mondial hommes, groupe D)", result="28 – 28"),
                  ev("Brésil – Koweït (Mondial hommes, groupe D)")]
        lignes = c.table_handball(matchs, date(2027, 1, 15))["groupes"][0]["lignes"]
        self.assertEqual([(l["nom"], *l["valeurs"]) for l in lignes],
                         [("France", 1, "+20", 2), ("Argentine", 1, "0", 1), ("Brésil", 1, "0", 1), ("Koweït", 1, "-20", 0)])

    def test_handball_avant_le_debut(self):
        matchs = [{"competition": "mondial-hand", "date": "2027-01-14", "title": "France – Égypte (Mondial hommes, groupe D)"},
                  {"competition": "mondial-hand", "date": "2027-12-01", "title": "Norvège – Suède (Mondial femmes, groupe A)"}]
        table = c.table_handball(matchs, date(2026, 12, 28))
        self.assertEqual((table["saison"], table["colonnes"]), ("Hommes 2027 · début le 14 janvier", []))
        self.assertEqual([(l["rang"], l["nom"]) for l in table["groupes"][0]["lignes"]], [("", "Égypte"), ("", "France")])
        self.assertIsNone(c.table_handball(matchs[:1], date(2027, 6, 1)))

    def test_volley(self):
        poule = {"competition": "mondial-volley", "date": "2027-08-20", "athletes": ["Turquie", "France", "Égypte"],
                 "title": "Coupe du monde femmes — Groupe des Bleues (Coupe du monde femmes, groupe C : Turquie, France, Égypte)"}
        table = c.table_volley([poule], date(2026, 12, 28))
        self.assertEqual(table["saison"], "Femmes 2027 · début le 20 août")
        self.assertEqual([l["nom"] for l in table["groupes"][0]["lignes"]], ["Égypte", "France", "Turquie"])

        def match(affiche, score):
            return {"competition": "mondial-volley", "date": "2027-08-21", "title": f"{affiche} (Coupe du monde femmes, groupe C)", "result": score}
        # Une victoire en cinq sets passe devant deux défaites en cinq sets, à égalité de points.
        matchs = [match("France – Turquie", "3 – 2"), match("Turquie – Égypte", "2 – 3"), match("Égypte – Kenya", "3 – 0 (25-20, 25-20, 25-20)")]
        table = c.table_volley([poule, *matchs], date(2027, 8, 22))
        self.assertEqual(table["colonnes"], ["J", "V", "Sets", "Pts"])
        self.assertEqual([(l["nom"], *l["valeurs"]) for l in table["groupes"][0]["lignes"]],
                         [("Égypte", 2, 2, "+4", 5), ("France", 1, 1, "+1", 2), ("Turquie", 2, 0, "-2", 2), ("Kenya", 1, 0, "-3", 0)])


class Pilotes(unittest.TestCase):
    def test_titulaires_puis_classement(self):
        def pilote(prenom, nom, categorie, type="Official", pays="ES"):
            return {"name": prenom, "surname": nom, "country": {"iso": pays}, "current_career_step": {"type": type, "category": {"name": categorie}}}
        moto3 = {"groupes": [{"lignes": [{"nom": "Maximo Quiles", "pays": "ES"}, {"nom": "Luca Lunetta"}]}]}
        self.assertEqual(c.pilotes(
            [pilote("Marc", "Marquez", "MotoGP"), pilote("Pol", "Espargaro", "MotoGP", "Test"), pilote("Luca", "Lunetta ", "Moto2", pays="IT")],
            {"moto3": moto3}), ({"motogp": ["Marc Marquez"], "moto2": ["Luca Lunetta"], "moto3": ["Maximo Quiles"]},
                                {"Luca Lunetta": "IT", "Marc Marquez": "ES", "Maximo Quiles": "ES"}))


class Annonces(unittest.TestCase):
    def test_plateau_annonce_en_attendant_les_titulaires(self):
        tables = {"moto3": {"groupes": [{"lignes": [{"nom": "David Muñoz", "pays": "ES"}, {"nom": "Ancien Pilote"}]}]}}
        grille, pays = c.pilotes([], tables, {"moto3": {"David Munoz": "ES", "Guillem Planques": "FR"}})
        self.assertEqual(grille, {"moto3": ["David Muñoz", "Guillem Planques"]})
        self.assertEqual(pays["Guillem Planques"], "FR")


class Ligue1(unittest.TestCase):
    def test_paliers_d_apres_les_notes(self):
        notes = ["Champions League", "Champions League", None, None, "Relegation"]
        entrees = [{"team": {"displayName": nom}, "note": {"description": note} if note else None, "stats": [
            {"name": n, "displayValue": v} for n, v in (("rank", str(i)), ("gamesPlayed", "1"), ("points", "3"), ("pointDifferential", "+1"))]}
            for i, (nom, note) in enumerate(zip(["Lyon", "Marseille", "Lens", "Nice", "Brest"], notes), 1)]
        donnees = {"children": [{"name": "French Ligue 1", "standings": {"season": 2026, "seasonDisplayName": "2026-27 French Ligue 1", "entries": entrees}}]}
        t = c.table_espn(donnees, c.TABLES_ESPN["ligue1"], "football")
        self.assertEqual(t["paliers"], [{"rang": 2, "texte": "Ligue des Champions"}, {"rang": 4, "texte": "Maintien"}, {"rang": 5, "texte": "Relégation"}])
        self.assertEqual((t["saison"], t["groupes"][0]["lignes"][0]["nom"]), ("2026-27", "Olympique Lyonnais"))


class Formule1(unittest.TestCase):
    @staticmethod
    def donnees(points):
        stats = lambda cle, rang, n: [{"name": "rank", "value": rang}, {"name": cle, "value": n}]
        drapeau = lambda code: {"href": f"https://a.espncdn.com/i/teamlogos/countries/500/{code}.png"}
        return {"children": [
            {"name": "Driver Standings", "standings": {"season": "2027", "entries": [
                {"athlete": {"displayName": "Pierre Gasly", "flag": drapeau("fra")}, "stats": stats("championshipPts", 1, points)},
                {"athlete": {"displayName": "Lando Norris", "flag": drapeau("gbr")}, "stats": stats("championshipPts", 2, 0)}]}},
            {"name": "Constructor Standings", "standings": {"season": "2027", "entries": [
                {"team": {"displayName": "Alpine"}, "stats": stats("points", 1, points)}]}}]}

    def test_classements(self):
        t = c.table_f1(self.donnees(25.0))
        self.assertEqual([(g["nom"], g["lignes"]) for g in t["groupes"]], [
            ("Pilotes", [{"rang": 1, "nom": "Pierre Gasly", "valeurs": [25], "pays": "FR"}]),
            ("Constructeurs", [{"rang": 1, "nom": "Alpine", "valeurs": [25]}])])
        self.assertIsNone(c.table_f1(self.donnees(0)))

    def test_pilotes(self):
        self.assertEqual(c.pilotes_f1(self.donnees(0)), ({"f1": ["Lando Norris", "Pierre Gasly"]}, {"Pierre Gasly": "FR", "Lando Norris": "GB"}))
        self.assertEqual(c.pilotes_f1({"children": []}), ({}, {}))


class Tennis(unittest.TestCase):
    def test_classement(self):
        t = c.table_tennis({"update": "2026-12-24T08:00Z", "ranks": [{"current": 1, "points": 10350.0, "athlete": {"displayName": "Arthur Fils", "flag": "x/fra.png"}},
                                                                     {"current": 2, "points": 900.0, "athlete": {"displayName": "Sans Drapeau"}}]})
        self.assertEqual((t["saison"], t["groupes"][0]["lignes"]),
                         ("24 décembre 2026", [{"rang": 1, "nom": "Arthur Fils", "valeurs": [10350], "pays": "FR"}, {"rang": 2, "nom": "Sans Drapeau", "valeurs": [900]}]))
        self.assertIsNone(c.table_tennis({"ranks": []}))

    def test_entre_deux_saisons(self):
        """Début janvier, ESPN ne donne aucun classement : on garde le précédent, sans parler de panne."""
        with mock.patch.object(c.maj, "lire", return_value={"rankings": []}):
            self.assertIsNone(c.lire_tennis("atp"))
            self.assertIsNone(c.table_tennis(c.lire_tennis("atp")))
            self.assertEqual(c.joueurs_tennis(), ({}, {}))


class Moto(unittest.TestCase):
    def test_saison_pas_commencee(self):
        """Avant la première course, le classement de la saison est « introuvable » : vide, pas en panne."""
        introuvable = urllib.error.HTTPError("https://x", 404, "Not Found", {}, None)
        with mock.patch.object(c.maj, "lire", side_effect=introuvable):
            self.assertEqual(c.classement_moto("https://x"), [])
        with mock.patch.object(c.maj, "lire", side_effect=urllib.error.HTTPError("https://x", 500, "Erreur", {}, None)):
            self.assertRaises(urllib.error.HTTPError, c.classement_moto, "https://x")

    def test_garde_la_saison_precedente(self):
        pilote = {"position": 1, "points": 300, "rider": {"full_name": "Fabio Quartararo", "country": {"iso": "FR"}}}
        def lire(url):
            if url.endswith("seasons"):
                return [{"year": 2026, "id": "s26"}, {"year": 2027, "id": "s27"}]
            if "categories" in url:
                return [{"name": "MotoGP™", "id": "gp"}]
            if "season=s27" in url:
                raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
            return {"classification": {"rider": [pilote]}}
        with mock.patch.object(c.maj, "lire", side_effect=lire):
            tables = c.moto(date(2027, 1, 2))
        self.assertEqual(tables["motogp"]["saison"], "2026")


if __name__ == "__main__":
    unittest.main()
