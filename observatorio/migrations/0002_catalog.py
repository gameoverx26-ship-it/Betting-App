from django.db import migrations


def seed(apps, schema_editor):
    comp = apps.get_model("observatorio", "Competition")
    for code in ["PL", "PD", "BL1", "SA", "FL1", "NBA", "ATP250", "WTT"]:
        comp.objects.get_or_create(code=code)


class Migration(migrations.Migration):
    dependencies = [("observatorio", "0001_initial")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
