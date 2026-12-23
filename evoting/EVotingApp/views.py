import base64
import os
import random
import secrets
from datetime import date
from pathlib import Path

import cv2
import numpy as np
from django.core.files.storage import FileSystemStorage
from django.core.mail import EmailMultiAlternatives
from django.contrib.auth.hashers import make_password, check_password
from django.db import transaction
from django.utils.html import escape
from django.http import HttpResponse
from django.shortcuts import render
from django.views.decorators.http import require_POST

from PIL import Image

from Block import Block
from Blockchain import Blockchain
from .models import Party, Voter, Vote


BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / 'EVotingApp' / 'static'
PHOTO_DIR = STATIC_DIR / 'photo'
PROFILE_DIR = STATIC_DIR / 'profiles'
PARTY_DIR = STATIC_DIR / 'parties'
CASCADE_PATH = BASE_DIR / 'haarcascade_frontalface_default.xml'

PHOTO_DIR.mkdir(parents=True, exist_ok=True)
PROFILE_DIR.mkdir(parents=True, exist_ok=True)
PARTY_DIR.mkdir(parents=True, exist_ok=True)

blockchain = Blockchain()
face_detection = cv2.CascadeClassifier(str(CASCADE_PATH))


def capture_path(request):
    nonce = request.session.get('capture_nonce')
    if not nonce:
        nonce = secrets.token_hex(16)
        request.session['capture_nonce'] = nonce
    return PHOTO_DIR / (nonce + '.png')


def admin_required(view):
    def wrapped(request, *args, **kwargs):
        if not request.session.get('admin'):
            return _render(request, 'Admin.html', 'Administrator login required')
        return view(request, *args, **kwargs)
    return wrapped


def _render(request, template, data=None):
    return render(request, template, {'data': data or ''})


def index(request):
    return _render(request, 'index.html')


def Login(request):
    return _render(request, 'Login.html')


def Register(request):
    return _render(request, 'Register.html')


def Admin(request):
    return _render(request, 'Admin.html')


@admin_required
def AddParty(request):
    return _render(request, 'AddParty.html')


def CastVote(request):
    return _render(request, 'CastVote.html')


@require_POST
def WebCam(request):
    image_data = request.POST.get('image')
    if not image_data:
        image_data = request.GET.get('mytext', '')
    if 'base64,' in image_data:
        image_data = image_data.split('base64,', 1)[1]
    if not image_data:
        return HttpResponse('No image received', status=400)
    try:
        data = base64.b64decode(image_data)
    except Exception:
        return HttpResponse('Invalid image', status=400)
    capture_path(request).write_bytes(data)
    return HttpResponse('Image saved')


def checkUser(name):
    if Vote.objects.filter(voter__username=name).exists():
        return True
    for block in blockchain.chain[1:]:
        for transaction in block.transactions:
            parts = str(transaction).split('#')
            if parts and parts[0] == name:
                return True
    return False


def getOutput(status):
    output = '<h3><br/>' + status + '<br/><table border=1 align=center>'
    output += '<tr><th><font size=3 color=black>Candidate Name</font></th>'
    output += '<th><font size=3 color=black>Party Name</font></th>'
    output += '<th><font size=3 color=black>Area Name</font></th>'
    output += '<th><font size=3 color=black>Image</font></th>'
    output += '<th><font size=3 color=black>Cast Vote Here</font></th></tr>'
    for party in Party.objects.all():
        candidate = escape(party.candidate_name)
        output += '<tr><td><font size=3 color=black>' + candidate + '</font></td>'
        output += '<td><font size=3 color=black>' + escape(party.party_name) + '</font></td>'
        output += '<td><font size=3 color=black>' + escape(party.area_name) + '</font></td>'
        output += '<td><img src="/static/parties/' + candidate + '.png" width=200 height=200></img></td>'
        output += '<td><a href="/FinishVote?id=' + candidate + '"><font size=3 color=black>Click Here</font></a></td></tr>'
    return output + '</table><br/><br/><br/><br/><br/><br/>'


def sendEmail(email_id, otp):
    subject = 'E-Voting OTP'
    message = 'Your OTP is: ' + str(otp)
    email = EmailMultiAlternatives(subject, message, os.getenv('EVOTING_EMAIL_FROM'), [email_id])
    email.send(fail_silently=True)


def FinishVote(request):
    username = request.session.get('username')
    candidate = request.GET.get('id')
    if not username or not candidate:
        return _render(request, 'UserScreen.html', 'Please login and select a candidate')
    if not request.session.pop('vote_approved', False):
        return _render(request, 'UserScreen.html', 'Complete face and OTP validation before voting')
    voter = Voter.objects.filter(username=username).first()
    party = Party.objects.filter(candidate_name=candidate).first()
    if not voter or not party:
        return _render(request, 'UserScreen.html', 'Invalid voter or candidate')
    with transaction.atomic():
        if Vote.objects.filter(voter=voter).exists():
            return _render(request, 'UserScreen.html', 'You have already cast your vote')
        Vote.objects.create(voter=voter, candidate=party)
    transaction_data = str(username) + '#' + str(candidate) + '#' + str(date.today())
    blockchain.add_new_transaction(transaction_data)
    blockchain.mine()
    block = blockchain.chain[-1]
    details = 'Previous Hash : ' + str(block.previous_hash) + '<br/>Block No : ' + str(block.index) + '<br/>Current Hash : ' + str(block.hash)
    request.session['voted'] = True
    return _render(request, 'UserScreen.html', 'Your Vote Accepted<br/>' + details)


def getUserImages():
    names, ids, faces = [], [], []
    for index, path in enumerate(sorted(PROFILE_DIR.glob('*'))):
        if path.suffix.lower() not in ('.png', '.jpg', '.jpeg'):
            continue
        image = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
        if image is not None:
            names.append(path.stem)
            ids.append(index)
            faces.append(image)
    return names, ids, faces


def getName(predict, ids, names):
    for index, name in zip(ids, names):
        if index == predict:
            return name
    return 'Unable to get name'


@require_POST
def ValidateUser(request):
    username = request.session.get('username')
    photo_path = capture_path(request)
    if not username or not photo_path.exists():
        return _render(request, 'UserScreen.html', 'Please login and capture your face')
    image = cv2.imread(str(photo_path))
    if image is None:
        return _render(request, 'UserScreen.html', 'Unable to read captured image')
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    faces = face_detection.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5, minSize=(30, 30))
    if len(faces) == 0:
        return _render(request, 'UserScreen.html', 'Unable to detect face')
    x, y, w, h = max(faces, key=lambda face: face[2] * face[3])
    component = gray[y:y+h, x:x+w]
    names, ids, samples = getUserImages()
    if not samples:
        return _render(request, 'UserScreen.html', 'No registered face data found')
    recognizer = cv2.face.LBPHFaceRecognizer.create()
    recognizer.train(samples, np.asarray(ids))
    predict, confidence = recognizer.predict(component)
    if confidence >= 80 or getName(predict, ids, names) != username:
        return _render(request, 'UserScreen.html', 'Unable to predict user')
    if checkUser(username):
        return _render(request, 'UserScreen.html', 'You have already cast your vote')
    otp = random.randint(1000, 9999)
    request.session['otp'] = str(otp)
    request.session['face_validated'] = True
    voter = Voter.objects.filter(username=username).first()
    if voter:
        sendEmail(voter.email, otp)
    return _render(request, 'OTPValidation.html', 'OTP sent to your email')


@require_POST
def OTPAction(request):
    otp_value = request.POST.get('t1', '')
    if (
        otp_value
        and otp_value == request.session.get('otp')
        and request.session.get('face_validated')
    ):
        request.session.pop('otp', None)
        request.session.pop('face_validated', None)
        request.session['vote_approved'] = True
        return render(request, 'VotePage.html', {'data': getOutput('OTP Validation Successful')})
    return _render(request, 'UserScreen.html', 'Invalid OTP')


def getCount(name):
    return Vote.objects.filter(candidate__candidate_name=name).count()


@admin_required
def ViewVotes(request):
    output = '<table border=1 align=center>'
    output += '<tr><th><font size=3 color=black>Candidate Name</font></th>'
    output += '<th><font size=3 color=black>Party Name</font></th>'
    output += '<th><font size=3 color=black>Area Name</font></th>'
    output += '<th><font size=3 color=black>Image</font></th>'
    output += '<th><font size=3 color=black>Vote Count</font></th>'
    for party in Party.objects.all():
        candidate = escape(party.candidate_name)
        output += '<tr><td>' + candidate + '</td><td>' + escape(party.party_name) + '</td><td>' + escape(party.area_name) + '</td>'
        output += '<td><img src="/static/parties/' + candidate + '.png" width=200 height=200></img></td>'
        output += '<td>' + str(getCount(party.candidate_name)) + '</td></tr>'
    return _render(request, 'ViewVotes.html', output + '</table><br/><br/><br/><br/><br/><br/>')


@admin_required
def ViewParty(request):
    output = '<table border=1 align=center>'
    output += '<tr><th>Candidate Name</th><th>Party Name</th><th>Area Name</th><th>Image</th></tr>'
    for party in Party.objects.all():
        candidate = escape(party.candidate_name)
        output += '<tr><td>' + candidate + '</td><td>' + escape(party.party_name) + '</td><td>' + escape(party.area_name) + '</td>'
        output += '<td><img src="/static/parties/' + candidate + '.png" width=200 height=200></img></td></tr>'
    return _render(request, 'ViewParty.html', output + '</table><br/><br/><br/><br/><br/><br/>')


@require_POST
@admin_required
def AddPartyAction(request):
    candidate = request.POST.get('t1', '').strip()
    party_name = request.POST.get('t2', '').strip()
    area = request.POST.get('t3', '').strip()
    uploaded = request.FILES.get('t4')
    if not candidate or not party_name or not area or not uploaded:
        return _render(request, 'AddParty.html', 'All party fields are required')
    storage = FileSystemStorage(location=PARTY_DIR)
    storage.save(candidate + '.png', uploaded)
    Party.objects.create(candidate_name=candidate, party_name=party_name, area_name=area, image=candidate)
    return _render(request, 'AddParty.html', 'Party Details Added')


@require_POST
def saveSignup(request):
    username = request.session.get('signup_username')
    if not username:
        return _render(request, 'Register.html', 'Signup session expired')
    photo_path = capture_path(request)
    if not photo_path.exists():
        return _render(request, 'Register.html', 'Capture your face first')
    image = cv2.imread(str(photo_path))
    if image is None:
        return _render(request, 'Register.html', 'Unable to read captured image')
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    faces = face_detection.detectMultiScale(gray, scaleFactor=1.3, minNeighbors=5)
    if len(faces) == 0:
        return _render(request, 'Register.html', 'Unable to detect face')
    x, y, w, h = faces[0]
    cv2.imwrite(str(PROFILE_DIR / (username + '.png')), gray[y:y+h, x:x+w])
    voter = Voter.objects.filter(username=username).first()
    if voter:
        for key in ('signup_username', 'signup_password', 'signup_contact', 'signup_email', 'signup_address'):
            request.session.pop(key, None)
        photo_path.unlink(missing_ok=True)
        return _render(request, 'Register.html', 'Signup Process Completed')
    return _render(request, 'Register.html', 'Unable to complete signup')


@require_POST
def Signup(request):
    username = request.POST.get('username', '').strip()
    password = request.POST.get('password', '')
    contact = request.POST.get('contact', '').strip()
    email = request.POST.get('email', '').strip()
    address = request.POST.get('address', '').strip()
    if not all((username, password, contact, email, address)):
        return _render(request, 'Register.html', 'All signup fields are required')
    if Voter.objects.filter(username=username).exists():
        return _render(request, 'Register.html', 'Username already exists')
    Voter.objects.create(
        username=username,
        password=make_password(password),
        contact=contact,
        email=email,
        address=address,
    )
    request.session['signup_username'] = username
    return _render(request, 'CaptureFace.html', 'Capture Your Face')


@require_POST
def AdminLogin(request):
    username = request.POST.get('username', '')
    password = request.POST.get('password', '')
    if username == os.getenv('EVOTING_ADMIN_USER', 'admin') and password == os.getenv('EVOTING_ADMIN_PASSWORD', 'admin'):
        request.session['admin'] = True
        return _render(request, 'AdminScreen.html', 'Welcome ' + username)
    return _render(request, 'Admin.html', 'Invalid login details')


@require_POST
def UserLogin(request):
    username = request.POST.get('username', '')
    password = request.POST.get('password', '')
    voter = Voter.objects.filter(username=username).first()
    if voter and not check_password(password, voter.password):
        voter = None
    if voter:
        request.session['username'] = username
        return _render(request, 'UserScreen.html', '<center><font size="3" color="black">Welcome ' + username + '<br/><br/><br/><br/><br/></font></center>')
    return _render(request, 'Login.html', 'Invalid login details')
