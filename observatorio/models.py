from django.db import models
from django.utils import timezone

SPORTS = {"PL": "Premier League", "PD": "La Liga", "BL1": "Bundesliga", "SA": "Serie A",
          "FL1": "Ligue 1", "NBA": "NBA", "ATP250": "ATP 250 · individuales", "WTT": "WTT · individuales"}
FOOTBALL = {"PL", "PD", "BL1", "SA", "FL1"}


class Competition(models.Model):
    code = models.CharField(max_length=12, primary_key=True, choices=SPORTS)
    enabled = models.BooleanField(default=False)
    rights_reference = models.CharField(max_length=300, blank=True)
    tournament = models.CharField(max_length=160, blank=True)

    def __str__(self):
        return self.tournament or SPORTS[self.code]


class Event(models.Model):
    competition = models.ForeignKey(Competition, on_delete=models.PROTECT)
    external_id = models.CharField(max_length=128)
    current = models.JSONField(default=dict)
    disputed = models.BooleanField(default=False)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["competition", "external_id"], name="unique_fixture")]
        permissions = [("read_reports", "Consultar informes de suscripción")]


class Revision(models.Model):
    event = models.ForeignKey(Event, on_delete=models.PROTECT, related_name="revisions")
    source = models.CharField(max_length=32)
    captured = models.DateTimeField()
    recorded = models.DateTimeField(default=timezone.now)
    actor = models.CharField(max_length=150)
    reason = models.TextField(blank=True)
    data = models.JSONField()
    effective = models.JSONField()
    disputed = models.BooleanField()


class Evaluation(models.Model):
    competition = models.ForeignKey(Competition, on_delete=models.PROTECT)
    at = models.DateTimeField(default=timezone.now)
    report = models.JSONField()


class Forecast(models.Model):
    event = models.OneToOneField(Event, on_delete=models.PROTECT)
    issued = models.DateTimeField(default=timezone.now)
    cutoff = models.DateTimeField()
    evaluation = models.ForeignKey(Evaluation, on_delete=models.PROTECT)
    version = models.CharField(max_length=64)
    probabilities = models.JSONField()
    fixture = models.JSONField()
    actor = models.CharField(max_length=150)


class Audit(models.Model):
    at = models.DateTimeField(default=timezone.now)
    actor = models.CharField(max_length=150)
    action = models.CharField(max_length=80)
    detail = models.JSONField()
