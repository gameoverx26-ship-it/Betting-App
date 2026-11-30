import getpass
import hmac
import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.core.exceptions import ObjectDoesNotExist

from observatorio.sportradar import season_rows
from observatorio.analysis import evaluate, publish
from observatorio.data import activate, football_rows, ingest
from observatorio.ledger import seal
from observatorio.models import Event, SPORTS


class Command(BaseCommand):
    help = "Importación, conciliación, evaluación y auditoría del observatorio."

    def add_arguments(self, parser):
        subs = parser.add_subparsers(dest="operation", required=True)
        for name in ("import", "football", "sportradar", "activate", "evaluate", "publish"):
            sub = subs.add_parser(name)
            sub.add_argument("code", choices=SPORTS)
            if name == "import":
                sub.add_argument("source", choices=["football-data", "official", "licensed", "correction"])
                sub.add_argument("file", type=Path)
                sub.add_argument("--reason", default="")
            if name == "sportradar":
                sub.add_argument("season")
            if name == "football":
                sub.add_argument("season", type=int)
            if name == "activate":
                sub.add_argument("manifest", type=Path)
            if name == "publish":
                sub.add_argument("external_id")
        subs.add_parser("seal").add_argument("day")
        subs.add_parser("verify").add_argument("file", type=Path)

    def handle(self, *args, **o):
        actor = "cli/" + getpass.getuser()
        op, code = o["operation"], o.get("code")
        try:
            if op == "import":
                result = ingest(code, o["source"], json.loads(o["file"].read_text()), actor, o["reason"])
            elif op == "football":
                result = ingest(code, "football-data", football_rows(code, o["season"]), actor)
            elif op == "sportradar":
                result = ingest(code, "licensed", season_rows(code, o["season"]), actor)
            elif op == "activate":
                manifest = json.loads(o["manifest"].read_text())
                activate(code, manifest["start"], manifest["official_ids"], manifest["reference"], actor)
                result = "Competición habilitada"
            elif op == "evaluate":
                result = evaluate(code)
            elif op == "publish":
                result = publish(Event.objects.get(competition_id=code, external_id=o["external_id"]).pk, actor).pk
            elif op == "seal":
                result = seal(o["day"])
            else:
                saved = json.loads(o["file"].read_text())
                computed = seal(saved["day"])
                if not hmac.compare_digest(json.dumps(saved, sort_keys=True), json.dumps(computed, sort_keys=True)):
                    raise ValueError("La firma o el contenido no coincide.")
                result = "Integridad verificada"
        except (KeyError, ValueError, TypeError, OSError, ObjectDoesNotExist) as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(json.dumps(result, ensure_ascii=False))
