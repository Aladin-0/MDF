from django.core.management.base import BaseCommand

from apps.core.models import Outlet
from apps.reports.gst_snapshot_service import ensure_gst_snapshots


class Command(BaseCommand):
    help = ('Add the GST snapshot of every finished document that has none (sales, returns, purchases, purchase '
            'returns), all dates, all outlets. Existing rows are not changed: see rebuild_gst_snapshots.')

    def handle(self, *args, **options):
        failed = 0
        for outlet in Outlet.objects.all():
            failures = ensure_gst_snapshots(outlet)
            failed += len(failures)
            for kind, document_id, error in failures:
                self.stderr.write(f"{outlet.name}: {kind} {document_id}: {error}")
        self.stdout.write(self.style.SUCCESS(f"Done. Documents that could not be added: {failed}"))
