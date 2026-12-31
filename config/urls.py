from django.contrib.auth.views import LoginView, LogoutView
from django.urls import include, path

from memos.forms import PasswordForm

urlpatterns = [
    path('login/', LoginView.as_view(authentication_form=PasswordForm), name='login'),
    path('logout/', LogoutView.as_view(next_page='login'), name='logout'),
    path('', include('memos.urls')),
]
