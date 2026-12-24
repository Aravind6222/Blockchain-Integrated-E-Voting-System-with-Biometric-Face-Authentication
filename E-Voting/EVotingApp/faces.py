import base64
import binascii

import cv2
import numpy as np
from django.conf import settings

SIZE = (200, 200)


class FaceError(Exception):
    pass


def extract_face(data_uri):
    """Return the single face in a captured image, normalised for matching."""
    try:
        raw = base64.b64decode(data_uri.split(',', 1)[-1], validate=True)
        image = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_GRAYSCALE)
    except (binascii.Error, ValueError, cv2.error):
        image = None
    if image is None:
        raise FaceError('Please take a snapshot first.')

    detector = cv2.CascadeClassifier(str(settings.CASCADE_FILE))
    found = detector.detectMultiScale(image, scaleFactor=1.1, minNeighbors=5, minSize=(60, 60))
    if len(found) == 0:
        raise FaceError('No face detected. Please retry.')
    if len(found) > 1:
        raise FaceError('More than one face detected. Only the voter may be in the picture.')
    x, y, w, h = found[0]
    return cv2.equalizeHist(cv2.resize(image[y:y + h, x:x + w], SIZE))


def profile_path(voter_id):
    return settings.FACE_DIR / f'{voter_id}.png'


def save_face(voter_id, face):
    settings.FACE_DIR.mkdir(exist_ok=True)
    if not cv2.imwrite(str(profile_path(voter_id)), face):
        raise FaceError('Unable to save the face profile.')


def closest_voter(face):
    """Return (voter_id, distance) of the nearest stored profile, or None."""
    profiles, ids = [], []
    for path in settings.FACE_DIR.glob('*.png'):
        image = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
        if image is not None and path.stem.isdigit():
            profiles.append(image)
            ids.append(int(path.stem))
    if not profiles:
        return None
    recognizer = cv2.face.LBPHFaceRecognizer_create()
    recognizer.train(profiles, np.array(ids))
    return recognizer.predict(face)
