import math
from collections import Counter, defaultdict
from statistics import fmean

from django.db import transaction
from django.utils import timezone

from .data import instant, outcome
from .models import Competition, Evaluation, Event, FOOTBALL, Forecast, Revision

VERSION = "sports-v1"
MIN_EVENTS = 100


def probabilities(history, fixture, football, strength):
    labels = ("home", "draw", "away") if football else ("home", "away")
    counts = Counter(outcome(d) for d in history)
    baseline = {k: (counts[k] + 1) / (len(history) + len(labels)) for k in labels}
    h, a = fixture["home_id"], fixture["away_id"]
    if football:
        means = []
        for side, opponent, i in ((h, a, 0), (a, h, 1)):
            role, other = ("home_id", "away_id") if i == 0 else ("away_id", "home_id")
            avg = (sum(d["score"][i] for d in history) + 1.3) / (len(history) + 1)
            samples = [d["score"][i] for d in history if d[role] == side or d[other] == opponent]
            means.append((sum(samples) + strength * avg) / (len(samples) + strength))
        mass = [[math.exp(-mu) * mu**n / math.factorial(n) for n in range(20)] for mu in means]
        values = Counter()
        for i, x in enumerate(mass[0]):
            for j, y in enumerate(mass[1]):
                values["home" if i > j else "draw" if i == j else "away"] += x * y
        total = sum(values.values())
        model = {k: values[k] / total for k in labels}
    else:
        ratings = defaultdict(float)
        def expectation(x, y):
            return 1 / (1 + 10 ** ((ratings[y] - ratings[x]) / 400))
        for d in history:
            x, y = d["home_id"], d["away_id"]
            shift = strength * ((outcome(d) == "home") - expectation(x, y))
            ratings[x] += shift
            ratings[y] -= shift
        p = expectation(h, a)
        model = {"home": p, "away": 1-p}
    return baseline, model


def metrics(samples):
    if not samples:
        return {"n": 0}
    losses, errors, hits = [], [], []
    bins = defaultdict(list)
    for probs, actual in samples:
        losses.append(-math.log(max(probs[actual], 1e-15)))
        errors.append(sum((p - (k == actual))**2 for k, p in probs.items()))
        choice = max(probs, key=probs.get)
        hits.append(choice == actual)
        for k, p in probs.items():
            bins[min(9, int(10*p))].append((p, k == actual))
    return dict(n=len(samples), log_loss=fmean(losses), brier=fmean(errors), accuracy=fmean(hits),
                calibration=[dict(bin=k, n=len(v), predicted=fmean(p for p, _ in v),
                                  observed=fmean(y for _, y in v)) for k, v in sorted(bins.items())])


def history_at(revisions, cutoff):
    states = {}
    for r in revisions:
        if r.recorded < cutoff:
            states[r.event_id] = r
    return sorted((r.effective for r in states.values() if not r.disputed and outcome(r.effective)
                   and instant(r.effective["start"]) < cutoff), key=lambda d: d["start"])


def evaluate(code):
    comp = Competition.objects.get(pk=code)
    revisions = list(Revision.objects.filter(event__competition=comp).order_by("recorded", "pk"))
    finished = sorted((e.current for e in comp.event_set.filter(disputed=False) if outcome(e.current)),
                      key=lambda d: d["start"])
    # Keep simultaneous fixtures on the same side of both boundaries.
    n = len(finished)
    report = {"approved": False, "total": n, "version": VERSION}
    if n >= MIN_EVENTS:
        val_start, test_start = (finished[int(n*f)]["start"] for f in (.6, .8))
        football = code in FOOTBALL
        def sample(block):
            result = []
            for fixture in block:
                history = history_at(revisions, instant(fixture["start"]))
                if len(history) >= 20:
                    result.append((history, fixture))
            return result
        val = sample(d for d in finished if val_start <= d["start"] < test_start)
        test = sample(d for d in finished if d["start"] >= test_start)
        if len(val) >= 10 and len(test) >= 10:
            def scores(block, strength, index):
                return metrics([(probabilities(h, f, football, strength)[index], outcome(f)) for h, f in block])
            options = (4, 12) if football else (16, 32)
            strength = min(options, key=lambda s: scores(val, s, 1)["log_loss"])
            baseline, candidate = (scores(test, strength, i) for i in (0, 1))
            report.update(strength=strength, validation=scores(val, strength, 1), baseline=baseline,
                          test=candidate, test_start=test_start, validation_start=val_start,
                          approved=candidate["log_loss"] < baseline["log_loss"] and candidate["brier"] <= baseline["brier"])
    Evaluation.objects.create(competition=comp, report=report)
    return report


@transaction.atomic
def publish(event_id, actor):
    event = Event.objects.select_for_update().select_related("competition").get(pk=event_id)
    cutoff = timezone.now()
    ev = Evaluation.objects.filter(competition=event.competition).order_by("-pk").first()
    if not event.competition.enabled or not ev or not ev.report["approved"] or ev.report["version"] != VERSION:
        raise ValueError("Publicación pendiente de validación de datos y modelo.")
    if event.disputed or event.current["status"] != "scheduled" or instant(event.current["start"]) <= cutoff:
        raise ValueError("Solo se publican encuentros programados antes del inicio.")
    if Forecast.objects.filter(event=event).exists():
        raise ValueError("El encuentro ya tiene pronóstico publicado.")
    history = history_at(Revision.objects.filter(event__competition=event.competition).order_by("recorded", "pk"), cutoff)
    _, probs = probabilities(history, event.current, event.competition_id in FOOTBALL, ev.report["strength"])
    issued = timezone.now()
    if issued >= instant(event.current["start"]):
        raise ValueError("El partido ya comenzó.")
    return Forecast.objects.create(event=event, evaluation=ev, fixture=event.current, issued=issued, cutoff=cutoff,
                                  actor=actor, version=VERSION, probabilities=probs)
