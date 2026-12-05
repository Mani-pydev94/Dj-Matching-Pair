from io import StringIO

from django.core.management import call_command
from django.test import TestCase
from rest_framework.test import APIClient

from accounts.models import User
from connections.models import Connection
from profiles.models import Profile
from questionnaire.models import Question, QuestionResponse
from questionnaire.services import seed_questionnaire_data


class DemoSeedCommandTests(TestCase):
    def setUp(self):
        seed_questionnaire_data()

    def test_seed_command_creates_repeatable_public_demo_profiles_and_answers(self):
        call_command('seed_demo_data', count=6, seed=17, stdout=StringIO())
        first_run_users = list(User.objects.filter(is_demo=True).order_by('email'))
        self.assertEqual(len(first_run_users), 6)
        self.assertTrue(any(user.email.endswith('.invalid') for user in first_run_users))

        for user in first_run_users:
            self.assertTrue(user.is_active)
            self.assertFalse(user.has_usable_password())
            self.assertTrue(user.profile.is_public)
            self.assertTrue(user.profile.questionnaire_completed)
            self.assertEqual(
                QuestionResponse.objects.filter(user=user).count(),
                Question.objects.filter(is_active=True).count(),
            )
            self.assertTrue(
                all(
                    response.selected_options.exists()
                    for response in QuestionResponse.objects.filter(
                        user=user,
                        question__options__is_active=True,
                    ).distinct()
                )
            )

        first_user_ids = [user.id for user in first_run_users]
        call_command('seed_demo_data', count=6, seed=17, stdout=StringIO())

        self.assertEqual(
            list(User.objects.filter(is_demo=True).order_by('email').values_list('id', flat=True)),
            first_user_ids,
        )

    def test_delete_demo_users_previews_by_default_and_only_deletes_marked_users(self):
        call_command('seed_demo_data', count=2, seed=3, stdout=StringIO())
        real_user = User.objects.create_user(
            email='real@example.com',
            password='Strong-password-123',
        )
        demo_user = User.objects.filter(is_demo=True).first()
        Connection.objects.create(
            requester=real_user,
            recipient=demo_user,
            status='PENDING',
        )

        preview = StringIO()
        call_command('delete_demo_users', stdout=preview)
        self.assertIn('2 demo user(s) would be deleted', preview.getvalue())
        self.assertTrue(User.objects.filter(is_demo=True).exists())
        self.assertTrue(Connection.objects.exists())

        call_command('delete_demo_users', confirm=True, stdout=StringIO())

        self.assertFalse(User.objects.filter(is_demo=True).exists())
        self.assertTrue(User.objects.filter(id=real_user.id).exists())
        self.assertFalse(Connection.objects.exists())

    def test_demo_profiles_are_identified_in_matches_and_profile_preview(self):
        viewer = User.objects.create_user(
            email='viewer@example.com',
            password='Strong-password-123',
        )
        Profile.objects.create(user=viewer, is_public=True)
        call_command('seed_demo_data', count=1, seed=5, stdout=StringIO())
        demo_user = User.objects.get(is_demo=True)

        client = APIClient()
        client.force_authenticate(viewer)
        matches = client.get('/api/matches/?min_score=0')
        demo_match = next(
            result for result in matches.data['results']
            if result['user_id'] == demo_user.id
        )
        self.assertTrue(demo_match['is_demo'])

        client.force_login(viewer)
        profile = client.get(f'/profiles/{demo_user.id}/')
        self.assertContains(profile, 'Sample profile · not monitored')
