from django.db import models


class Voter(models.Model):
    username = models.CharField(max_length=30, unique=True)
    password = models.CharField(max_length=128)
    contact = models.CharField(max_length=12)
    email = models.EmailField(max_length=30)
    address = models.CharField(max_length=40)


class Party(models.Model):
    candidate_name = models.CharField(max_length=30)
    party_name = models.CharField(max_length=50)
    area_name = models.CharField(max_length=100)
    image = models.CharField(max_length=100)


class Vote(models.Model):
    voter = models.ForeignKey(Voter, on_delete=models.CASCADE)
    candidate = models.ForeignKey(Party, on_delete=models.CASCADE)
    cast_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['voter'], name='one_vote_per_voter'),
        ]
