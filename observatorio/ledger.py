import hashlib
import hmac
import json
import os
from datetime import date, timedelta

from django.contrib.admin.models import LogEntry
from django.core.serializers.json import DjangoJSONEncoder
from django.utils import timezone

from .models import Audit, Evaluation, Forecast, Revision


def seal(day):
    day = date.fromisoformat(day)
    if day >= timezone.now().date():
        raise ValueError("El resumen requiere un día UTC ya finalizado.")
    key = os.getenv("AUDIT_SIGNING_KEY", "")
    if len(key) < 32:
        raise ValueError("Configura AUDIT_SIGNING_KEY independiente de APP_SECRET.")
    digest = hashlib.sha256()
    counts = {}
    for model, field in ((Audit, "at"), (Revision, "recorded"), (Evaluation, "at"),
                         (Forecast, "issued"), (LogEntry, "action_time")):
        records = model.objects.filter(**{field + "__date": day}).order_by("pk").values()
        counts[model.__name__] = 0
        for r in records.iterator():
            entry = json.dumps([model.__name__, r], sort_keys=True, cls=DjangoJSONEncoder, separators=(",", ":"))
            digest.update(entry.encode() + b"\n")
            counts[model.__name__] += 1
    result = dict(day=day.isoformat(), counts=counts, sha256=digest.hexdigest())
    result["hmac_sha256"] = hmac.digest(key.encode(), json.dumps(result, sort_keys=True).encode(), "sha256").hex()
    return result
