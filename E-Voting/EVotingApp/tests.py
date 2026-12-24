import base64
import re
import shutil
import tempfile
from pathlib import Path
from unittest import mock

import numpy as np
from django.conf import settings
from django.contrib.auth.models import User
from django.core import mail
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from Blockchain import Blockchain, LedgerError

from .models import Party, Voter

PASSWORD = 'Str0ng-pass-phrase'


class Base(TestCase):
    def setUp(self):
        cache.clear()
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        override = override_settings(
            FACE_DIR=self.tmp / 'faces', PARTY_DIR=self.tmp / 'parties',
            LEDGER_FILE=self.tmp / 'ledger.json')
        override.enable()
        self.addCleanup(override.disable)
        rng = np.random.default_rng(1)
        self.face = rng.integers(0, 255, (200, 200), np.uint8)
        # Face detection is stubbed; matching runs for real.
        patcher = mock.patch('EVotingApp.faces.extract_face', return_value=self.face)
        self.extract = patcher.start()
        self.addCleanup(patcher.stop)
        self.party = Party.objects.create(candidatename='A', partyname='BJP', areaname='x', image='1.png')

    def signup(self, name='voter1', email='v1@example.com'):
        c = Client()
        response = c.post(reverse('Register'), {
            'username': name, 'password': PASSWORD, 'contact': '9999999999',
            'email': email, 'address': 'addr'})
        if 'signup' in c.session:
            response = c.post(reverse('saveSignup'), {'image': 'x'})
        return c, response

    def login(self, name='voter1'):
        c = Client()
        c.post(reverse('Login'), {'username': name, 'password': PASSWORD})
        return c

    def verify(self, c):
        c.post(reverse('ValidateUser'), {'image': 'x'})
        otp = re.search(r'\d{6}', mail.outbox[-1].body).group()
        c.post(reverse('OTPAction'), {'t1': otp})

    def vote(self, c):
        return c.post(reverse('FinishVote'), {'candidate': self.party.pk})

    def assert_no_vote(self):
        self.assertFalse(Voter.objects.filter(has_voted=True).exists())
        self.assertFalse(settings.LEDGER_FILE.exists())


class VotingTests(Base):
    def test_full_flow_votes_once_and_anonymously(self):
        self.signup()
        c = self.login()
        self.verify(c)
        self.assertContains(self.vote(c), 'vote is accepted')
        second = self.login()
        self.assertContains(second.get(reverse('CastVote')), 'already cast')
        self.assertContains(self.vote(second), 'already cast')
        self.assertNotIn('voter1', settings.LEDGER_FILE.read_text())

    def test_checks_cannot_be_skipped(self):
        self.signup()
        c = self.login()
        self.assertEqual(c.get(reverse('FinishVote')).status_code, 405)
        self.assertEqual(self.vote(c).status_code, 403)
        c.post(reverse('ValidateUser'), {'image': 'x'})  # face only, no OTP
        self.assertEqual(self.vote(c).status_code, 403)
        self.assert_no_vote()

    def test_csrf_is_enforced(self):
        c = Client(enforce_csrf_checks=True)
        self.assertEqual(c.post(reverse('FinishVote'), {'candidate': 1}).status_code, 403)

    def test_wrong_face_is_rejected(self):
        self.signup()
        self.extract.return_value = np.tile(np.arange(200, dtype=np.uint8), (200, 1))
        c = self.login()
        self.assertContains(c.post(reverse('ValidateUser'), {'image': 'x'}), 'does not match')
        self.assertEqual(len(mail.outbox), 0)

    def test_otp_locks_after_three_wrong_tries(self):
        self.signup()
        c = self.login()
        c.post(reverse('ValidateUser'), {'image': 'x'})
        otp = re.search(r'\d{6}', mail.outbox[-1].body).group()
        for _ in range(3):
            c.post(reverse('OTPAction'), {'t1': 'wrong!'})
        c.post(reverse('OTPAction'), {'t1': otp})
        self.assertEqual(self.vote(c).status_code, 403)

    def test_otp_expires(self):
        self.signup()
        c = self.login()
        c.post(reverse('ValidateUser'), {'image': 'x'})
        with mock.patch('EVotingApp.views.time.time', return_value=4e9):
            self.assertContains(c.post(reverse('OTPAction'), {'t1': '000000'}), 'expired')

    def test_logout_ends_the_session(self):
        self.signup()
        c = self.login()
        c.post(reverse('Logout'))
        self.assertRedirects(c.get(reverse('CastVote')), reverse('Login'))


class AccountTests(Base):
    def test_existing_face_cannot_be_overwritten_or_reused(self):
        self.signup()
        before = (settings.FACE_DIR / f'{Voter.objects.get().pk}.png').read_bytes()
        _, same_name = self.signup(email='other@example.com')
        self.assertContains(same_name, 'already exists')
        _, same_face = self.signup('voter2', 'v2@example.com')
        self.assertContains(same_face, 'registered already')
        self.assertEqual(Voter.objects.count(), 1)
        self.assertEqual((settings.FACE_DIR / f'{Voter.objects.get().pk}.png').read_bytes(), before)

    def test_bad_username_and_weak_password_rejected(self):
        c = Client()
        response = c.post(reverse('Register'), {
            'username': '../x', 'password': '123', 'contact': '9999999',
            'email': 'a@example.com', 'address': 'a'})
        self.assertContains(response, 'Use letters')
        self.assertContains(response, 'too short')

    def test_passwords_are_hashed(self):
        self.signup()
        self.assertNotEqual(Voter.objects.get().password, PASSWORD)

    def test_login_is_rate_limited(self):
        self.signup()
        c = Client()
        for _ in range(5):
            c.post(reverse('Login'), {'username': 'voter1', 'password': 'bad'})
        response = c.post(reverse('Login'), {'username': 'voter1', 'password': PASSWORD})
        self.assertEqual(response.status_code, 429)


class AdminTests(Base):
    def admin(self):
        User.objects.create_superuser('boss', 'b@example.com', PASSWORD)
        c = Client()
        c.post(reverse('Admin'), {'username': 'boss', 'password': PASSWORD})
        return c

    def test_default_password_is_gone(self):
        c = Client()
        c.post(reverse('Admin'), {'username': 'admin', 'password': 'admin'})
        for name in ('AddParty', 'ViewParty', 'ViewVotes'):
            self.assertRedirects(c.get(reverse(name)), reverse('Admin'))

    def test_upload_must_be_an_image(self):
        response = self.admin().post(reverse('AddParty'), {
            'candidatename': 'B', 'partyname': 'BJP', 'areaname': 'x',
            'image': SimpleUploadedFile('a.png', b'<script>alert(1)</script>')})
        self.assertContains(response, 'valid image')
        self.assertFalse(Party.objects.filter(candidatename='B').exists())

    def test_tampered_ledger_is_detected_and_blocks_voting(self):
        self.signup()
        c = self.login()
        self.verify(c)
        self.vote(c)
        admin = self.admin()
        self.assertContains(admin.get(reverse('ViewVotes')), '<td>1</td>', html=True)
        text = settings.LEDGER_FILE.read_text()
        settings.LEDGER_FILE.write_text(text.replace(f'"candidate": {self.party.pk}', '"candidate": 999'))
        self.assertEqual(admin.get(reverse('ViewVotes')).status_code, 500)
        with self.assertRaises(LedgerError):
            Blockchain(settings.LEDGER_FILE, settings.SECRET_KEY).load()
        settings.LEDGER_FILE.unlink()  # deleting it is noticed too
        self.assertEqual(admin.get(reverse('ViewVotes')).status_code, 500)

    def test_face_photos_are_not_web_accessible(self):
        static_dirs = [str(p) for p in settings.STATICFILES_DIRS]
        self.assertFalse(any(str(settings.BASE_DIR / 'face_profiles').startswith(p) for p in static_dirs))
