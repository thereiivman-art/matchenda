"""Tests hors ligne : python3 -m unittest discover maj"""
import unittest
from datetime import date, datetime

import maj


def ev(id, comp, titre, jour, heure="--:--", sport="rugby", **autres):
    return {"id": id, "sport": sport, "competition": comp, "title": titre, "venue": "Stade",
            "date": jour, "time": heure, "status": "upcoming", "important": False, **autres}


def brut(id, dom, ext, jour, heure="20:00:00", statut="NS", score=(None, None), **autres):
    return {"idEvent": str(id), "strHomeTeam": dom, "strAwayTeam": ext, "dateEvent": jour, "strTime": heure,
            "strStatus": statut, "intHomeScore": score[0], "intAwayScore": score[1], "strVenue": "Ground", **autres}


def rugby(*bruts):
    return [maj.match_tsdb(b, "rugby") for b in bruts]


class Comparaison(unittest.TestCase):
    def test_horaire_manquant_complete(self):
        e = ev("a", "top14", "Racing 92 – LOU Rugby (J15 ; week-end des 23-24 janvier, jour et horaire à confirmer)",
               "2027-01-23", watch=["canal"])
        maj.compare([e], "top14", rugby(brut(1, "Racing Métro 92", "Lyon OU", "2027-01-24", "20:05:00")), [])
        self.assertEqual((e["date"], e["time"], e["title"]), ("2027-01-24", "21:05", "Racing 92 – LOU Rugby (J15)"))
        self.assertEqual(e["watch"], ["canal"])

    def test_horaire_connu_jamais_remplace(self):
        e, ecarts = ev("a", "top14", "Racing 92 – LOU Rugby", "2027-01-23", "21:00"), []
        maj.compare([e], "top14", rugby(brut(1, "Racing Métro 92", "Lyon OU", "2027-01-23", "15:00:00")), ecarts)
        self.assertEqual(e["time"], "21:00")
        self.assertEqual(len(ecarts), 1)

    def test_score(self):
        e = ev("a", "top14", "Racing 92 – LOU Rugby", "2027-01-23", "21:00")
        maj.compare([e], "top14", rugby(brut(1, "Racing Métro 92", "Lyon OU", "2027-01-23", statut="FT",
                                             score=("20", "0"))), [])
        self.assertEqual((e["status"], e["result"]), ("finished", "20 – 0"))

    def test_score_contredit_par_espn(self):
        config = maj.COMPETITIONS["champcup"]
        for espn, attendu in (("52 – 24", None), ("52 – 22", "52 – 22")):
            cache = {(config["espn"], "202612"): {("Racing 92", "Gloucester Rugby"): [("2026-12-13", espn)]}}
            matchs, ecarts = rugby(brut(1, "Racing Métro 92", "Gloucester", "2026-12-13", statut="FT",
                                        score=("52", "22"))), []
            maj.verifie_scores([], "champcup", config, "rugby", matchs, cache, ecarts)
            self.assertEqual((matchs[0]["score"], len(ecarts)), (attendu, 0 if attendu else 1))
            e = ev("a", "champcup", "Racing 92 – Gloucester Rugby", "2026-12-13", "18:30")
            maj.compare([e], "champcup", matchs, ecarts)
            self.assertEqual((e["status"], e.get("result")), ("finished", attendu))

    def test_resultat_existant_conserve(self):
        e = ev("a", "top14", "Racing 92 – LOU Rugby", "2027-01-23", "21:00", status="finished", result="20 – 0 (bonus)")
        maj.compare([e], "top14", rugby(brut(1, "Racing Métro 92", "Lyon OU", "2027-01-23", statut="FT",
                                             score=("20", "3"))), [])
        self.assertEqual(e["result"], "20 – 0 (bonus)")

    def test_horaires_provisoires_ignores(self):
        matchs = rugby(*[brut(i, "Racing Métro 92", "Lyon OU", "2027-01-23", "16:00:00") for i in range(6)],
                       brut(7, "Vannes", "Lyon OU", "2027-01-23"))
        maj.retire_horaires_provisoires(matchs)
        self.assertEqual([m["heure"] for m in matchs], [None] * 6 + ["21:00"])

    def test_heure_ete_et_minuit(self):
        self.assertEqual(maj.heure_paris("2027-06-05T22:30:00"), ("2027-06-06", "00:30"))
        self.assertEqual(maj.heure_paris("2027-03-06T16:00:00+0700"), ("2027-03-06", "10:00"))


class PhasesFinales(unittest.TestCase):
    config = maj.COMPETITIONS["champcup"]
    demies = [brut(1, "Leinster", "Stade Toulousain", "2027-05-01", "14:00:00"),
              brut(2, "Bath Rugby", "Bulls", "2027-05-02", "14:00:00")]

    def provisoires(self):
        return [ev("d1", "champcup", "Champions Cup — Demi-finales (programme à confirmer)", "2027-04-30"),
                ev("d2", "champcup", "Champions Cup — Demi-finales (programme à confirmer)", "2027-05-01"),
                ev("f", "champcup", "Champions Cup — Finale 2027", "2027-05-22")]

    def test_affiches_remplacent_provisoires(self):
        es = self.provisoires()
        for _ in range(2):  # une deuxième exécution ne change rien
            maj.ajoute_tour(es, "champcup", self.config, 150, rugby(*self.demies), [])
        self.assertEqual([e["title"] for e in es],
                         ["Champions Cup — Finale 2027", "Leinster – Stade Toulousain (Champions Cup, demi-finale)",
                          "Bath Rugby – Bulls (Champions Cup, demi-finale)"])
        self.assertEqual(es[1]["time"], "16:00")

    def test_tour_incomplet_ou_inconnu_ignore(self):
        for bruts in (self.demies[:1], [self.demies[0], brut(2, "Winner QF1", "Bulls", "2027-05-02")]):
            es = self.provisoires()
            maj.ajoute_tour(es, "champcup", self.config, 150, rugby(*bruts), [])
            self.assertEqual(es, self.provisoires())

    def test_finale(self):
        es = self.provisoires()
        maj.ajoute_tour(es, "champcup", self.config, 200, rugby(brut(3, "Leinster", "Bulls", "2027-05-22")), [])
        self.assertEqual([e["id"] for e in es], ["d1", "d2", "evt-tsdb-3"])
        self.assertTrue(es[2]["important"])

    def test_tours_eloignes_non_demandes(self):
        es = self.provisoires()
        self.assertEqual(maj.tours_proches(es, self.config, date(2027, 1, 1)), [])
        self.assertEqual(maj.tours_proches(es, self.config, date(2027, 3, 15)), [150])
        self.assertEqual(maj.tours_proches(es, self.config, date(2027, 4, 15)), [150, 200])

    def test_aller_retour(self):
        clubs = ["Arsenal", "Lille", "Lens", "Porto", "Liverpool", "Napoli", "Roma", "Como"]
        bruts = []
        for i in range(0, 8, 2):
            bruts += [brut(i, clubs[i], clubs[i + 1], "2027-04-06"), brut(i + 1, clubs[i + 1], clubs[i], "2027-04-14")]
        es = [ev(f"q{j}", "ldc", "Ligue des Champions — Quarts de finale (affiches et horaires à confirmer)", j,
                 sport="football") for j in ("2027-04-06", "2027-04-07", "2027-04-13", "2027-04-14")]
        matchs = [maj.match_tsdb(b, "football") for b in bruts]
        maj.ajoute_tour(es, "ldc", maj.COMPETITIONS["ldc"], 125, matchs, [])
        self.assertEqual(len(es), 8)
        self.assertIn("Arsenal – Lille OSC (Ligue des Champions, quart de finale aller)", [e["title"] for e in es])
        self.assertIn("Lille OSC – Arsenal (Ligue des Champions, quart de finale retour)", [e["title"] for e in es])

    def test_tirs_au_but(self):
        m, = rugby(brut(1, "Leinster", "Bulls", "2027-05-22", statut="AP", score=("1", "1"),
                        intHomeScoreExtra="4", intAwayScoreExtra="3"))
        self.assertEqual(m["score"], "1 – 1 (4-3 t.a.b.)")


class MotoGP(unittest.TestCase):
    def gp(self, seances):
        return [{"kind": "GP", "name": "GRAND PRIX OF THAILAND ", "date_start": "2027-03-05T08:00:00+07:00",
                 "date_end": "2027-03-07T18:00:00+07:00",
                 "broadcasts": [{"shortname": c, "date_start": d, "category": {"acronym": "MGP"}} for c, d in seances]}]

    def evenements(self):
        return [ev("tha-sprint", "motogp", "MotoGP — Qualifications et sprint, GP : Thaïlande (horaires à confirmer)",
                   "2027-03-06", sport="moto"),
                ev("tha-course", "motogp", "MotoGP — Course, GP : Thaïlande (horaire à confirmer ; circuit à homologuer)",
                   "2027-03-08", sport="moto")]

    def test_seances_publiees(self):
        es = self.evenements()
        calendrier = self.gp([("Q2", "2027-03-06T12:25:00+0700"), ("SPR", "2027-03-06T16:00:00+0700"),
                              ("RAC", "2027-03-07T15:00:00+0700")])
        for _ in range(2):
            maj.horaires_motogp(es, calendrier)
        self.assertEqual([(e["id"], e["date"], e["time"], e["title"]) for e in es], [
            ("tha-q", "2027-03-06", "06:25", "MotoGP — Qualifications, GP : Thaïlande"),
            ("tha-sprint", "2027-03-06", "10:00", "MotoGP — Course sprint, GP : Thaïlande"),
            ("tha-course", "2027-03-07", "09:00", "MotoGP — Course, GP : Thaïlande (circuit à homologuer)")])

    def test_moto2_et_moto3(self):
        es = [ev("evt-motogp27-tha-course", "motogp", "MotoGP — Course, GP : Thaïlande (horaire à confirmer ; circuit à homologuer)",
                 "2027-03-07", sport="moto", important=True)]
        for _ in range(2):  # une seule fois chacune
            maj.courses_moto2_moto3(es)
        calendrier = self.gp([("RAC", "2027-03-07T15:00:00+0700")])
        calendrier[0]["broadcasts"].append({"shortname": "RAC", "date_start": "2027-03-07T13:20:00+0700", "category": {"acronym": "MT2"}})
        maj.horaires_motogp(es, calendrier)
        self.assertEqual([(e["id"], e["competition"], e["time"], e["title"], e["important"]) for e in es], [
            ("evt-moto2-27-tha-course", "moto2", "07:20", "Moto2 — Course, GP : Thaïlande", False),
            ("evt-moto3-27-tha-course", "moto3", "--:--", "Moto3 — Course, GP : Thaïlande (horaire à confirmer)", False),
            ("evt-motogp27-tha-course", "motogp", "09:00", "MotoGP — Course, GP : Thaïlande (circuit à homologuer)", True)])

    def test_qualification_du_sprint(self):
        es = [ev("evt-motogp27-tha-course", "motogp", "MotoGP — Course, GP : Thaïlande (horaire à confirmer)", "2027-03-07", sport="moto", important=True)]
        for _ in range(2):  # une seule fois
            maj.qualifs_sprint(es)
        lu = lambda: [(e["id"], e["date"], e["time"], e["title"], e["important"]) for e in es[:-1]]
        self.assertEqual(lu(), [("evt-motogp27-tha-qs", "2027-03-05", "--:--", "MotoGP — Qualification du sprint, GP : Thaïlande (horaire à confirmer)", False)])
        maj.horaires_motogp(es, self.gp([("SPQ", "2027-03-05T16:00:00+0700"), ("SPR", "2027-03-06T16:00:00+0700")]))
        self.assertEqual(lu(), [("evt-motogp27-tha-qs", "2027-03-05", "10:00", "MotoGP — Qualification du sprint, GP : Thaïlande", False)])

    def test_sans_seance_seule_la_date_suit(self):
        es = self.evenements()
        maj.horaires_motogp(es, self.gp([]))
        self.assertEqual([(e["date"], e["time"]) for e in es], [("2027-03-06", "--:--"), ("2027-03-07", "--:--")])


def lol(id, equipes, quand, statut="not_started", score=(0, 0), tournoi="Regular Season", ligue=4197, nom="",
        prevu=None):
    return {"id": id, "league": {"id": ligue}, "serie": {"full_name": "Winter 2027"}, "tournament": {"name": tournoi},
            "name": nom, "status": statut, "scheduled_at": quand, "original_scheduled_at": prevu or quand,
            "opponents": [{"opponent": {"id": n, "name": n}} for n in equipes],
            "results": [{"team_id": n, "score": s} for n, s in zip(equipes, score)]}


class Ligue1(unittest.TestCase):
    @staticmethod
    def match(id, dom, ext, jour, etat="STATUS_SCHEDULED", fixe=True, score=("0", "0")):
        return {"id": id, "date": jour, "status": {"type": {"name": etat, "completed": etat == "STATUS_FULL_TIME"}},
                "competitions": [{"timeValid": fixe, "venue": {"fullName": "Stade", "address": {"city": "Ville"}}, "competitors": [
                    {"homeAway": "away", "team": {"displayName": ext}, "score": score[1]},
                    {"homeAway": "home", "team": {"displayName": dom}, "score": score[0]}]}]}

    def test_horaire_provisoire_puis_fixe_puis_score(self):
        evenements, lu = [], lambda: (evenements[0]["title"], evenements[0]["date"], evenements[0]["time"], evenements[0].get("result"))
        maj.matchs_ligue1(evenements, [self.match("1", "Paris Saint-Germain", "Marseille", "2027-02-06T20:00Z", fixe=False)], [])
        self.assertEqual(lu(), ("Paris Saint-Germain – Olympique de Marseille (jour et horaire à confirmer)", "2027-02-06", "--:--", None))
        self.assertTrue(evenements[0]["important"])
        maj.matchs_ligue1(evenements, [self.match("1", "Paris Saint-Germain", "Marseille", "2027-02-07T19:45Z")], [])
        self.assertEqual(lu(), ("Paris Saint-Germain – Olympique de Marseille", "2027-02-07", "20:45", None))
        maj.matchs_ligue1(evenements, [self.match("1", "Paris Saint-Germain", "Marseille", "2027-02-07T19:45Z", "STATUS_POSTPONED")], [])
        self.assertEqual((lu()[2], evenements[0]["status"]), ("--:--", "upcoming"))
        maj.matchs_ligue1(evenements, [self.match("1", "Paris Saint-Germain", "Marseille", "2027-02-10T20:00Z", "STATUS_FULL_TIME", score=("2", "1"))], [])
        self.assertEqual(lu(), ("Paris Saint-Germain – Olympique de Marseille", "2027-02-10", "21:00", "2 – 1"))
        self.assertEqual(len(evenements), 1)

    def test_diffuseur_et_promu_inconnu(self):
        evenements, ecarts = [], []
        maj.matchs_ligue1(evenements, [self.match("2", "Lens", "Promu", "2027-08-20T18:45Z"), self.match("3", "Lens", "Nice", "2027-05-20T18:45Z")], ecarts)
        self.assertEqual([(e["title"], e.get("watch")) for e in evenements], [("RC Lens – Promu", ["bein"]), ("RC Lens – OGC Nice", None)])
        self.assertEqual(len(ecarts), 1)

    def test_mois(self):
        self.assertEqual(maj.mois_ligue1([], date(2026, 12, 28))[0], "202608")
        mois = maj.mois_ligue1([{"competition": "ligue1"}], date(2027, 1, 3))
        self.assertEqual((mois[0], mois[-1]), ("202612", "202711"))


class Formule1(unittest.TestCase):
    @staticmethod
    def gp(nom, *seances):
        return {"id": "1", "name": nom, "circuit": {"fullName": "Track"}, "competitions": [
            {"type": {"abbreviation": code}, "date": jour, "status": {"type": {"name": etat, "completed": etat == "STATUS_FINAL"}},
             "competitors": [{"order": i, "athlete": {"shortName": n}} for i, n in premiers]} for code, jour, etat, premiers in seances]}

    def test_calendrier_puis_podium(self):
        evenements, jour = [], date(2027, 3, 30)
        prevu = "STATUS_SCHEDULED"
        maj.seances_f1(evenements, [self.gp("Qatar Airways Australian Grand Prix", ("FP1", "2027-04-02T01:30Z", prevu, []),
                                            ("Race", "2027-04-04T05:00Z", prevu, []))], jour, [])
        self.assertEqual([(e["title"], e["date"], e["time"], e["important"]) for e in evenements],
                         [("Formule 1 — Course, GP : Australie", "2027-04-04", "07:00", True)])
        fini = self.gp("Qatar Airways Australian Grand Prix",
                       ("Race", "2027-04-04T06:00Z", "STATUS_FINAL", [(2, "O. Piastri"), (1, "P. Gasly"), (3, "L. Norris")]))
        maj.seances_f1(evenements, [fini], date(2027, 4, 4), [])
        self.assertEqual(evenements[0]["result"], "1. P. Gasly — 2. O. Piastri — 3. L. Norris")
        self.assertEqual((evenements[0]["time"], evenements[0]["status"]), ("08:00", "finished"))

    def test_annulation_passe_et_grand_prix_inconnu(self):
        evenements, ecarts = [], []
        seance = ("Race", "2027-04-04T05:00Z", "STATUS_SCHEDULED", [])
        maj.seances_f1(evenements, [self.gp("Pirelli Rwandan Grand Prix", seance)], date(2027, 4, 5), [])
        self.assertEqual(evenements, [])
        maj.seances_f1(evenements, [self.gp("Pirelli Rwandan Grand Prix", seance)], date(2027, 4, 1), [])
        self.assertEqual((evenements[0]["title"], evenements[0]["venue"]), ("Formule 1 — Course, GP : Pirelli Rwandan", "Track"))
        maj.seances_f1(evenements, [self.gp("Pirelli Rwandan Grand Prix", (*seance[:2], "STATUS_CANCELED", []))], date(2027, 4, 1), ecarts)
        self.assertEqual((evenements, len(ecarts)), ([], 1))


class Tennis(unittest.TestCase):
    @staticmethod
    def rencontre(id, tour, jour, joueurs, etat="STATUS_SCHEDULED", sets=(), **autres):
        return {"id": id, "date": jour, "round": {"displayName": tour}, "venue": {"court": "Court Philippe-Chatrier"},
                "status": {"type": {"name": etat, "completed": etat != "STATUS_SCHEDULED"}},
                "competitors": [{"id": str(i) if nom else f"-{i}", "order": i, "winner": i == 1 and etat != "STATUS_SCHEDULED",
                                 "athlete": {"displayName": nom or "TBD", "flag": {"href": f"x/{pays}.png"}},
                                 "linescores": [{"value": s[i - 1], "winner": s[i - 1] > s[2 - i]} for s in sets]}
                                for i, (nom, pays) in enumerate(joueurs, 1)], **autres}

    @staticmethod
    def tournoi(*rencontres):
        return {"id": "172-2027", "endDate": "2027-06-07T03:59Z",
                "groupings": [{"grouping": {"slug": "mens-singles"}, "competitions": list(rencontres)},
                              {"grouping": {"slug": "mens-doubles"}, "competitions": [Tennis.rencontre("d", "Final", "2027-06-05T13:00Z", FILS_SINNER)]}]}

    def joue(self, evenements, jour, *rencontres):
        maj.tournoi_tennis(evenements, "roland-garros", self.tournoi(*rencontres), jour)
        return {e["id"].removeprefix("evt-tennis-"): e for e in evenements}

    def test_rendez_vous_avant_le_tirage(self):
        es = self.joue([], date(2027, 1, 1), self.rencontre("1", "Final", "2027-06-06T04:00Z", ((None, ""), (None, "")), timeValid=False))
        self.assertEqual([(e["title"].split(" — ")[1], e["date"], e["important"]) for e in es.values()],
                         [("Début du tournoi", "2027-05-23", False), ("Quarts de finale", "2027-06-01", False),
                          ("Quarts de finale", "2027-06-02", False), ("Demi-finales dames", "2027-06-03", True),
                          ("Demi-finales messieurs", "2027-06-04", True), ("Finale dames", "2027-06-05", True),
                          ("Finale messieurs", "2027-06-06", True)])

    def test_premiers_tours_qualifications_et_match_pas_programme(self):
        es = self.joue([], date(2027, 5, 24),
                       self.rencontre("q", "Qualifying Final", "2027-05-20T09:00Z", FILS_SINNER),
                       self.rencontre("r1", "Round 1", "2027-05-24T18:15Z", FILS_SINNER),
                       self.rencontre("r2", "Round 2", "2027-05-23T04:00Z", FILS_SINNER, timeValid=False))
        self.assertFalse({"q", "r2", "d", "roland-garros-2027-debut"} & set(es))
        self.assertEqual((es["r1"]["time"], es["r1"]["followOnly"], es["r1"]["important"], es["r1"]["watch"]), ("20:15", True, False, ["prime"]))

    def test_affiche_puis_resultat(self):
        es, jour = [], date(2027, 6, 5)
        finale = ("f", "Final", "2027-06-06T04:00Z", FILS_SINNER)
        connus = self.joue(es, jour, self.rencontre(*finale, timeValid=False))
        self.assertNotIn("roland-garros-2027-finale-messieurs", connus)
        self.assertEqual((connus["f"]["title"], connus["f"]["date"], connus["f"]["time"], connus["f"]["watch"]),
                         ("Arthur Fils – Jannik Sinner (Roland-Garros, finale messieurs)", "2027-06-06", "--:--", ["francetv", "prime"]))
        finale = ("f", "Final", "2027-06-06T13:00Z", FILS_SINNER)
        connus = self.joue(es, jour, self.rencontre(*finale, "STATUS_FINAL", ((6, 4), (3, 6), (7, 6), (6, 2))))
        self.assertEqual((connus["f"]["status"], connus["f"]["result"]), ("finished", "3 – 1 (6-4 3-6 7-6 6-2)"))
        connus = self.joue(es, jour, self.rencontre(*finale))
        self.assertEqual(connus["f"]["status"], "finished")

    def test_abandon_et_forfait(self):
        for etat, sets, attendu in (("STATUS_RETIRED", ((4, 6), (3, 0)), "Arthur Fils vainqueur par abandon (4-6 3-0)"),
                                    ("STATUS_WALKOVER", (), "Arthur Fils vainqueur par forfait")):
            es = self.joue([], date(2027, 6, 5), self.rencontre("s", "Semifinal", "2027-06-04T13:00Z", FILS_SINNER, etat, sets))
            self.assertEqual(es["s"]["result"], attendu)

    def test_premiers_tours_du_dernier_tournoi_seulement(self):
        es = [dict(ev(i, "x", "A – B", jour, sport="tennis"), **plus) for i, jour, plus in (
            ("vieux", "2027-01-20", {"followOnly": True}), ("quart", "2027-01-26", {}), ("neuf", "2027-05-24", {"followOnly": True}))]
        maj.allege_tennis(es)
        self.assertEqual([e["id"] for e in es], ["quart", "neuf"])


FILS_SINNER = (("Arthur Fils", "fra"), ("Jannik Sinner", "ita"))


class LoL(unittest.TestCase):
    def evenements(self):
        return [ev("r", "lec", "LEC Hiver 2027 — G2 Esports – Fnatic", "2027-01-31", "18:30", sport="esport"),
                ev("s4", "lec", "LEC Hiver 2027 — Semaine 4 (affiches à confirmer)", "2027-02-04", sport="esport"),
                ev("fin", "lec", "LEC Hiver 2027 — Finale", "2027-03-14", sport="esport")]

    def test_report_et_score_dans_l_ordre_du_titre(self):
        es = self.evenements()
        maj.reporte_lol(es, [lol(1, ["Fnatic", "G2 Esports"], "2027-02-02T17:00:00Z", prevu="2027-01-31T17:30:00Z")])
        self.assertEqual((es[0]["date"], es[0]["time"]), ("2027-02-02", "18:00"))
        maj.reporte_lol(es, [lol(1, ["Fnatic", "G2 Esports"], "2027-02-02T17:00:00Z", "finished", (1, 2))])
        self.assertEqual((es[0]["status"], es[0]["result"]), ("finished", "2 – 1"))

    def test_affiches_remplacent_provisoire(self):
        es = self.evenements()
        matchs = [lol(2, ["SK Gaming", "Movistar KOI"], "2027-02-04T16:00:00Z"),
                  lol(3, ["Fnatic", "Natus Vincere"], "2027-02-04T18:15:00Z")]
        for _ in range(2):
            maj.reporte_lol(es, matchs)
        self.assertEqual([e["id"] for e in es], ["r", "evt-ps-2", "evt-ps-3", "fin"])
        self.assertEqual((es[1]["title"], es[1]["time"]), ("LEC Hiver 2027 — SK Gaming – Movistar KOI", "17:00"))

    def test_affiche_manquante_garde_le_provisoire(self):
        es = self.evenements()
        maj.reporte_lol(es, [lol(2, ["SK Gaming", "Movistar KOI"], "2027-02-04T16:00:00Z"),
                             lol(3, ["Fnatic"], "2027-02-04T18:15:00Z")])
        self.assertEqual(es, self.evenements())

    def test_finale(self):
        es = self.evenements()
        maj.reporte_lol(es, [lol(4, ["G2 Esports", "Fnatic"], "2027-03-14T16:00:00Z", tournoi="Playoffs",
                                 nom="Grand final: G2 vs FNC")])
        self.assertEqual((es[-1]["title"], es[-1]["important"]),
                         ("LEC Hiver 2027 — Finale : G2 Esports – Fnatic", True))
        self.assertEqual(len(es), 3)

    def test_lck_saison_reguliere_pour_qui_suit(self):
        es = []
        maj.reporte_lol(es, [lol(5, ["T1", "Gen.G"], "2027-02-04T08:00:00Z", ligue=293),
                             lol(6, ["T1", "KT"], "2027-03-04T08:00:00Z", ligue=293, tournoi="Playoffs"),
                             lol(7, ["Fnatic", "G2 Esports"], "2027-02-06T17:00:00Z")])
        self.assertEqual([(e["title"], e.get("followOnly", False)) for e in es], [
            ("LCK Hiver 2027 — T1 – Gen.G", True), ("LCK Hiver 2027 — T1 – KT (playoffs)", False), ("LEC Hiver 2027 — Fnatic – G2 Esports", False)])
        # Six semaines après, la saison régulière s'en va ; les playoffs et le tennis restent.
        es.append({"id": "r1", "sport": "tennis", "competition": "open-australie", "date": "2027-01-18", "followOnly": True})
        maj.allege_lol(es, date(2027, 3, 1))
        self.assertEqual(len(es), 4)
        maj.allege_lol(es, date(2027, 3, 20))
        self.assertEqual([e["id"] for e in es], ["evt-ps-6", "evt-ps-7", "r1"])

    def test_tennis_allege_sans_toucher_au_lol(self):
        es = [{"id": "lck", "sport": "esport", "date": "2027-06-01", "followOnly": True},
              {"id": "vieux", "sport": "tennis", "date": "2027-01-20", "followOnly": True},
              {"id": "neuf", "sport": "tennis", "date": "2027-05-24", "followOnly": True}]
        maj.allege_tennis(es)
        self.assertEqual([e["id"] for e in es], ["lck", "neuf"])


class MatchsAbsents(unittest.TestCase):
    def ajoute(self, es, comp, *bruts):
        ecarts = []
        maj.ajoute_absents(es, comp, maj.COMPETITIONS[comp], 14, rugby(*bruts), ecarts)
        return ecarts

    def test_ajoute_le_match_absent(self):
        es = [ev("a", "top14", "Stade Toulousain – RC Toulon (J12)", "2026-12-19", venue="Stade Ernest-Wallon, Toulouse")]
        self.assertEqual(self.ajoute(es, "top14", brut("9", "Stade Toulousain", "Stade Rochelais", "2027-01-02")), [])
        self.assertEqual((es[1]["id"], es[1]["title"], es[1]["date"], es[1]["time"], es[1]["venue"], es[1]["status"]),
                         ("evt-tsdb-9", "Stade Toulousain – Stade Rochelais (J14)", "2027-01-02", "21:00",
                          "Stade Ernest-Wallon, Toulouse", "upcoming"))

    def test_ne_double_pas(self):
        es = [ev("a", "top14", "Stade Toulousain – Stade Rochelais (J14)", "2027-01-03")]
        self.assertEqual(self.ajoute(es, "top14", brut("9", "Stade Toulousain", "Stade Rochelais", "2027-01-02")), [])
        self.assertEqual(len(es), 1)

    def test_signale_sans_ajouter(self):
        es = [ev("a", "top14", "Stade Toulousain – RC Toulon (J14)", "2027-01-03")]
        self.assertEqual(len(self.ajoute(es, "top14", brut("9", "Stade Toulousain", "Stade Rochelais", "2027-01-02"))), 1)
        self.assertEqual(len(self.ajoute(es, "top14", brut("8", "Équipe Inventée", "Stade Rochelais", "2027-01-02"))), 1)
        self.assertEqual(len(es), 1)


def boite(jour, heure, e1, e2, score=""):
    return (f"{{{{handballbox\n|date={jour}\n|time={heure}\n|team1={{{{hb-rt|{e1}}}}}\n|score={score}\n"
            f"|team2={{{{hb|{e2}}}}}\n|stadium=[[ZAG-Arena]], [[Hanover]]\n}}}}\n")


class Handball(unittest.TestCase):
    def reporte(self, es, page):
        ecarts = []
        maj.reporte_hand(es, maj.matchs_hand(page, ecarts), "hommes", date(2027, 1, 28), ecarts)
        return ecarts

    def test_score_de_groupe_dans_notre_ordre(self):
        es = [ev("g", "mondial-hand", "France – Japon (Mondial hommes, groupe C)", "2027-01-14", "20:30", "handball")]
        page = "==Preliminary round==\n===Group C===\n" + boite("14 January 2027", "20:30", "JPN", "FRA", "25–33")
        self.assertEqual(self.reporte(es, page), [])
        self.assertEqual((es[0]["status"], es[0]["result"]), ("finished", "33 – 25"))

    def test_quarts_remplacent_la_ligne_provisoire(self):
        provisoire = ev("q", "mondial-hand", "Mondial hommes 2027 — Quarts de finale, horaire à confirmer", "2027-01-27",
                        sport="handball", venue="ZAG Arena, Hanovre")
        debut = "==Final round==\n===Quarterfinals===\n" + boite("27 January 2027", "18:00", "FRA", "DEN")
        es = [dict(provisoire)]
        self.reporte(es, debut + boite("27 January 2027", "20:30", "GER", ""))
        self.assertIn(provisoire, es)  # une affiche manque encore
        self.reporte(es, debut + boite("27 January 2027", "20:30", "GER", "ESP"))
        self.assertEqual([(e["title"], e["time"], e["venue"]) for e in es], [
            ("France – Danemark (Mondial hommes, quart de finale)", "18:00", "ZAG Arena, Hanovre"),
            ("Allemagne – Espagne (Mondial hommes, quart de finale)", "20:30", "ZAG Arena, Hanovre")])

    def test_match_de_groupe_inconnu_signale(self):
        es = []
        page = "==Preliminary round==\n===Group C===\n" + boite("14 January 2027", "20:30", "JPN", "FRA")
        self.assertEqual((len(self.reporte(es, page)), es), (1, []))


def soiree(nom, quand, fini=False):
    return {"id": "600", "name": nom, "competitions": [{
        "date": quand, "status": {"type": {"completed": fini}, "period": 2, "displayClock": "3:10"},
        "details": [{"type": {"text": "Unofficial Winner Submission"}}] if fini else [],
        "competitors": [{"winner": fini and i == 1, "athlete": {"displayName": n}}
                        for i, n in enumerate(nom.split(": ")[-1].split(" vs. "))]}]}


class UFC(unittest.TestCase):
    def test_horaire_puis_resultat(self):
        es = [ev("u", "ufc", "UFC 336 — Jones vs. Smith, horaire à confirmer", "2027-01-23", sport="mma")]
        maj.soirees_ufc(es, [soiree("UFC 336: Jones vs. Smith", "2027-01-24T02:00Z")], [])
        self.assertEqual((es[0]["date"], es[0]["time"]), ("2027-01-24", "03:00"))
        maj.soirees_ufc(es, [soiree("UFC 336: Jones vs. Smith", "2027-01-24T02:00Z", fini=True)], [])
        self.assertEqual((es[0]["status"], es[0]["result"]), ("finished", "Smith bat Jones (soumission, round 2, 3:10)"))

    def test_nouvelle_soiree_et_affiche_changee(self):
        es, ecarts = [], []
        maj.soirees_ufc(es, [soiree("UFC Fight Night: Jones vs. Smith", "2027-02-06T22:00Z")], ecarts)
        self.assertEqual((es[0]["title"], es[0]["date"], es[0]["time"]),
                         ("UFC Fight Night — Jones vs. Smith", "2027-02-06", "23:00"))
        maj.soirees_ufc(es, [soiree("UFC Fight Night: Jones vs. Brown", "2027-02-06T22:00Z")], ecarts)
        self.assertEqual((len(es), es[0]["title"], len(ecarts)), (1, "UFC Fight Night — Jones vs. Brown", 1))

    def test_affiche_inconnue_ignoree(self):
        es = []
        maj.soirees_ufc(es, [soiree("UFC Fight Night: TBA vs. TBA", "2027-02-06T22:00Z"),
                             soiree("UFC Fight Night", "2027-02-06T22:00Z")], [])
        self.assertEqual(es, [])


class ResultatsRapides(unittest.TestCase):
    def test_seulement_ce_qui_vient_de_finir(self):
        es = [ev("a", "top14", "Stade Toulousain – RC Toulon (J14)", "2027-01-02", "14:30"),
              ev("b", "top14", "Racing 92 – LOU Rugby (J14)", "2027-01-02", "21:00"),
              ev("c", "ligue1", "RC Lens – OGC Nice", "2027-01-01", "21:00", sport="football"),
              ev("d", "volley", "x", "2027-01-02")]
        finis = maj.commences(es, datetime(2027, 1, 2, 16, 40))
        self.assertEqual([e["id"] for e in finis], ["a"])
        sources = {"TheSportsDB": None, "Ligue 1": None, "Tennis": None}
        self.assertEqual(list(maj.sources_des(finis, sources)), ["TheSportsDB"])

    def test_score_espn_avant_thesportsdb(self):
        config, cache = {"espn": "x"}, {("x", "202701"): {("Stade Toulousain", "RC Toulon"): [("2027-01-02", "20 – 17")]}}
        matchs = rugby(brut("1", "Stade Toulousain", "RC Toulon", "2027-01-02"))
        maj.complete_scores(config, "rugby", matchs, cache, date(2027, 1, 2))
        self.assertEqual(matchs[0]["score"], "20 – 17")


class Controles(unittest.TestCase):
    def test_panne_signalee_apres_trois_jours(self):
        depuis, alerte = maj.suivi_pannes({}, {"MotoGP": "401"}, date(2027, 1, 1))
        self.assertEqual((depuis, alerte), ({"MotoGP": "2027-01-01"}, False))
        self.assertFalse(maj.suivi_pannes(depuis, {"MotoGP": "401"}, date(2027, 1, 3))[1])
        self.assertTrue(maj.suivi_pannes(depuis, {"MotoGP": "401"}, date(2027, 1, 4))[1])
        self.assertEqual(maj.suivi_pannes(depuis, {}, date(2027, 1, 4)), ({}, False))

    def test_refuse_calendrier_abime(self):
        bon = [ev(str(i), "top14", "x", "2027-01-01") for i in range(30)]
        maj.verifie(bon, bon)
        for mauvais in (bon[:5], bon + bon[:1], [dict(bon[0], time="25:00")] + bon[1:]):
            with self.assertRaises(AssertionError):
                maj.verifie(bon, mauvais)


if __name__ == "__main__":
    unittest.main()
