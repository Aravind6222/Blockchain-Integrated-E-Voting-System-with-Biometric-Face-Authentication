from django.urls import path

from . import views

urlpatterns = [
    path('', views.index, name='home'),
    path('index.html', views.index, name='index'),
    path('Login.html', views.Login, name='Login'),
    path('Register.html', views.Register, name='Register'),
    path('saveSignup', views.saveSignup, name='saveSignup'),
    path('Admin.html', views.Admin, name='Admin'),
    path('Logout', views.Logout, name='Logout'),
    path('AddParty.html', views.AddParty, name='AddParty'),
    path('ViewParty', views.ViewParty, name='ViewParty'),
    path('ViewVotes', views.ViewVotes, name='ViewVotes'),
    path('CastVote.html', views.CastVote, name='CastVote'),
    path('ValidateUser', views.ValidateUser, name='ValidateUser'),
    path('OTPAction', views.OTPAction, name='OTPAction'),
    path('FinishVote', views.FinishVote, name='FinishVote'),
]
