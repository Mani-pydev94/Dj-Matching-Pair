from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from accounts.models import User


class Command(BaseCommand):
    help = 'Preview or delete accounts explicitly marked as synthetic demo users.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Preview the deletion without changing data (also the default).',
        )
        parser.add_argument(
            '--confirm',
            action='store_true',
            help='Permanently delete demo users and their related records.',
        )

    def handle(self, *args, **options):
        if options['confirm'] and options['dry_run']:
            raise CommandError('Choose either --dry-run or --confirm, not both.')
        demo_users = User.objects.filter(is_demo=True)
        count = demo_users.count()
        if options['dry_run'] or not options['confirm']:
            self.stdout.write(f'{count} demo user(s) would be deleted.')
            self.stdout.write(
                self.style.WARNING(
                    'Nothing was deleted. Back up the database, then rerun with --confirm.'
                )
            )
            return

        with transaction.atomic():
            deleted_count, _ = demo_users.delete()
        self.stdout.write(self.style.SUCCESS(
            f'Deleted {count} demo user(s) and {deleted_count - count} related record(s).'
        ))
