import secrets
import threading
import time
from functools import wraps

from django.conf import settings
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.hashers import make_password
from django.core.mail import send_mail
from django.db import IntegrityError, transaction
from django.shortcuts import redirect, render
from django.utils.crypto import constant_time_compare, salted_hmac
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST, require_safe
from PIL import Image

from Blockchain import Blockchain, LedgerError

from . import faces, security
from .forms import PartyForm, SignupForm
from .models import Party, Voter

OTP_LIFETIME = 300
STEP_LIFETIME = 300
VOTER_KEYS = ('voter_id', 'otp', 'verified_until')

# One server process is assumed; this lock serialises registration and voting.
write_lock = threading.Lock()


def ledger():
    return Blockchain(settings.LEDGER_FILE, settings.SECRET_KEY)


def message(request, text, status=200):
    return render(request, 'message.html', {'data': text}, status=status)


def current_voter(request):
    voter_id = request.session.get('voter_id')
    return Voter.objects.filter(pk=voter_id).first() if voter_id else None


def voter_required(view):
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        voter = current_voter(request)
        if voter is None:
            return redirect('Login')
        if voter.has_voted:
            return message(request, 'This voter has already cast a vote.')
        return view(request, voter, *args, **kwargs)
    return never_cache(wrapper)


def admin_required(view):
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not (request.user.is_authenticated and request.user.is_staff):
            return redirect('Admin')
        return view(request, *args, **kwargs)
    return never_cache(wrapper)


@require_safe
def index(request):
    return render(request, 'index.html')


@require_http_methods(['GET', 'POST'])
def Register(request):
    form = SignupForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        data = dict(form.cleaned_data)
        data['password'] = make_password(data['password'])  # never keep the plain text
        request.session['signup'] = data
        return render(request, 'capture.html', {'action': 'saveSignup', 'button': 'Complete Signup'})
    return render(request, 'form.html', {'form': form, 'title': 'New User Signup', 'button': 'Register'})


@require_POST
def saveSignup(request):
    data = request.session.get('signup')
    if not data:
        return redirect('Register')

    def retry(error):
        return render(request, 'capture.html', {'action': 'saveSignup', 'button': 'Complete Signup', 'data': error})

    try:
        face = faces.extract_face(request.POST.get('image', ''))
        with write_lock, transaction.atomic():
            match = faces.closest_voter(face)
            if match and match[1] < settings.FACE_DUPLICATE_DISTANCE:
                return retry('This face appears to be registered already. Contact the administrator.')
            if (Voter.objects.filter(username__iexact=data['username']).exists()
                    or Voter.objects.filter(email__iexact=data['email']).exists()):
                return retry('This username or email is already registered.')
            voter = Voter.objects.create(**data)
            faces.save_face(voter.pk, face)
    except faces.FaceError as exc:
        return retry(str(exc))
    except IntegrityError:
        return retry('This username is already registered.')
    del request.session['signup']
    return message(request, 'Signup completed. You can now log in.')


@require_http_methods(['GET', 'POST'])
def Login(request):
    context = {'title': 'User Login', 'button': 'Login', 'login': True}
    if request.method == 'POST':
        username = request.POST.get('username', '').strip()
        if security.blocked('voter', username):
            context['data'] = 'Too many attempts. Try again in a few minutes.'
            return render(request, 'form.html', context, status=429)
        voter = Voter.objects.filter(username=username).first()
        password = request.POST.get('password', '')
        if voter and voter.check_password(password):
            security.clear('voter', username)
            logout(request)  # new session: no leftovers from anyone else
            request.session['voter_id'] = voter.pk
            return message(request, f'Welcome {voter.username}. Choose "Cast Your Vote".')
        if not voter:
            make_password(password)  # similar timing for unknown users
        security.record('voter', username)
        context['data'] = 'Invalid login details'
    return render(request, 'form.html', context)


@require_http_methods(['GET', 'POST'])
def Admin(request):
    context = {'title': 'Admin Login', 'button': 'Login', 'login': True}
    if request.method == 'POST':
        username = request.POST.get('username', '').strip()
        if security.blocked('admin', username):
            context['data'] = 'Too many attempts. Try again in a few minutes.'
            return render(request, 'form.html', context, status=429)
        user = authenticate(request, username=username, password=request.POST.get('password', ''))
        if user and user.is_staff:
            security.clear('admin', username)
            logout(request)
            login(request, user)
            return message(request, f'Welcome {user.username}')
        security.record('admin', username)
        context['data'] = 'Invalid login details'
    return render(request, 'form.html', context)


@require_POST
def Logout(request):
    logout(request)
    return redirect('index')


@require_safe
@voter_required
def CastVote(request, voter):
    return render(request, 'capture.html', {'action': 'ValidateUser', 'button': 'Validate User'})


@require_POST
@voter_required
def ValidateUser(request, voter):
    request.session.pop('otp', None)
    request.session.pop('verified_until', None)

    def retry(error):
        return render(request, 'capture.html', {'action': 'ValidateUser', 'button': 'Validate User', 'data': error})

    if security.blocked('face', voter.pk) or security.blocked('otp-send', voter.pk):
        return message(request, 'Too many attempts. Try again in a few minutes.', status=429)
    try:
        face = faces.extract_face(request.POST.get('image', ''))
    except faces.FaceError as exc:
        return retry(str(exc))
    match = faces.closest_voter(face)
    if not match or match[0] != voter.pk or match[1] >= settings.FACE_MATCH_DISTANCE:
        security.record('face', voter.pk)
        return retry('Face does not match the logged-in voter.')

    otp = f'{secrets.randbelow(1_000_000):06d}'
    security.record('otp-send', voter.pk)
    try:
        send_mail('E-Voting OTP', f'Your OTP is: {otp}. It expires in 5 minutes.',
                  settings.DEFAULT_FROM_EMAIL, [voter.email])
    except Exception:
        return message(request, 'Unable to send OTP. Check the email settings.')
    request.session['otp'] = {
        'hash': salted_hmac('otp', otp).hexdigest(),
        'expires': time.time() + OTP_LIFETIME,
        'tries': 0,
    }
    return render(request, 'otp.html', {'data': 'OTP sent to your registered email'})


@require_POST
@voter_required
def OTPAction(request, voter):
    stored = request.session.get('otp')
    if not stored or time.time() > stored['expires']:
        request.session.pop('otp', None)
        return message(request, 'OTP expired. Verify your face again.')
    value = request.POST.get('t1', '').strip()
    if not constant_time_compare(salted_hmac('otp', value).hexdigest(), stored['hash']):
        stored['tries'] += 1
        if stored['tries'] >= 3:
            del request.session['otp']
            return message(request, 'Too many wrong OTPs. Verify your face again.')
        request.session.modified = True
        return render(request, 'otp.html', {'data': 'Invalid OTP'})
    del request.session['otp']
    request.session['verified_until'] = time.time() + STEP_LIFETIME
    return render(request, 'parties.html', {'parties': Party.objects.all(), 'voting': True})


@require_POST
@voter_required
def FinishVote(request, voter):
    # Only reachable after BOTH the face check and the OTP check.
    if time.time() > request.session.get('verified_until', 0):
        return message(request, 'Verify your face and OTP before voting.', status=403)
    candidate_id = request.POST.get('candidate', '')
    party = Party.objects.filter(pk=candidate_id).first() if candidate_id.isdigit() else None
    if party is None:
        return message(request, 'Invalid candidate', status=400)
    try:
        with write_lock, transaction.atomic():
            if not Voter.objects.filter(pk=voter.pk, has_voted=False).update(has_voted=True):
                return message(request, 'This voter has already cast a vote.')
            # The ledger holds no voter identity, so the ballot stays secret.
            block = ledger().append({'candidate': party.pk})
    except (LedgerError, OSError):
        return message(request, 'The vote ledger failed its safety check. No vote was recorded.', status=500)
    for key in VOTER_KEYS:
        request.session.pop(key, None)
    return message(request, f'Your vote is accepted. Block {block["index"]}, receipt {block["hash"]}')


@require_http_methods(['GET', 'POST'])
@admin_required
def AddParty(request):
    form = PartyForm(request.POST or None, request.FILES or None)
    data = ''
    if request.method == 'POST' and form.is_valid():
        fields = form.cleaned_data
        if Party.objects.filter(candidatename__iexact=fields['candidatename']).exists():
            data = 'That candidate already exists.'
        else:
            party = Party.objects.create(
                candidatename=fields['candidatename'], partyname=fields['partyname'],
                areaname=fields['areaname'], image='')
            settings.PARTY_DIR.mkdir(parents=True, exist_ok=True)
            party.image = f'{party.pk}.png'
            upload = fields['image']
            upload.seek(0)
            with Image.open(upload) as picture:
                picture.thumbnail((600, 600))
                picture.convert('RGB').save(settings.PARTY_DIR / party.image)
            party.save(update_fields=['image'])
            data, form = 'Party Details Added', PartyForm()
    return render(request, 'form.html', {
        'form': form, 'title': 'Add Party Candidate', 'button': 'Add Party', 'data': data, 'upload': True})


@require_safe
@admin_required
def ViewParty(request):
    return render(request, 'parties.html', {'parties': Party.objects.all()})


@require_safe
@admin_required
def ViewVotes(request):
    try:
        with write_lock:
            chain = ledger().load()
            voted = Voter.objects.filter(has_voted=True).count()
    except LedgerError as exc:
        return message(request, f'Results unavailable: {exc}', status=500)
    if len(chain) != voted:
        return message(request, 'Results unavailable: the ledger and voter records do not agree.', status=500)
    parties = list(Party.objects.all())
    for party in parties:
        party.votes = sum(block['ballot']['candidate'] == party.pk for block in chain)
    return render(request, 'parties.html', {'parties': parties, 'results': True})
