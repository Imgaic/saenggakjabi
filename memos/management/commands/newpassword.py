"""추측할 수 없는 비밀번호를 만들어 바로 바꾼다. 어디에도 저장하지 않고 이 화면에 한 번만 보여 준다."""
import secrets

from django.core.management.base import BaseCommand, CommandError

from memos.forms import owner

LETTERS = 'abcdefghjkmnpqrstuvwxyz23456789'   # 헷갈리는 i, l, o, 0, 1은 뺀다


class Command(BaseCommand):
    help = '무작위 비밀번호를 만들어 로그인 비밀번호를 바꾼다'

    def handle(self, *args, **options):
        user = owner()
        if not user:
            raise CommandError('계정이 없습니다. createsuperuser를 먼저 실행하세요')
        password = '-'.join(''.join(secrets.choice(LETTERS) for _ in range(4)) for _ in range(5))
        user.set_password(password)
        user.save()
        self.stdout.write(f'\n새 비밀번호: {password}\n\n지금 비밀번호 관리 앱에 저장하세요. 다시 볼 수 없습니다.')
