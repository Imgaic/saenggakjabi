from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.models import User


def owner():
    """이 서버의 주인: createsuperuser로 만든 첫 계정"""
    return User.objects.filter(is_superuser=True, is_active=True).order_by('id').first()


class PasswordForm(AuthenticationForm):
    """혼자 쓰는 서버라 비밀번호만 받는다. 아이디는 서버가 채운다."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        del self.fields['username']

    def clean(self):
        user = owner()
        self.cleaned_data['username'] = user.username if user else '-'
        return super().clean()
