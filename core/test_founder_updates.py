from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from PIL import Image

from core.models import FounderPost, GalleryPhoto, User


@override_settings(STATICFILES_STORAGE='django.contrib.staticfiles.storage.StaticFilesStorage')
class FounderUpdatesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.founder = User.objects.create_user('test-founder-updates', role='admin')
        cls.manager = User.objects.create_user('test-manager-updates', role='manager')
        cls.blendie = User.objects.create_user('test-cashier-updates', role='cashier')
        cls.member = User.objects.create_user('test-member-updates', role='member')

    def test_landing_empty_and_logo_then_create_edit_delete(self):
        self.client.force_login(self.founder)
        landing = reverse('home')
        self.assertContains(self.client.get(landing), 'Belum ada kabar')
        self.assertContains(self.client.get(landing), 'branding/shooties_logo.png')
        create = reverse('founder_post_create')
        self.assertContains(self.client.get(create), 'Buat kabar baru')
        response = self.client.post(create, {'title': 'Menu minggu ini', 'body': '<b>Uji kalender</b>'})
        self.assertRedirects(response, landing + '#shooties-update')
        post = FounderPost.objects.get()
        self.assertContains(self.client.get(landing), '&lt;b&gt;Uji kalender&lt;/b&gt;')
        edit = reverse('founder_post_edit', args=[post.pk])
        response = self.client.post(edit, {'title': 'Menu besok', 'body': 'Isi baru'})
        self.assertRedirects(response, landing + '#shooties-update')
        self.assertContains(self.client.get(landing), 'Menu besok')
        delete = reverse('founder_post_delete', args=[post.pk])
        self.assertContains(self.client.get(delete), 'Hapus kabar?')
        self.assertTrue(FounderPost.objects.filter(pk=post.pk).exists())
        self.assertRedirects(self.client.post(delete), landing + '#shooties-update')
        self.assertFalse(FounderPost.objects.filter(pk=post.pk).exists())

    def test_gallery_upload_view_delete_and_founder_only(self):
        def photo(name='a.png'):
            data = BytesIO()
            Image.new('RGBA', (2000, 1000), 'orange').save(data, 'PNG')
            return SimpleUploadedFile(name, data.getvalue(), 'image/png')
        add, home = reverse('gallery_add'), reverse('home')
        self.client.force_login(self.manager)
        self.client.post(add, {'photos': [photo()]})
        self.assertFalse(GalleryPhoto.objects.exists())
        self.client.force_login(self.founder)
        broken = SimpleUploadedFile('x.jpg', b'<script>', 'image/jpeg')
        self.assertRedirects(self.client.post(add, {'photos': [photo(), photo('b.png'), broken]}), home + '#gallery',
                             fetch_redirect_response=False)
        self.assertContains(self.client.get(home), '1 foto tidak bisa dibaca')
        first, second = GalleryPhoto.objects.all()
        url = reverse('gallery_photo', args=[first.pk])
        self.assertEqual(Image.open(BytesIO(self.client.get(url).content)).size, (1280, 640))
        self.assertEqual(self.client.get(reverse('gallery_delete', args=[first.pk])).status_code, 405)
        self.client.post(reverse('gallery_delete', args=[first.pk]))
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertTrue(GalleryPhoto.all_objects.filter(pk=first.pk, deleted_by=self.founder).exists())
        for user in (self.manager, self.blendie, self.member):
            self.client.force_login(user)
            self.assertNotEqual(self.client.get(reverse('gallery_photo', args=[second.pk])).status_code, 200)
            self.client.post(reverse('gallery_delete', args=[second.pk]))
        self.assertTrue(GalleryPhoto.objects.filter(pk=second.pk).exists())

    def test_posts_are_not_visible_or_mutable_by_other_roles(self):
        post = FounderPost.objects.create(title='Kabar privat', body='Tidak untuk non-founder')
        new = reverse('founder_post_create')
        edit = reverse('founder_post_edit', args=[post.pk])
        delete = reverse('founder_post_delete', args=[post.pk])
        for user in (self.manager, self.blendie, self.member):
            with self.subTest(role=user.role):
                self.client.force_login(user)
                self.assertNotContains(self.client.get(reverse('member_lookup')), post.title)
                if user.role != 'member':
                    self.assertNotContains(self.client.get(reverse('home')), post.title)
                for url in (new, edit, delete):
                    self.assertRedirects(
                        self.client.post(url, {'title': 'Perubahan', 'body': 'Tidak boleh'}),
                        reverse('no_permission'), fetch_redirect_response=False,
                    )
        self.assertEqual(FounderPost.objects.get().title, 'Kabar privat')
        self.client.logout()
        self.assertEqual(self.client.get(new).status_code, 302)

    def test_validation_and_csrf(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.founder)
        url = reverse('founder_post_create')
        self.assertEqual(client.post(url, {'title': 'Judul', 'body': 'Kabar'}).status_code, 403)
        client.get(url)
        token = client.cookies['csrftoken'].value
        response = client.post(url, {'title': ' ', 'body': 'Kabar'}, HTTP_X_CSRFTOKEN=token)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['form'].errors)
        self.assertFalse(FounderPost.objects.exists())
