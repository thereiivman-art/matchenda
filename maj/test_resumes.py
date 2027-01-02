"""Tests de resumes.py, sans accès réseau : python3 -m unittest discover maj"""
import unittest
from datetime import date

import resumes


def evt(titre, comp, jour="2026-12-12", sport="rugby", **autres):
    return {"id": titre, "sport": sport, "competition": comp, "title": titre, "date": jour, "status": "finished", **autres}


def video(titre, publie="il y a 2 j", duree=300, ident="x"):
    return {"id": ident, "titre": titre, "publie": publie, "duree": duree}


def choix(evenement, *videos, evenements=(), jour=date(2026, 12, 14)):
    r = entree(evenement, *videos, evenements=evenements, jour=jour)
    return r and r["titre"]


def entree(evenement, *videos, evenements=(), jour=date(2026, 12, 14)):
    return resumes.trouve(evenement, [evenement, *evenements], jour, lambda chaine, requete: list(videos))


class Titres(unittest.TestCase):
    def verifie(self, evenement, acceptes, refuses):
        for t in acceptes:
            self.assertEqual(choix(evenement, video(t)), t)
        for t in refuses:
            self.assertIsNone(choix(evenement, video(t)), t)

    def test_top14(self):
        self.verifie(evt("Section Paloise – ASM Clermont", "top14"),
            ["TOP 14 Saison 2026-2027 - J13 - Résumé Section Paloise - ASM Clermont"],
            ["Résumé Section Paloise 30-26 ASM Clermont", "Résumé Section Paloise - ASM Clermont (30 - 26)",
             "Résumé : la Section Paloise bat l'ASM Clermont", "Résumé Section Paloise - Stade Toulousain",
             "Résumé Section Paloise - ASM Clermont 🏆", "Résumé Section Paloise - ASM Clermont | Une…",
             "TOP 14 - Essai de Léon DARRICARRERE (ASM) - Section Paloise - ASM Clermont"])

    def test_coupe_d_europe(self):
        self.verifie(evt("Saracens – Stade Rochelais (Champions Cup, J2)", "champcup"),
            ["Frantic finish! | Saracens v Stade Rochelais | Investec Champions Cup Extended Highlights"],
            ["Massive win! | Saracens v Stade Rochelais | Investec Champions Cup Extended Highlights",
             "La Rochelle stun Saracens | Saracens v Stade Rochelais | Investec Champions Cup Highlights"])

    def test_combat(self):
        self.verifie(evt("PFL Dubai — Nemkov vs. Bilostenniy (titre PFL poids lourds)", "pfl", sport="mma"),
            ["Choc des titans russes ! | Vadim Nemkov c. Sergei Bilostenniy - Temps forts du combat | PFL Dubaï"],
            ["Bilostenniy bat Nemkov | Temps forts du combat", "Nemkov vs Bilostenniy KO | Temps forts",
             "Temps forts | Sergei Bilostenniy defeats Vadim Nemkov"])

    def test_lol(self):
        self.verifie(evt("LEC — Finale : G2 Esports – Movistar KOI", "lec", sport="esport"),
            ["G2 vs MKOI Highlights ALL GAMES | LEC GRAND FINAL Playoffs Summer 2026 | G2 Esports vs Movistar KOI"],
            ["G2 vs MKOI Highlights Game 3 | LEC GRAND FINAL Playoffs Summer 2026 | G2 Esports vs Movistar KOI G3"])

    def test_wsbk(self):
        self.verifie(evt("WorldSBK — Manche 2/12, Portugal, samedi", "wsbk", sport="moto"),
            ["RÉSUMÉ COMPLET : Course 1 à Portimao 🔥 | 2026 #PortugueseWorldSBK 🇵🇹"],
            ["RÉSUMÉ COMPLET : Course 2 à Portimao 🔥 | 2026 #PortugueseWorldSBK 🇵🇹"])

    def test_motogp_provisoire(self):
        gp = evt("MotoGP — Course, GP : Portugal", "motogp", sport="moto")
        best = video("Best MotoGP Moments 🥵 | 2026 Portuguese GP")
        r = resumes.trouve(gp, [gp], date(2026, 12, 14), lambda c, q: [best])
        self.assertTrue(r["provisoire"])
        self.assertTrue(resumes.a_chercher(gp, {gp["id"]: r}, date(2026, 12, 30), False))
        complet = video("MotoGP HIGHLIGHTS 🎢 2026 Portuguese GP")
        self.assertNotIn("provisoire", resumes.trouve(gp, [gp], date(2026, 12, 14), lambda c, q: [best, complet]))


class Formule1(unittest.TestCase):
    def test_titres(self):
        course, sprint, qualifs = ({"id": f"evt-f1-1-{code}", "sport": "f1", "competition": "f1", "date": "2026-12-06", "status": "finished",
                                    "title": f"Formule 1 — {nom}, GP : Abou Dhabi"}
                                   for code, nom in (("course", "Course"), ("sprint", "Course sprint"), ("q", "Qualifications")))
        for titre, attendu in (("Meilleurs Moments | Grand Prix d'Abou Dabi 2026", course), ("Race Highlights | 2026 Abu Dhabi Grand Prix", course),
                               ("Grand Prix d'Abou Dabi 2026 | Meilleurs moments", course),
                               ("Meilleurs moments de la course sprint F1 | Grand Prix d'Abou Dabi 2026", sprint),
                               ("Qualifying Highlights | 2026 Abu Dhabi Grand Prix", qualifs),
                               ("Sprint Qualifying Highlights | 2026 Abu Dhabi Grand Prix", None), ("Race Highlights | 2026 Qatar Grand Prix", None),
                               ("F2 Feature Race Highlights | 2026 Abu Dhabi Grand Prix", None),
                               ("Verstappen Wins! Race Highlights | 2026 Abu Dhabi Grand Prix", None)):
            self.assertEqual([e["id"] for e in (course, sprint, qualifs) if resumes.titre_f1(titre, e)], [attendu["id"]] if attendu else [], titre)


class Dates(unittest.TestCase):
    titre = "Championnat des Nations 2026 : Le résumé COMPLET de France-Afrique du Sud"
    poule = evt("France – Afrique du Sud (Nations Championship)", "xvfrance", "2026-11-13")
    finale = evt("Nations Championship — Grande finale : France – Afrique du Sud", "nations", "2026-11-29")

    def test_la_finale_ne_sert_pas_au_match_de_poule(self):
        v = video(self.titre.replace("de France", "de la FINALE France"), "il y a 4 sem.")
        jour = date(2026, 12, 28)
        self.assertIsNone(choix(self.poule, v, evenements=[self.finale], jour=jour))
        self.assertEqual(choix(self.finale, v, evenements=[self.poule], jour=jour), v["titre"])

    def test_date_ambigue(self):
        self.assertIsNone(choix(self.poule, video(self.titre, "il y a 2 sem."), evenements=[self.finale], jour=date(2026, 12, 15)))
        self.assertEqual(choix(self.poule, video(self.titre, "il y a 1 m."), evenements=[self.finale], jour=date(2026, 12, 28)), self.titre)

    def test_age(self):
        self.assertEqual(resumes.age("il y a 2 sem."), (14, 21))
        self.assertIsNone(resumes.age("Diffusé il y a 9 j"))
        match = evt("Section Paloise – ASM Clermont", "top14")
        self.assertIsNone(choix(match, video("Résumé Section Paloise - ASM Clermont", "il y a 1 a")))


class RecoursTop14(unittest.TestCase):
    match = evt("Stade Toulousain – RC Toulon", "top14")
    officiel = "TOP 14 Saison 2026-2027 - J13 - Résumé Stade Toulousain - RC Toulon"
    club = "Le résumé de Toulouse / Toulon - Top 14 2026-27 (J13)"
    journee = "BOXING DAY 2026 : TOUS LES RÉSUMÉS DE LA 13ÈME JOURNÉE DU TOP 14"

    def cherche(self, *videos, jour=date(2026, 12, 13)):
        return resumes.trouve(self.match, [self.match], jour, lambda c, q: list(videos))

    def test_du_plus_precis_au_plus_large(self):
        titres = [video(t, "il y a 8 h") for t in (self.journee, self.club, self.officiel)]
        self.assertEqual(self.cherche(*titres)["titre"], self.officiel)
        self.assertEqual(self.cherche(*titres[:2])["titre"], self.club)
        journee = self.cherche(titres[0])
        self.assertTrue(journee["provisoire"] and journee["journee"])

    def test_club(self):
        self.assertIsNone(self.cherche(video("Le résumé de Toulouse 31-6 Toulon - Top 14 2026-27 (J13)", "il y a 8 h")))
        self.assertIsNone(self.cherche(video("Le résumé de Toulon / Bordeaux - Top 14 2026-27 (J11)", "il y a 8 h")))

    def test_la_journee_doit_etre_la_bonne(self):
        self.assertIsNone(self.cherche(video(self.journee, "il y a 7 j")))
        self.assertIsNone(self.cherche(video(self.journee, "il y a 1 j"), jour=date(2026, 12, 20)))
        self.assertIsNone(self.cherche(video(self.journee, "il y a 2 sem."), jour=date(2026, 12, 27)))


class Football(unittest.TestCase):
    def test_ligue1_clubs_score_et_saison(self):
        match = evt("RC Lens – Le Havre AC", "ligue1", "2026-12-05", "football", result="0 – 1")
        titre = "RC LENS - LE HAVRE AC (0-1) | 13e journée - Ligue 1 McDonald's 26/27"
        bon = entree(match, video("Résumé 13ème journée | Ligue 1 McDonald's 26/27"), video(titre, ident="ok"))
        self.assertEqual((bon["url"][-2:], bon["score"]), ("ok", True))
        for faux in (titre.replace("26/27", "25/26"), titre.replace("0-1", "1-1"), titre.replace("LE HAVRE AC", "OGC NICE")):
            self.assertIsNone(choix(match, video(faux)))

    def test_ldc_bonne_journee(self):
        jours = ("2026-10-13", "2026-10-14", "2026-10-20", "2026-12-09")
        autres = [evt("A – B", "ldc", j, "football") for j in jours]
        titre = "EVERY Champions League Goal From Matchday %d | Highlights"
        bon = entree(evt("Arsenal – Real Madrid", "ldc", "2026-12-09", "football"), video(titre % 2), video(titre % 3, ident="ok"),
                     evenements=autres)
        self.assertEqual((bon["url"][-2:], bon["journee"], "score" in bon), ("ok", True, False))
        finale = evt("Arsenal – Real Madrid", "ldc", "2027-05-01", "football")
        self.assertIsNone(choix(finale, video(titre % 3), evenements=autres, jour=date(2027, 5, 3)))


class Selection(unittest.TestCase):
    def test_a_chercher(self):
        match, jour = evt("Section Paloise – ASM Clermont", "top14"), date(2026, 12, 14)
        self.assertTrue(resumes.a_chercher(match, {}, jour, False))
        self.assertFalse(resumes.a_chercher(match, {match["id"]: {"url": "x"}}, jour, True))
        self.assertFalse(resumes.a_chercher({**match, "status": "upcoming"}, {}, jour, False))
        self.assertFalse(resumes.a_chercher(match, {}, date(2027, 2, 1), False))
        self.assertFalse(resumes.a_chercher({**match, "competition": "ufc"}, {}, jour, False))


if __name__ == "__main__":
    unittest.main()
