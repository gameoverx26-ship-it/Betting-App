from collections import defaultdict
from django import forms
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ObjectDoesNotExist
from django.http import JsonResponse
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.cache import never_cache

from .sportradar import season_rows
from .analysis import evaluate, metrics, publish
from .data import activate, football_rows, ingest, instant, outcome
from .models import Competition, Event, Forecast, Revision, SPORTS


def public_data(request):
    fixtures = list(Event.objects.filter(competition__enabled=True))
    finished = defaultdict(int)
    samples = defaultdict(list)
    history = []
    for e in fixtures:
        if not e.disputed and outcome(e.current):
            finished[e.competition_id] += 1
    for f in Forecast.objects.select_related("event").order_by("-issued", "-pk"):
        e = f.event
        valid = not e.disputed and f.issued < instant(e.current["start"]) and all(
            f.fixture[k] == e.current[k] for k in ("home_id", "away_id"))
        result = outcome(e.current) if valid else None
        if result:
            samples[e.competition_id].append((f.probabilities, result))
        history.append(dict(competición=e.competition_id, local=f.fixture["home"], visitante=f.fixture["away"],
                            inicio=f.fixture["start"], emisión=f.issued, corte=f.cutoff, modelo=f.version,
                            probabilidades=f.probabilities, resultado=result))
    corrections = []
    last = {}
    for r in Revision.objects.filter(event__competition__enabled=True).select_related("event").order_by("id"):
        previous = last.get(r.event_id)
        current = r.effective
        last[r.event_id] = (current, r.disputed)
        if previous and (r.source == "correction" or previous[1] != r.disputed or
                         previous[0]["start"] != current["start"] or
                         (outcome(previous[0]) and previous[0] != current)):
            corrections.append(dict(partido=r.event.external_id, competición=r.event.competition_id,
                                    encuentro=f'{current["home"]} · {current["away"]}', fecha=r.recorded,
                                    anterior=None if previous[1] else previous[0], actualizado=None if r.disputed else current,
                                    pendiente=r.disputed))
    stats = {c.code: dict(metrics(samples[c.code]), finalizados=finished[c.code],
                         cobertura=len(samples[c.code])/finished[c.code] if finished[c.code] else None)
             for c in Competition.objects.filter(enabled=True)}
    return JsonResponse(dict(historial=history, correcciones=corrections[::-1], métricas=stats))


def team_form(history, participant, before):
    games = [d for d in history if d["start"] < before and participant in (d["home_id"], d["away_id"])]
    recent = games[-5:]
    scored, allowed, form = [], [], []
    for d in recent:
        side = 0 if participant == d["home_id"] else 1
        own, other = d["score"][side], d["score"][1-side]
        scored.append(own)
        allowed.append(other)
        form.append("V" if own > other else "E" if own == other else "D")
    return dict(muestra=len(recent), forma=form, anotación_a_favor=scored, anotación_en_contra=allowed)


@login_required
@never_cache
def panel(request):
    if not request.user.has_perm("observatorio.read_reports"):
        raise PermissionDenied
    if request.path == "/panel/":
        return render(request, "dashboard.html", {"subscriber": True})
    by_code = {}
    for comp in Competition.objects.filter(enabled=True):
        items = sorted(comp.event_set.all(), key=lambda e: e.current["start"])
        settled = [e.current for e in items if not e.disputed and outcome(e.current)]
        reports = []
        for e in items:
            d = e.current
            item = {k: d[k] for k in ("start", "home", "away")}
            if e.disputed:
                item["estado"] = "En revisión"
            elif outcome(d):
                item.update(estado="Finalizado", marcador=d["score"], parciales=d["parts"])
            else:
                item["estado"] = d["status"]
                if d["status"] == "scheduled" and instant(d["start"]) > timezone.now():
                    item["previa"] = {label: team_form(settled, d[key], d["start"])
                                      for label, key in (("local", "home_id"), ("visitante", "away_id"))}
            reports.append(item)
        by_code[comp.code] = dict(nombre=str(comp), calendario=reports, finalizados=len(settled),
                                  victorias_locales=sum(outcome(d) == "home" for d in settled),
                                  empates=sum(outcome(d) == "draw" for d in settled))
    return JsonResponse({"competiciones": by_code})


class Operation(forms.Form):
    action = forms.ChoiceField(label="Operación", choices=[(x, x) for x in
        ("import", "football", "sportradar", "correction", "activate", "evaluate", "publish")])
    code = forms.ChoiceField(label="Competición", choices=SPORTS.items())
    payload = forms.JSONField(label="Parámetros JSON", initial=dict, required=False)


@login_required
def operations(request):
    if not request.user.is_active or not request.user.is_superuser:
        raise PermissionDenied
    form = Operation(request.POST or None)
    result = None
    if request.method == "POST" and form.is_valid():
        actor = request.user.get_username()
        code, action, p = (form.cleaned_data[k] for k in ("code", "action", "payload"))
        p = p or {}
        try:
            if not isinstance(p, dict):
                raise ValueError("Se requiere un objeto JSON.")
            if action in {"import", "correction"}:
                result = ingest(code, "correction" if action == "correction" else p["source"],
                                p["rows"], actor, p.get("reason", ""))
            elif action == "football":
                result = ingest(code, "football-data", football_rows(code, p["season"]), actor)
            elif action == "sportradar":
                result = ingest(code, "licensed", season_rows(code, p["season"]), actor)
            elif action == "evaluate":
                result = evaluate(code)
            elif action == "activate":
                activate(code, p["start"], p["official_ids"], p["reference"], actor)
                result = "Competición habilitada"
            else:
                event = Event.objects.get(competition_id=code, external_id=p["id"])
                result = publish(event.pk, actor).pk
        except (ValueError, KeyError, TypeError, ObjectDoesNotExist) as exc:
            form.add_error(None, str(exc))
    return render(request, "operations.html", {"form": form, "result": result})


def home(request):
    return render(request, "dashboard.html", {"price": settings.SUBSCRIPTION_PRICE})
