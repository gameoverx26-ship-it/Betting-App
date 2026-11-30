import json
from datetime import timedelta
from unittest.mock import patch
from urllib.error import URLError

from django.contrib.auth.models import Permission, User
from django.test import TestCase
from django.utils import timezone

from .analysis import VERSION, evaluate, metrics, publish
from .data import activate, football_rows, ingest, normalize
from .ledger import seal
from .models import Audit, Competition, Evaluation, Event, Revision
from .sportradar import summary_row


class PlatformTests(TestCase):
    def setUp(self):
        self.start = (timezone.now() - timedelta(days=60)).replace(microsecond=0)
        self.row = dict(id="1", home="United", away="United", home_id="a", away_id="b",
                        start=self.start.isoformat(), ended=(self.start+timedelta(hours=2)).isoformat(),
                        score=[0, 0], status="final")

    def put(self, row=None, source="licensed", reason=""):
        return ingest("PL", source, [row or self.row], "analista", reason)

    def test_idempotency_identity_and_revision(self):
        self.assertEqual(self.put(), 1)
        self.assertEqual(self.put(), 0)
        self.put(dict(self.row, start=(self.start-timedelta(hours=2)).isoformat()))
        self.assertEqual(Event.objects.count(), 1)
        self.assertEqual(Revision.objects.count(), 2)
        self.assertEqual(Event.objects.get().current["score"], [0, 0])
        self.assertEqual(normalize(dict(self.row, score=None), "PL")["status"], "incomplete")

    def test_batch_rollback(self):
        with self.assertRaises(ValueError):
            ingest("PL", "official", [self.row, dict(self.row, score=[-1, 0])], "analista")
        self.assertFalse(Event.objects.exists())

    def test_sports(self):
        nba = dict(self.row, score=[101, 100], parts=[[25, 25]]*4 + [[1, 0]])
        self.assertEqual(len(normalize(nba, "NBA")["parts"]), 5)
        for code in ("ATP250", "WTT"):
            for status in ("retired", "walkover", "postponed"):
                self.assertEqual(normalize(dict(self.row, score=None, status=status), code)["status"], status)
            self.assertEqual(normalize(dict(self.row, score=[2, 0], parts=[[6, 4], [6, 3]]), code)["score"], [2, 0])

    def test_reconciliation_threshold_and_pilot(self):
        comp = Competition.objects.get(pk="PL")
        comp.rights_reference = "piloto autorizado"
        comp.save()
        ids = []
        for i in range(4):
            start = self.start + timedelta(weeks=i)
            finish = start + timedelta(hours=2)
            r = dict(self.row, id=str(i), start=start.isoformat(), ended=finish.isoformat(),
                     captured=(finish+timedelta(hours=1)).isoformat())
            self.put(r)
            self.put(r, "official")
            ids.append(str(i))
        with self.assertRaises(ValueError):
            activate("PL", self.start, ids+["missing"], "organizador", "ana")
        activate("PL", self.start, ids, "organizador", "ana")
        self.assertTrue(Competition.objects.get(pk="PL").enabled)
        self.put(dict(r, score=[1, 0], captured=timezone.now().isoformat()))
        self.assertTrue(Event.objects.get(external_id="3").disputed)
        self.put(r, "correction", "Acta confirmada")
        self.assertFalse(Event.objects.get(external_id="3").disputed)

    def test_roles_and_pages(self):
        self.assertEqual(self.client.get("/").status_code, 200)
        self.assertEqual(self.client.get("/api/public/").json()["historial"], [])
        self.assertEqual(self.client.get("/api/reports/").status_code, 302)
        user = User.objects.create_user("lector")
        self.client.force_login(user)
        self.assertEqual(self.client.get("/panel/").status_code, 403)
        user.user_permissions.add(Permission.objects.get(codename="read_reports"))
        self.assertEqual(self.client.get("/api/reports/").status_code, 200)
        self.assertEqual(self.client.post("/operations/", {}).status_code, 403)
        admin = User.objects.create_superuser("director", password="demo-credentials-for-tests")
        self.client.force_login(admin)
        self.assertContains(self.client.get("/admin/"), "Importaciones y publicación")
        resp = self.client.post("/operations/", {"action":"import","code":"PL",
                                "payload":json.dumps(dict(source="official", rows=[self.row]))})
        self.assertContains(resp, "Resultado")
        self.assertEqual(Revision.objects.get().actor, "director")

    def test_publication_and_all_results(self):
        comp = Competition.objects.get(pk="PL")
        self.assertFalse(evaluate("PL")["approved"])
        comp.enabled = True
        comp.save()
        future = dict(self.row, start=(timezone.now()+timedelta(days=1)).isoformat(),
                      status="scheduled", score=None)
        future.pop("ended")
        self.put(future)
        event = Event.objects.get()
        with self.assertRaises(ValueError):
            publish(event.pk, "ana")
        Evaluation.objects.create(competition=comp, report=dict(approved=True, strength=4, version=VERSION))
        f = publish(event.pk, "ana")
        self.assertAlmostEqual(sum(f.probabilities.values()), 1)
        with self.assertRaises(ValueError):
            publish(event.pk, "ana")
        history = self.client.get("/api/public/").json()["historial"]
        self.assertEqual(len(history), 1)
        self.assertIsNone(history[0]["resultado"])
        self.assertEqual(metrics([({"home":.8,"away":.2}, "away")])["accuracy"], 0)

    @patch.dict("os.environ", {"FOOTBALL_DATA_TOKEN": "local-test"})
    @patch("observatorio.data.urlopen", side_effect=URLError("offline"))
    def test_provider_outage(self, mock):
        with self.assertRaisesRegex(ValueError, "proveedor"):
            football_rows("PL", 2024)
        self.assertFalse(Event.objects.exists())

    @patch.dict("os.environ", {"AUDIT_SIGNING_KEY": "synthetic-test-key-for-audit-only"})
    def test_seal_detects_edits(self):
        record = Audit.objects.create(actor="ana", action="import", detail={}, at=self.start)
        day = self.start.date().isoformat()
        original = seal(day)
        record.detail = {"changed":True}
        record.save()
        self.assertNotEqual(seal(day), original)

    def test_chronological_evaluation(self):
        for i in range(105):
            start = self.start + timedelta(hours=3*i)
            finish = start + timedelta(hours=2)
            row = dict(self.row, id=str(i), score=[2, 0] if i%3 else [1, 1], start=start.isoformat(),
                       ended=finish.isoformat(), captured=finish.isoformat())
            self.put(row)
            Revision.objects.filter(event__external_id=str(i)).update(recorded=finish)
        report = evaluate("PL")
        self.assertEqual(report["test"]["n"], 21)
        self.assertLess(report["validation_start"], report["test_start"])
        Revision.objects.update(recorded=timezone.now())
        self.assertFalse(evaluate("PL")["approved"])


    def test_summary_adapter(self):
        event = dict(id="sr:sport_event:1", start_time=self.start.isoformat(),
                     sport_event_context={"competition": {"id": "tournament-1"}},
                     competitors=[{"qualifier": q, "id": q, "name": q} for q in ("away", "home")])
        state = dict(status="closed", home_score=2, away_score=0,
                     period_scores=[dict(home_score=6, away_score=2), dict(home_score=6, away_score=4)])
        summary = dict(sport_event=event, sport_event_status=state)
        row = summary_row(summary, "tournament-1")
        self.assertEqual(normalize(row, "ATP250")["parts"][0], [6, 2])
        with self.assertRaises(ValueError):
            summary_row(summary, "otra")
        state["winning_reason"] = "retirement"
        self.assertEqual(summary_row(summary, "tournament-1")["status"], "retired")

    def test_scores_are_withheld_in_dispute(self):
        Competition.objects.filter(pk="PL").update(enabled=True)
        self.put()
        self.put(dict(self.row, score=[2, 0]), "official")
        user = User.objects.create_superuser("editor")
        self.client.force_login(user)
        data = self.client.get("/api/reports/").json()["competiciones"]["PL"]
        self.assertEqual(data["finalizados"], 0)
        self.assertNotIn("marcador", data["calendario"][0])
        self.assertIsNone(self.client.get("/api/public/").json()["correcciones"][0]["actualizado"])
