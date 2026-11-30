import os
import sqlite3
import subprocess
import tempfile
from pathlib import Path
from django.core.management.base import BaseCommand, CommandError
from django.db import connection


class Command(BaseCommand):
    help = "Crea una copia consistente en un archivo nuevo con permisos privados."

    def add_arguments(self, parser):
        parser.add_argument("file", type=Path)

    def handle(self, *args, **options):
        target = options["file"]
        try:
            with tempfile.NamedTemporaryFile(dir=target.parent) as tmp:
                if connection.vendor == "postgresql":
                    subprocess.run(["pg_dump", "--format=custom", "--file", tmp.name], check=True)
                else:
                    connection.ensure_connection()
                    copy = sqlite3.connect(tmp.name)
                    try:
                        connection.connection.backup(copy)
                        if copy.execute("PRAGMA integrity_check").fetchone() != ("ok",):
                            raise CommandError("Falló la comprobación de integridad.")
                    finally:
                        copy.close()
                os.link(tmp.name, target)
        except (OSError, subprocess.CalledProcessError) as exc:
            raise CommandError(str(exc)) from exc
