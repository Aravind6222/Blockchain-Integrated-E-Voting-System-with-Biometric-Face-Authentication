from django.test import TestCase
from django.urls import reverse

from .models import Voter


class ApplicationTests(TestCase):
    def test_home_page(self):
        response = self.client.get(reverse('index'))
        self.assertEqual(response.status_code, 200)

    def test_admin_login(self):
        response = self.client.post(
            reverse('AdminLogin'),
            {'username': 'admin', 'password': 'admin'},
        )
        self.assertContains(response, 'Welcome admin')

    def test_user_login_requires_registered_voter(self):
        Voter.objects.create(
            username='alice',
            password='test',
            contact='1234567890',
            email='alice@example.com',
            address='Test address',
        )
        response = self.client.post(
            reverse('UserLogin'),
            {'username': 'alice', 'password': 'wrong'},
        )
        self.assertContains(response, 'Invalid login details')
