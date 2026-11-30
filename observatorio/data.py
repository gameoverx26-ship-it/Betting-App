import json
import os
from datetime import datetime, timedelta, timezone as utc
from urllib.error import URLError
from urllib.request import Request, urlopen

from django.db import transaction
from django.utils import timezone

from .models import Audit, Competition, Event, FOOTBALL, Revision, SPORTS

SOURCES = {"official", "football-data", "licensed", "correction"}
STATUSES = {"scheduled", "live", "postponed", "cancelled", "final", "retired", "walkover", "incomplete"}


def instant(value):
    dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise ValueError("La fecha requiere zona horaria.")
    return dt.astimezone(utc.utc)


def pair(value):
    return isinstance(value, list) and len(value) == 2 and all(type(x) is int and x >= 0 for x in value)


def outcome(data):
    if data["status"] != "final" or not pair(data["score"]):
        return None
    a, b = data["score"]
    return "home" if a > b else "away" if b > a else "draw"


def normalize(row, code):
    d = {k: row[k] for k in ("home_id", "away_id", "home", "away", "start", "status")}
    if not all(isinstance(d[k], str) and d[k].strip() for k in ("home_id", "away_id", "home", "away")):
        raise ValueError("Se requieren nombres e identificadores.")
    if d["home_id"] == d["away_id"] or d["status"] not in STATUSES:
        raise ValueError("Identidad o estado inválido.")
    d["start"] = instant(d["start"]).isoformat()
    d["score"] = row.get("score")
    d["parts"] = row.get("parts", [])
    if d["score"] is not None and not pair(d["score"]):
        raise ValueError("Marcador inválido.")
    if not isinstance(d["parts"], list) or not all(pair(p) for p in d["parts"]):
        raise ValueError("Parciales inválidos.")
    if d["status"] == "final" and d["score"] is None:
        d["status"] = "incomplete"
    if d["status"] == "final" and code not in FOOTBALL and outcome(d) == "draw":
        raise ValueError("Resultado final empatado.")
    if code == "NBA" and d["status"] == "final" and d["parts"]:
        if len(d["parts"]) < 4 or list(map(sum, zip(*d["parts"]))) != d["score"]:
            raise ValueError("Los periodos deben sumar el resultado final.")
    if code in {"WTT", "ATP250"} and d["status"] == "final" and d["parts"]:
        wins = sum(a > b for a, b in d["parts"])
        if any(a == b for a, b in d["parts"]) or d["score"] != [wins, len(d["parts"]) - wins]:
            raise ValueError("El marcador debe coincidir con los parciales ganados.")
    if row.get("ended"):
        d["ended"] = instant(row["ended"]).isoformat()
        if instant(d["ended"]) < instant(d["start"]):
            raise ValueError("Fin anterior al inicio.")
    return d


@transaction.atomic
def ingest(code, source, rows, actor, reason=""):
    if code not in SPORTS or source not in SOURCES or not isinstance(rows, list):
        raise ValueError("Competición, fuente o lista inválida.")
    if source == "correction" and not reason.strip():
        raise ValueError("Indica la evidencia y el motivo de la corrección.")
    comp, _ = Competition.objects.get_or_create(code=code)
    Competition.objects.select_for_update().get(pk=comp.pk)
    changed = 0
    for row in rows:
        key = row["id"]
        if not isinstance(key, str) or not 0 < len(key.strip()) <= 128:
            raise ValueError("ID canónico inválido.")
        captured = instant(row["captured"]) if row.get("captured") else timezone.now()
        data = normalize(row, code)
        if captured > timezone.now() or (outcome(data) and captured < instant(data.get("ended", data["start"]))):
            raise ValueError("Hora de captura incompatible con el resultado.")
        event, _ = Event.objects.get_or_create(competition=comp, external_id=key)
        latest = {}
        for rev in event.revisions.order_by("id"):
            latest[rev.source] = rev
        old = latest.get(source)
        if old and captured < old.captured:
            raise ValueError("Captura fuera de orden para la fuente.")
        if old and old.data == data and (source != "correction" or (not event.disputed and event.current == data)):
            continue
        effective = data.copy()
        disputed = False
        for name, rev in latest.items():
            if name in (source, "correction") or source == "correction":
                continue
            if {data["status"], rev.data["status"]} & {"retired", "walkover", "cancelled"} and (
                outcome(data) or outcome(rev.data)
            ):
                disputed = True
            if outcome(data) and outcome(rev.data):
                disputed |= (data["home_id"], data["away_id"], outcome(data)) != (
                    rev.data["home_id"], rev.data["away_id"], outcome(rev.data))
            if name == "official" and outcome(rev.data):
                effective = rev.data.copy()
        event.current, event.disputed = effective, disputed
        event.save(update_fields=["current", "disputed"])
        Revision.objects.create(event=event, source=source, actor=actor, captured=captured, data=data,
                                reason=reason, effective=effective, disputed=disputed)
        changed += 1
    Audit.objects.create(actor=actor, action="import", detail={"competition": code, "source": source, "changed": changed})
    return changed


def football_rows(code, season):
    if code not in FOOTBALL or not 1900 <= int(season) <= 2200:
        raise ValueError("Liga o temporada inválida.")
    token = os.getenv("FOOTBALL_DATA_TOKEN")
    if not token:
        raise ValueError("Falta FOOTBALL_DATA_TOKEN.")
    req = Request(f"https://api.football-data.org/v4/competitions/{code}/matches?season={int(season)}",
                  headers={"X-Auth-Token": token})
    try:
        with urlopen(req, timeout=20) as response:
            matches = json.load(response)["matches"]
    except (URLError, TimeoutError, KeyError, ValueError) as exc:
        raise ValueError("No se pudo obtener el calendario del proveedor.") from exc
    rows = []
    states = {"FINISHED": "final", "TIMED": "scheduled", "SCHEDULED": "scheduled", "IN_PLAY": "live",
              "PAUSED": "live", "POSTPONED": "postponed", "CANCELLED": "cancelled"}
    for m in matches:
        home, away = m["homeTeam"], m["awayTeam"]
        if home["id"] is None or away["id"] is None:
            continue
        score = m["score"]
        field = "fullTime" if score.get("duration") == "REGULAR" else "regularTime"
        ft = score.get(field) or {}
        points = [ft.get("home"), ft.get("away")]
        rows.append(dict(id=str(m["id"]), home_id=str(home["id"]), away_id=str(away["id"]), home=home["name"],
                         away=away["name"], start=m["utcDate"], status=states.get(m["status"], "incomplete"),
                         score=points if pair(points) else None))
    return rows


@transaction.atomic
def activate(code, start, official_ids, reference, actor):
    comp = Competition.objects.select_for_update().get(pk=code)
    start = instant(start)
    end = start + timedelta(weeks=4)
    if end > timezone.now() or not reference.strip() or not comp.rights_reference.strip():
        raise ValueError("Se requieren cuatro semanas transcurridas y referencias de calendario y licencia.")
    if code != "PL" and not Competition.objects.filter(pk="PL", enabled=True).exists():
        raise ValueError("Valida primero el piloto Premier League.")
    if code in {"WTT", "ATP250"} and not comp.tournament.strip():
        raise ValueError("Identifica el torneo individual autorizado.")
    if not isinstance(official_ids, list) or not official_ids or len(official_ids) != len(set(official_ids)):
        raise ValueError("Se requiere el listado completo de IDs oficiales finalizados.")
    weeks, timely, found = set(), 0, set()
    for event in comp.event_set.prefetch_related("revisions"):
        revisions = list(event.revisions.all())
        official = max((r for r in revisions if r.source == "official"), key=lambda r: r.id, default=None)
        if not official or not outcome(official.data):
            continue
        kickoff = instant(official.data["start"])
        if not start <= kickoff < end:
            continue
        found.add(event.external_id)
        weeks.add((kickoff - start).days // 7)
        if event.disputed or outcome(event.current) != outcome(official.data) or "ended" not in official.data:
            raise ValueError("Resultado oficial pendiente de conciliación.")
        finish = instant(official.data["ended"])
        timely += any(r.source in {"licensed", "football-data"} and outcome(r.data) == outcome(official.data)
                      and finish <= r.captured <= finish + timedelta(days=1) for r in revisions)
    if found != set(official_ids) or len(weeks) != 4 or timely * 100 < 99 * len(found):
        raise ValueError("La conciliación no alcanza la cobertura exigida.")
    comp.enabled = True
    comp.save(update_fields=["enabled"])
    Audit.objects.create(actor=actor, action="activate", detail=dict(code=code, start=start.isoformat(),
                         reference=reference, official_ids=official_ids, timely=timely))
