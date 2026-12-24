from django.db import models
from django.contrib.auth.hashers import make_password, check_password

class Voter(models.Model):
    username = models.CharField(max_length=30, unique=True)
    password = models.CharField(max_length=128)
    contact = models.CharField(max_length=12)
    email = models.EmailField(max_length=254)
    address = models.CharField(max_length=100)
    has_voted = models.BooleanField(default=False)

    def set_password(self, raw_password):
        self.password = make_password(raw_password)

    def check_password(self, raw_password):
        return check_password(raw_password, self.password)

    def __str__(self):
        return self.username


class Party(models.Model):
    candidatename = models.CharField(max_length=30)
    partyname = models.CharField(max_length=50)
    areaname = models.CharField(max_length=100)
    image = models.CharField(max_length=100)

    def __str__(self):
        return self.candidatename
