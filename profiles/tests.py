from io import BytesIO
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image
from rest_framework.test import APIClient

from accounts.models import User
from questionnaire.models import Question, QuestionResponse
from questionnaire.services import seed_questionnaire_data
from .models import Profile
from connections.models import Connection


class ProfileAPITests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(
            email='owner@example.com',
            password='Strong-password-123',
            first_name='Owner',
            last_name='Student',
        )
        self.other = User.objects.create_user(
            email='other@example.com',
            password='Strong-password-123',
            first_name='Other',
            last_name='Student',
        )
        Profile.objects.create(user=self.user, is_public=True)
        Profile.objects.create(user=self.other, is_public=False)

    def image_upload(self, content_type='image/png'):
        output = BytesIO()
        Image.new('RGB', (20, 20), color='purple').save(output, format='PNG')
        return SimpleUploadedFile('avatar.png', output.getvalue(), content_type=content_type)

    def test_unauthenticated_profile_is_rejected(self):
        response = self.client.get('/api/profile/me/')
        self.assertEqual(response.status_code, 403)

    def test_get_and_patch_own_profile(self):
        self.client.force_authenticate(self.user)
        response = self.client.get('/api/profile/me/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['email'], self.user.email)
        response = self.client.patch('/api/profile/me/', {'city': 'Hyderabad', 'gender': 'Male'}, format='json')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['city'], 'Hyderabad')
        self.assertEqual(response.data['gender'], 'Male')
        self.assertEqual(response.data['email'], self.user.email)

    def test_my_profile_page_displays_email_as_read_only(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse('profiles:my_profile'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '<span class="label">Email</span>', html=True)
        self.assertContains(response, self.user.email)
        self.assertNotContains(response, 'name="email"')

    def test_partial_update_does_not_clear_other_fields(self):
        profile = self.user.profile
        profile.city = 'Hyderabad'
        profile.bio = 'Student bio'
        profile.save()
        self.client.force_authenticate(self.user)
        response = self.client.patch('/api/profile/me/', {'city': 'Bengaluru'}, format='json')
        self.assertEqual(response.status_code, 200)
        profile.refresh_from_db()
        self.assertEqual(profile.city, 'Bengaluru')
        self.assertEqual(profile.bio, 'Student bio')

    def test_photo_upload_and_invalid_image_rejected(self):
        self.client.force_authenticate(self.user)
        response = self.client.patch(
            '/api/profile/me/photo/',
            {'photo': self.image_upload()},
            format='multipart',
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data['profile_photo'])
        response = self.client.patch(
            '/api/profile/me/photo/',
            {'photo': SimpleUploadedFile('bad.png', b'not-an-image', content_type='image/png')},
            format='multipart',
        )
        self.assertEqual(response.status_code, 400)

    def test_profile_strength_is_database_derived(self):
        self.client.force_authenticate(self.user)
        response = self.client.get('/api/profile/me/strength/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['profile_strength'], 0)
        self.user.profile.bio = 'A real bio'
        self.user.profile.save()
        response = self.client.get('/api/profile/me/strength/')
        self.assertEqual(response.data['profile_strength'], 10)

    def test_private_public_profile_is_forbidden(self):
        self.client.force_authenticate(self.user)
        response = self.client.get(f'/api/students/{self.other.id}/profile/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.data.keys()), {'id', 'display_name'})
        self.other.profile.is_public = True
        self.other.profile.save()
        response = self.client.get(f'/api/students/{self.other.id}/profile/')
        self.assertEqual(response.status_code, 200)

    def test_stats_return_real_zero_values(self):
        self.client.force_authenticate(self.user)
        response = self.client.get('/api/profile/me/stats/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['communities_count'], 0)
        self.assertEqual(response.data['chats_count'], 0)
        self.assertEqual(response.data['events_count'], 0)
        self.assertEqual(response.data['answers_count'], 0)

    def test_public_profile_preview_hides_photo_until_accepted(self):
        self.other.profile.is_public = True
        self.other.profile.bio = 'Private bio'
        self.other.profile.interests = 'Chess'
        self.other.profile.save()
        self.client.force_authenticate(self.user)
        response = self.client.get(f'/api/students/{self.other.id}/profile/')
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('bio', response.data)
        self.assertNotIn('profile_photo', response.data)
        Connection.objects.create(requester=self.user, recipient=self.other, status='ACCEPTED')
        response = self.client.get(f'/api/students/{self.other.id}/profile/')
        self.assertIn('bio', response.data)

    def test_private_student_profile_hides_name_until_connection(self):
        self.other.profile.is_public = True
        self.other.profile.save(update_fields=('is_public',))
        self.client.force_login(self.user)
        response = self.client.get(f'/profiles/{self.other.id}/')
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Overall Similarity Score')
        self.assertNotContains(response, 'Other Student')
        self.assertNotContains(response, 'other@example.com')

        Connection.objects.create(requester=self.user, recipient=self.other, status='ACCEPTED')
        response = self.client.get(f'/profiles/{self.other.id}/')
        self.assertContains(response, 'Other Student')

    def test_private_profile_preview_uses_the_same_score_as_explore_matches(self):
        self.user.profile.is_public = True
        self.user.profile.university = 'Campus University'
        self.user.profile.city = 'Bengaluru'
        self.user.profile.interests = 'Music, hiking'
        self.user.profile.save()
        self.other.profile.is_public = True
        self.other.profile.university = 'Campus University'
        self.other.profile.city = 'Bengaluru'
        self.other.profile.interests = 'Music, hiking'
        self.other.profile.save()
        self.client.force_authenticate(self.user)

        matches_response = self.client.get('/api/matches/?min_score=10')
        expected_score = next(
            item['overall_score']
            for item in matches_response.data['results']
            if item['user_id'] == self.other.id
        )

        self.client.force_login(self.user)
        profile_response = self.client.get(f'/profiles/{self.other.id}/')

        self.assertEqual(profile_response.context['preview_match_score'], expected_score)
        self.assertContains(profile_response, f'aria-label="Match score: {expected_score} percent"')

    def test_ai_story_refresh_removes_previous_generated_lines(self):
        self.other.profile.is_public = True
        self.other.profile.save(update_fields=('is_public',))
        self.client.force_login(self.user)

        response = self.client.get(f'/profiles/{self.other.id}/')

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "container.querySelectorAll('.line-text.ai-line')")
        self.assertContains(response, "p.className = 'line-text ai-line'")

    def test_anonymous_profile_shows_only_compatibility_analysis(self):
        seed_questionnaire_data()
        question = Question.objects.filter(is_active=True).first()
        option = question.options.first()
        QuestionResponse.objects.create(
            user=self.user,
            question=question,
            importance=QuestionResponse.Importance.MOST_IMPORTANT,
        ).selected_options.add(option)
        QuestionResponse.objects.create(
            user=self.other,
            question=question,
            importance=QuestionResponse.Importance.MOST_IMPORTANT,
        ).selected_options.add(option)
        self.other.profile.is_public = True
        self.other.profile.university = 'Secret University'
        self.other.profile.bio = 'Private personal biography'
        self.other.profile.interests = 'Confidential interest'
        self.other.profile.save()
        self.client.force_login(self.user)

        response = self.client.get(f'/profiles/{self.other.id}/')

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Overall Similarity Score')
        # New "Why You Two Click" section instead of the old category grid.
        self.assertContains(response, 'Why you two click')
        self.assertContains(response, 'Same wavelength')
        self.assertContains(response, 'Balance each other')
        self.assertContains(response, 'Shared DNA')
        self.assertContains(response, 'Generate AI duo')
        # Shared DNA surfaces the concrete shared answer.
        self.assertContains(response, question.text)
        self.assertContains(response, 'Connect')
        # No personal profile data leaks before a connection is accepted.
        self.assertNotContains(response, 'Secret University')
        self.assertNotContains(response, 'Private personal biography')
        self.assertNotContains(response, 'Other Student')
        self.assertNotContains(response, 'other@example.com')
        self.assertNotContains(response, 'Secret University')
        self.assertNotContains(response, 'Private personal biography')
        self.assertNotContains(response, 'Confidential interest')
        self.assertNotContains(response, 'profile_photo')


class ProfileSetupTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email='setup@example.com',
            password='Strong-password-123',
            first_name='Setup',
            last_name='Student',
        )
        Profile.objects.create(user=self.user)
        self.client.force_login(self.user)

    def test_initial_academic_profile_is_discoverable(self):
        response = self.client.post(reverse('profiles:profile_setup'), {
            'display_name': 'Setup Student',
            'university': 'Campus University',
            'city': 'Bengaluru',
            'major': 'Computer Science',
            'year': '3rd Year',
            'interests': 'Music, hiking',
        })
        self.assertEqual(response.status_code, 302)
        self.user.profile.refresh_from_db()
        self.assertTrue(self.user.profile.is_public)
        self.assertEqual(self.user.profile.interests, 'Music, hiking')


class ProfileEditTests(TestCase):
    def setUp(self):
        self.media_dir = TemporaryDirectory()
        self.addCleanup(self.media_dir.cleanup)
        media_settings = override_settings(MEDIA_ROOT=self.media_dir.name)
        media_settings.enable()
        self.addCleanup(media_settings.disable)
        self.user = User.objects.create_user(
            email='edit@example.com',
            password='Strong-password-123',
            first_name='Edit',
            last_name='Student',
        )
        Profile.objects.create(user=self.user)
        self.client.force_login(self.user)

    def test_edit_profile_photo_upload_is_saved(self):
        response = self.client.get(reverse('profiles:edit_profile'))
        self.assertContains(response, 'name="photo"')
        self.assertContains(response, 'type="file"')
        self.assertContains(response, 'id="photo-picker-dialog"')
        self.assertContains(response, 'id="open-photo-picker"')
        self.assertContains(response, 'id="done-photo-picker"')

        output = BytesIO()
        Image.new('RGB', (20, 20), color='purple').save(output, format='PNG')
        photo = SimpleUploadedFile('avatar.png', output.getvalue(), content_type='image/png')

        response = self.client.post(reverse('profiles:edit_profile'), {
            'display_name': 'Edit Student',
            'photo': photo,
        })

        self.assertRedirects(response, reverse('profiles:my_profile'))
        self.user.profile.refresh_from_db()
        self.assertTrue(self.user.profile.photo.name.endswith('.png'))
        self.assertTrue(self.user.profile.photo.storage.exists(self.user.profile.photo.name))


class MyProfileReflectionTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email='reflection@example.com',
            password='Strong-password-123',
            first_name='Reflection',
        )
        Profile.objects.create(user=self.user)
        self.client.force_login(self.user)

    @patch('profiles.views.get_vibe_card')
    def test_my_profile_displays_cached_vibe_card(self, get_vibe_card):
        get_vibe_card.return_value = {
            'vibe_card': {
                'emoji': '✨',
                'archetype': 'The Midnight Strategist',
                'tagline': 'Plans the whole day after 2 AM.',
                'superpowers': ['Finds clever solutions.'],
            },
            'has_answers': True,
            'ai_consent': True,
            'ai_configured': True,
        }

        response = self.client.get(reverse('profiles:my_profile'))

        self.assertContains(response, 'AI profile reflection')
        self.assertContains(response, 'The Midnight Strategist')
        self.assertContains(response, 'Plans the whole day after 2 AM.')
        self.assertContains(response, 'Finds clever solutions.')
        get_vibe_card.assert_called_once_with(self.user)

    @patch('profiles.views.get_vibe_card')
    def test_my_profile_explains_how_to_get_a_vibe_card(self, get_vibe_card):
        get_vibe_card.return_value = {
            'vibe_card': None,
            'has_answers': False,
            'ai_consent': False,
            'ai_configured': True,
        }

        response = self.client.get(reverse('profiles:my_profile'))

        self.assertContains(response, 'Complete the questionnaire to create an AI reflection')
        self.assertContains(response, 'Continue questionnaire')
