from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from claims.importer import Rejected, import_csv
from claims.synthetic import generate


class Command(BaseCommand):
    help = "Import a strictly synthetic 2025 CSV, or generate the reference cohort"

    def add_arguments(self, parser):
        parser.add_argument("--csv", type=Path)

    def handle(self, *args, **options):
        source = options["csv"]
        try:
            with source.open(newline="", encoding="utf-8") if source else generate() as batch:
                total = import_csv(batch)
        except Rejected as error:
            raise CommandError(str(error)) from error
        self.stdout.write(f"Imported {total:,} synthetic claims")
