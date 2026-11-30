"""Adaptador de resultados de temporada para los tres deportes adicionales."""
import json
import os
import re
from urllib.error import URLError
from urllib.request import Request, urlopen

from .data import pair

PACKAGES = {"NBA": ("basketball", "v2"), "ATP250": ("tennis", "v3"), "WTT": ("tabletennis", "v2")}


def summary_row(summary, competition_id):
    event, state = summary["sport_event"], summary["sport_event_status"]
    if event["sport_event_context"]["competition"]["id"] != competition_id:
        raise ValueError("La temporada no corresponde a la competición configurada.")
    sides = {c.get("qualifier"): c for c in event.get("competitors", [])}
    if "home" not in sides or "away" not in sides:
        return None
    home, away = sides["home"], sides["away"]
    states = {"ended": "final", "closed": "final", "not_started": "scheduled", "live": "live",
              "postponed": "postponed", "cancelled": "cancelled"}
    status = states.get(state.get("status"), "incomplete")
    reasons = {"walkover": "walkover", "retired": "retired", "retirement": "retired", "defaulted": "incomplete"}
    for key in ("match_status", "winning_reason"):
        status = reasons.get(state.get(key), status)
    score = [state.get("home_score"), state.get("away_score")]
    parts = [[p.get("home_score"), p.get("away_score")] for p in state.get("period_scores", [])]
    row = dict(id=event["id"], home_id=home["id"], away_id=away["id"], home=home["name"], away=away["name"],
               start=event["start_time"], status=status, score=score if pair(score) else None,
               parts=parts if all(pair(p) for p in parts) else [])
    return row


def season_rows(code, season):
    if code not in PACKAGES or not re.fullmatch(r"sr:season:[0-9]+", str(season)):
        raise ValueError("Indica un deporte y un identificador sr:season válido.")
    key = os.getenv("SPORTRADAR_API_KEY")
    competition_id = os.getenv(f"SPORTRADAR_{code}_ID")
    level = os.getenv("SPORTRADAR_ACCESS", "trial")
    if not key or not competition_id or level not in {"trial", "production"}:
        raise ValueError("Configura el acceso y la competición autorizada de Sportradar.")
    sport, version = PACKAGES[code]
    base = f"https://api.sportradar.com/{sport}/{level}/{version}/en/seasons/{season}/summaries.json"
    result, seen, offset = [], set(), 0
    while True:
        req = Request(f"{base}?start={offset}&limit=100", headers={"x-api-key": key})
        try:
            with urlopen(req, timeout=20) as response:
                batch = json.load(response)["summaries"]
                total = response.headers.get("x-max-results")
        except (URLError, TimeoutError, KeyError, ValueError) as exc:
            raise ValueError("No se pudo obtener la temporada de Sportradar.") from exc
        for item in batch:
            key_id = item["sport_event"]["id"]
            if key_id in seen:
                raise ValueError("Paginación inconsistente del proveedor.")
            seen.add(key_id)
            row = summary_row(item, competition_id)
            if row:
                result.append(row)
        offset += len(batch)
        if not batch or (total and offset >= int(total)) or (not total and len(batch) < 100):
            return result
