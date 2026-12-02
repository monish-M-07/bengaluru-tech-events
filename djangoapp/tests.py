import os
from django.test import TestCase, Client
from django.urls import reverse
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from .models import Event, EventRegistration, UserProfile, UploadedFile


class BangaloreTechEventsTests(TestCase):
    def setUp(self):
        self.client = Client()

        # Create users with different roles
        self.admin_user = User.objects.create_user(
            username='admin_test', password='password123', is_staff=True
        )
        self.admin_user.profile.role = UserProfile.ROLE_ADMIN
        self.admin_user.profile.save()

        self.organizer_user = User.objects.create_user(
            username='organizer_test', password='password123'
        )
        self.organizer_user.profile.role = UserProfile.ROLE_ORGANIZER
        self.organizer_user.profile.save()

        self.attendee_user = User.objects.create_user(
            username='attendee_test', password='password123'
        )
        self.attendee_user.profile.role = UserProfile.ROLE_ATTENDEE
        self.attendee_user.profile.save()

        self.sample_event = Event.objects.create(
            event_name='Python & AI Summit',
            date='2026-12-10',
            time='10:00:00',
            location='Bengaluru',
            source='Meetup'
        )

    def test_unauthenticated_redirects_to_login(self):
        for url_name in ['home', 'events', 'search', 'file_list', 'session_dashboard', 'event_crud']:
            response = self.client.get(reverse(url_name))
            self.assertEqual(response.status_code, 302)
            self.assertIn('/login/', response.url)

    def test_signup_and_rbac_redirects(self):
        # Even if someone tries to pass role='admin' on public signup, they are created as Attendee and sent to home
        resp = self.client.post(reverse('signup'), {
            'username': 'new_user',
            'email': 'user@example.com',
            'role': 'admin',
            'password': 'password123',
            'confirm_password': 'password123',
        })
        self.assertRedirects(resp, reverse('home'))
        created_user = User.objects.get(username='new_user')
        self.assertFalse(created_user.is_superuser)
        self.assertEqual(created_user.profile.role, UserProfile.ROLE_ATTENDEE)
        self.client.get(reverse('logout'))

        # Superuser logging in redirects straight to manage-events
        su = User.objects.create_superuser(username='super_test', email='su@example.com', password='password123')
        resp_su = self.client.post(reverse('login'), {
            'username': 'super_test',
            'password': 'password123',
        })
        self.assertRedirects(resp_su, reverse('event_crud'))

    def test_rbac_access_control_on_crud(self):
        # Attendee blocked from manage-events, files, and session-info
        self.client.force_login(self.attendee_user)
        for restricted_url in ['event_crud', 'file_list', 'session_dashboard']:
            resp = self.client.get(reverse(restricted_url))
            self.assertRedirects(resp, reverse('home'))

        # Organizer allowed on manage-events
        self.client.force_login(self.organizer_user)
        resp = self.client.get(reverse('event_crud'))
        self.assertEqual(resp.status_code, 200)

        # Admin allowed on manage-events, files, and session-info
        self.client.force_login(self.admin_user)
        for admin_url in ['event_crud', 'file_list', 'session_dashboard']:
            resp = self.client.get(reverse(admin_url))
            self.assertEqual(resp.status_code, 200)

    def test_event_crud_operations(self):
        self.client.force_login(self.admin_user)

        # Create
        self.client.post(reverse('add_event'), {
            'event_name': 'Cloud Native Day',
            'date': '2026-12-15',
            'time': '14:00',
            'location': 'Indiranagar',
            'source': 'CNCF'
        })
        created = Event.objects.get(event_name='Cloud Native Day')
        self.assertEqual(created.location, 'Indiranagar')

        # Reject duplicate (same title + same date) cleanly with error feedback
        dup_resp = self.client.post(reverse('add_event'), {
            'event_name': 'cloud native day',
            'date': '2026-12-15',
            'time': '16:00',
            'location': 'HSR',
            'source': 'CNCF'
        })
        self.assertEqual(dup_resp.status_code, 200)
        self.assertContains(dup_resp, 'Duplicate event detected')
        self.assertEqual(Event.objects.filter(event_name__iexact='Cloud Native Day').count(), 1)

        # Reject invalid date input cleanly without crashing
        invalid_resp = self.client.post(reverse('add_event'), {
            'event_name': 'Invalid Date Event',
            'date': 'not-a-date',
            'time': '14:00',
            'location': 'Bengaluru',
            'source': 'Test'
        })
        self.assertEqual(invalid_resp.status_code, 200)
        self.assertFalse(Event.objects.filter(event_name='Invalid Date Event').exists())

        # Update
        self.client.post(reverse('update_event', args=[created.id]), {
            'event_name': 'Cloud Native Day 2026',
            'date': '2026-12-15',
            'time': '15:00',
            'location': 'Whitefield',
            'source': 'CNCF'
        })
        created.refresh_from_db()
        self.assertEqual(created.event_name, 'Cloud Native Day 2026')
        self.assertEqual(created.location, 'Whitefield')

        # Delete
        self.client.post(reverse('delete_event', args=[created.id]))
        self.assertFalse(Event.objects.filter(id=created.id).exists())

    def test_file_upload_download_and_delete(self):
        self.client.force_login(self.admin_user)
        dummy = SimpleUploadedFile('test_doc.txt', b'Hello Django File Hub!', content_type='text/plain')

        # Upload
        self.client.post(reverse('upload_file'), {
            'title': 'Test Document',
            'description': 'Unit test file',
            'file': dummy,
        })
        uploaded = UploadedFile.objects.get(title='Test Document')
        file_path = uploaded.file.path
        self.assertTrue(os.path.exists(file_path))

        # Download
        down_resp = self.client.get(reverse('download_file', args=[uploaded.id]))
        self.assertEqual(down_resp.status_code, 200)
        self.assertIn('attachment', down_resp.get('Content-Disposition', ''))
        down_resp.close()

        # Delete & disk cleanup
        self.client.post(reverse('delete_uploaded_file', args=[uploaded.id]))
        self.assertFalse(UploadedFile.objects.filter(id=uploaded.id).exists())
        self.assertFalse(os.path.exists(file_path))

    def test_sessions_and_cookies(self):
        # Admin accesses session & cookie dashboard
        self.client.force_login(self.admin_user)

        # Visit counter increments
        self.client.get(reverse('session_dashboard'))
        first_count = self.client.session.get('visit_count')
        self.client.get(reverse('home'))
        second_count = self.client.session.get('visit_count')
        self.assertEqual(second_count, first_count + 1)

        # Search history saved in session
        self.client.get(reverse('search'), {'keyword': 'Python'})
        self.assertIn('Python', self.client.session.get('search_history', []))

        # Preferences set cookies
        pref_resp = self.client.post(reverse('update_preferences'), {
            'theme': 'dark',
            'preferred_category': 'ai',
        })
        self.assertEqual(pref_resp.cookies['theme'].value, 'dark')
        self.assertEqual(pref_resp.cookies['preferred_category'].value, 'ai')

        # Reset visit counter
        self.client.post(reverse('reset_visit_counter'))
        self.assertEqual(self.client.session.get('visit_count'), 0)

        # Clear cookies
        clear_resp = self.client.post(reverse('clear_cookies'))
        self.assertEqual(clear_resp.cookies['theme'].value, '')

    def test_event_detail_and_rsvp(self):
        from datetime import timedelta
        from django.utils import timezone

        self.client.force_login(self.attendee_user)
        self.sample_event.registration_url = 'https://meetup.com/python-ai-summit-blr'
        self.sample_event.save()

        # Detail page loads with official external registration link (no internal RSVP toggle)
        detail_resp = self.client.get(reverse('event_detail', args=[self.sample_event.id]))
        self.assertEqual(detail_resp.status_code, 200)
        self.assertContains(detail_resp, 'Register on Official Site')
        self.assertContains(detail_resp, 'https://meetup.com/python-ai-summit-blr')
        self.assertNotContains(detail_resp, 'You are registered for this event')
        self.assertNotContains(detail_resp, 'Cancel Registration')

        # Posting legacy RSVP route does not register locally; redirects to event details
        post_resp = self.client.post(reverse('toggle_rsvp', args=[self.sample_event.id]))
        self.assertRedirects(post_resp, reverse('event_detail', args=[self.sample_event.id]))
        self.assertFalse(EventRegistration.objects.filter(event=self.sample_event, user=self.attendee_user).exists())

        # Finished events (past dates) must NOT appear on home, events, or search pages
        past_event = Event.objects.create(
            event_name='Past Finished Meetup Should Hide',
            date=timezone.localdate() - timedelta(days=3),
            time='10:00:00',
            location='Bengaluru',
            source='Meetup',
        )
        home_resp = self.client.get(reverse('home'))
        events_resp = self.client.get(reverse('events'))
        search_resp = self.client.get(reverse('search'), {'keyword': 'Past Finished Meetup'})
        self.assertNotContains(home_resp, past_event.event_name)
        self.assertNotContains(events_resp, past_event.event_name)
        self.assertNotContains(search_resp, past_event.event_name)


class UserProfileImageTests(TestCase):
    def setUp(self):
        import shutil
        import tempfile
        from django.test import override_settings

        self._temp_media = tempfile.mkdtemp()
        self._media_override = override_settings(MEDIA_ROOT=self._temp_media)
        self._media_override.enable()
        self.addCleanup(self._media_override.disable)
        self.addCleanup(shutil.rmtree, self._temp_media, True)

        self.client = Client()
        self.admin_user = User.objects.create_user(username='avatar_admin', password='pw', is_staff=True)
        self.admin_user.profile.role = UserProfile.ROLE_ADMIN
        self.admin_user.profile.save()

        self.attendee_user = User.objects.create_user(username='avatar_user', password='pw')
        self.attendee_user.profile.role = UserProfile.ROLE_ATTENDEE
        self.attendee_user.profile.save()

    @staticmethod
    def _make_test_image(filename='avatar.png', fmt='PNG', color=(53, 92, 74)):
        from io import BytesIO
        from PIL import Image

        buf = BytesIO()
        img = Image.new('RGB', (48, 48), color=color)
        img.save(buf, format=fmt)
        buf.seek(0)
        return SimpleUploadedFile(filename, buf.read(), content_type=f'image/{fmt.lower()}')

    def test_upload_replace_remove_and_cleanup_own_profile_image(self):
        self.client.force_login(self.attendee_user)

        # Page loads with initial letter badge fallback
        resp_get = self.client.get(reverse('profile_settings'))
        self.assertEqual(resp_get.status_code, 200)
        self.assertContains(resp_get, 'Upload Profile Image')

        # Upload first valid PNG
        first_img = self._make_test_image('first.png', 'PNG')
        resp_up = self.client.post(
            reverse('profile_settings'),
            {'profile_image': first_img, 'bio': 'PyData attendee'},
            follow=True,
        )
        self.assertEqual(resp_up.status_code, 200)
        self.attendee_user.profile.refresh_from_db()
        first_path = self.attendee_user.profile.profile_image.path
        self.assertTrue(os.path.exists(first_path))
        self.assertEqual(self.attendee_user.profile.bio, 'PyData attendee')
        # Avatar rendered inside navbar across pages
        self.assertContains(resp_up, self.attendee_user.profile.avatar_url)

        # Replace with a second image -> old image removed cleanly from disk
        second_img = self._make_test_image('second.jpg', 'JPEG', color=(100, 120, 140))
        self.client.post(
            reverse('profile_settings'),
            {'profile_image': second_img, 'bio': 'Updated bio'},
            follow=True,
        )
        self.attendee_user.profile.refresh_from_db()
        second_path = self.attendee_user.profile.profile_image.path
        self.assertTrue(os.path.exists(second_path))
        self.assertNotEqual(first_path, second_path)
        self.assertFalse(os.path.exists(first_path))

        # Remove profile image -> deleted from disk
        self.client.post(reverse('remove_profile_image'), follow=True)
        self.attendee_user.profile.refresh_from_db()
        self.assertFalse(self.attendee_user.profile.has_profile_image)
        self.assertFalse(os.path.exists(second_path))

    def test_rejects_invalid_or_corrupted_profile_image(self):
        self.client.force_login(self.attendee_user)
        bad_file = SimpleUploadedFile('not_image.svg', b'<svg><script>alert(1)</script></svg>', content_type='image/svg+xml')
        resp = self.client.post(
            reverse('profile_settings'),
            {'profile_image': bad_file, 'bio': 'Attempt'},
        )
        self.assertEqual(resp.status_code, 200)
        self.attendee_user.profile.refresh_from_db()
        self.assertFalse(self.attendee_user.profile.has_profile_image)

    def test_admin_profile_management_rbac_and_delete_cleanup(self):
        # Attendee blocked from /manage-profiles/
        self.client.force_login(self.attendee_user)
        denied = self.client.get(reverse('manage_profiles'))
        self.assertRedirects(denied, reverse('home'))

        # Admin manages another user's profile image cleanly without wiping bio
        self.attendee_user.profile.bio = 'Keep my bio'
        self.attendee_user.profile.save()

        self.client.force_login(self.admin_user)
        mgr = self.client.get(reverse('manage_profiles'))
        self.assertEqual(mgr.status_code, 200)
        self.assertContains(mgr, 'avatar_user')

        img = self._make_test_image('admin_set.png', 'PNG')
        self.client.post(
            reverse('admin_upload_profile_image', args=[self.attendee_user.profile.id]),
            {'profile_image': img},
            follow=True,
        )
        self.attendee_user.profile.refresh_from_db()
        saved_path = self.attendee_user.profile.profile_image.path
        self.assertTrue(os.path.exists(saved_path))
        self.assertEqual(self.attendee_user.profile.bio, 'Keep my bio')

        # Deleting user deletes uploaded image file on disk automatically
        self.attendee_user.delete()
        self.assertFalse(os.path.exists(saved_path))
