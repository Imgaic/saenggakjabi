from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.models import User


class PasswordForm(AuthenticationForm):
    """혼자 쓰는 서버라 비밀번호만 받는다. 아이디는 createsuperuser로 만든 첫 계정으로 서버가 채운다."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        del self.fields['username']

    def clean(self):
        owner = User.objects.filter(is_superuser=True, is_active=True).order_by('id').first()
        self.cleaned_data['username'] = owner.username if owner else '-'
        return super().clean()
