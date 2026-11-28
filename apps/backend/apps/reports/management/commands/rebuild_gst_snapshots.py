"""
Recalculate stored GST snapshots from the documents. READ-ONLY unless --apply is given.

Reports add missing rows by themselves, but leave existing ones alone: rows written by older code (cancelled or edited
bills, wrong tax type, missing HSN) keep their old figures until this is applied. It CHANGES the figures of the months
it touches, so compare them with the returns already filed first.

    python manage.py rebuild_gst_snapshots --from 2026-10-01 --to 2026-10-31            # show what would change
    python manage.py rebuild_gst_snapshots --from 2026-10-01 --to 2026-10-31 --apply
"""
from collections import defaultdict
from datetime import date

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.core.models import Outlet
from apps.reports.gst_snapshot_service import lock_outlet_snapshots, source_documents
from apps.reports.models import GSTTransactionSnapshot


def _figures(payload):
    rows = (payload or {}).get('items_by_rate', {}).values()
    taxable = sum(float(r.get('taxable_amount', 0)) for r in rows)
    tax = sum(float(r.get(k, 0)) for r in (payload or {}).get('items_by_rate', {}).values()
              for k in ('igst', 'cgst', 'sgst', 'cess'))
    return round(taxable, 2), round(tax, 2)


def _same(old, new):
    return old.period == new.period and old.document_number == new.document_number and old.snapshot_json == new.snapshot_json


class _Undo(Exception):
    pass


class Command(BaseCommand):
    help = 'Compare (and with --apply, rewrite) GST snapshots against the documents they were made from.'

    def add_arguments(self, parser):
        parser.add_argument('--outlet', help='Outlet id (default: every outlet)')
        parser.add_argument('--from', dest='start', required=True, help='YYYY-MM-DD')
        parser.add_argument('--to', dest='end', required=True, help='YYYY-MM-DD')
        parser.add_argument('--apply', action='store_true', help='Write the changes (default is a dry run)')

    def handle(self, *args, **options):
        try:
            start, end = date.fromisoformat(options['start']), date.fromisoformat(options['end'])
        except ValueError as e:
            raise CommandError(f'Dates must be YYYY-MM-DD: {e}')
        outlets = Outlet.objects.filter(id=options['outlet']) if options['outlet'] else Outlet.objects.all()
        for outlet in outlets:
            self._outlet(outlet, start, end, options['apply'])

    def _outlet(self, outlet, start, end, apply):
        counts = defaultdict(int)
        before = defaultdict(lambda: [0.0, 0.0])
        after = defaultdict(lambda: [0.0, 0.0])

        def tally(book, kind, row):
            taxable, tax = _figures(row.snapshot_json)
            book[(row.period, kind)][0] += taxable
            book[(row.period, kind)][1] += tax

        try:
            with transaction.atomic():
                lock_outlet_snapshots(outlet)
                ranged = source_documents(outlet, start, end)
                eligible = source_documents(outlet)
                for (kind, documents, build), (_, all_documents, _) in zip(ranged, eligible):
                    stored = GSTTransactionSnapshot.objects.filter(outlet=outlet, transaction_type=kind)
                    # rows whose document is cancelled, no longer posted, or gone
                    orphans = stored.filter(document_date__gte=start, document_date__lte=end).exclude(
                        document_id__in=all_documents.values('id'))
                    for row in orphans:
                        tally(before, kind, row)
                        counts['removed'] += 1
                        self.stdout.write(f'  remove  {kind:16} {row.document_number} ({row.period})')
                    orphans.delete()

                    for document in documents:
                        old = list(stored.filter(document_id=document.id))
                        for row in old:
                            tally(before, kind, row)
                        new = build(document)            # replaces every row of this document
                        tally(after, kind, new)
                        if not old:
                            counts['added'] += 1
                        elif len(old) > 1 or not _same(old[0], new):
                            counts['changed'] += 1
                            self.stdout.write(f'  change  {kind:16} {new.document_number}: '
                                              f'{_figures(old[0].snapshot_json)} -> {_figures(new.snapshot_json)}')
                        else:
                            counts['unchanged'] += 1
                if not apply:
                    raise _Undo()
        except _Undo:
            pass

        self.stdout.write(f'\n{outlet.name}: {dict(counts) or "no documents"}')
        for key in sorted(set(before) | set(after), key=lambda k: (k[0][2:], k[0][:2], k[1])):
            old, new = before[key], after[key]
            self.stdout.write(f'  {key[0]} {key[1]:16} taxable {old[0]:>14.2f} -> {new[0]:>14.2f}    '
                              f'tax {old[1]:>12.2f} -> {new[1]:>12.2f}')
        self.stdout.write('Written.' if apply else 'Dry run: nothing was changed. Add --apply to write.')
