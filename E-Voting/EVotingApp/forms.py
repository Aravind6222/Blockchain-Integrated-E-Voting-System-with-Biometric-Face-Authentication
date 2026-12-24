from django import forms
from django.contrib.auth.password_validation import validate_password
from django.core.validators import RegexValidator

from .models import Voter


class SignupForm(forms.Form):
    username = forms.CharField(
        min_length=3, max_length=30,
        validators=[RegexValidator(r'^[A-Za-z0-9_.-]+$', 'Use letters, numbers, dot, dash or underscore.')],
    )
    password = forms.CharField(widget=forms.PasswordInput, max_length=128)
    contact = forms.CharField(
        label='Contact No',
        validators=[RegexValidator(r'^\d{7,12}$', 'Enter 7 to 12 digits.')],
    )
    email = forms.EmailField(label='Email ID', max_length=254)
    address = forms.CharField(max_length=100)

    def clean_username(self):
        username = self.cleaned_data['username']
        if Voter.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError('Username already exists.')
        return username

    def clean_email(self):
        email = self.cleaned_data['email'].lower()
        if Voter.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError('This email is already registered.')
        return email

    def clean(self):
        data = super().clean()
        if data.get('password'):
            try:
                validate_password(data['password'], Voter(username=data.get('username', ''), email=data.get('email', '')))
            except forms.ValidationError as exc:
                self.add_error('password', exc)
        return data


class PartyForm(forms.Form):
    candidatename = forms.CharField(label='Candidate Name', max_length=30)
    partyname = forms.ChoiceField(label='Party Name', choices=[('Congress', 'Congress'), ('BJP', 'BJP')])
    areaname = forms.CharField(label='Area Name', max_length=100)
    image = forms.ImageField(label='Profile Image')  # verified as a real image by Pillow

    def clean_image(self):
        image = self.cleaned_data['image']
        if image.size > 2 * 1024 * 1024:
            raise forms.ValidationError('Image must be 2 MB or smaller.')
        return image
