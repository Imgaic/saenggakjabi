import io
import json
import re
import tempfile
import uuid
from datetime import timedelta
from importlib.util import find_spec
from pathlib import Path
from unittest import skipUnless
from unittest.mock import Mock, patch

from axes.models import AccessAttempt
from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import Client, TestCase
from django.utils import timezone

from . import llm, services, speech, wiki
from .models import Memo

PAGE = '# 독서 모임 횟수\n\n- **상태:** 확정 (2026-03-08. 첫째·셋째 토요일에 한 달에 두 번 모인다)\n'
QUOTE = '첫째·셋째 토요일에 한 달에 두 번 모인다'


def draft(related=('book-club',)):
    return llm.Draft(title='모임 횟수 고민', gist='모임을 한 번으로 줄일지 고민', reason='', open_questions=[], move='짚기',
                     say='준비가 부담이라는 거네요.', related=list(related))


def connection(quote=QUOTE, slug='book-club', question='결정을 바꾸는 건가요?'):
    return llm.Connection(links=[llm.Link(slug=slug, relation='충돌', quote=quote)], question=question)


class MemoTest(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / 'wiki/me').mkdir(parents=True)
        (root / 'wiki/decisions').mkdir()
        (root / 'wiki/decisions/book-club.md').write_text(PAGE, encoding='utf-8')
        (root / 'wiki/me/secret.md').write_text('# 비밀\n비공개 내용입니다', encoding='utf-8')
        (root / 'index.md').write_text('- [[book-club]]: 독서 모임 횟수\n- [[secret]]: 비공개\n', encoding='utf-8')
        override = self.settings(WIKI_DIR=root, IDEAS_DIR=root / 'ideas')
        override.enable()
        self.addCleanup(override.disable)
        self.root = root
        self.client.force_login(User.objects.create_user('me', password='x'))

    def send(self, method, url, data=None):
        return getattr(self.client, method)(url, json.dumps(data or {}), content_type='application/json')

    def make(self, **kwargs):
        return Memo.objects.create(client_id=uuid.uuid4(), raw='모임을 줄일까', **kwargs)

    def organize(self, memo, first=None, second=None):
        with patch.object(llm, 'organize', **(first or {'return_value': draft()})), \
             patch.object(llm, 'connect', **(second or {'return_value': connection()})):
            response = self.send('post', f'/api/memos/{memo.id}/organize/')
        memo.refresh_from_db()
        return response

    # 잡기
    def test_로그인하지_않으면_401(self):
        self.assertEqual(Client().get('/api/memos/').status_code, 401)

    def test_원문을_저장할_때는_AI를_부르지_않는다(self):
        with patch.object(llm, '_ask') as ask:
            response = self.send('post', '/api/memos/', {'client_id': str(uuid.uuid4()), 'raw': '생각'})
        self.assertEqual(response.status_code, 201)
        ask.assert_not_called()

    def test_같은_메모를_다시_보내도_한_번만_저장된다(self):
        data = {'client_id': str(uuid.uuid4()), 'raw': '생각'}
        self.assertEqual([self.send('post', '/api/memos/', data).status_code for _ in range(2)], [201, 200])
        self.assertEqual(Memo.objects.count(), 1)

    def test_빈_생각과_잘못된_번호는_400(self):
        self.assertEqual(self.send('post', '/api/memos/', {'client_id': str(uuid.uuid4()), 'raw': '  '}).status_code, 400)
        self.assertEqual(self.send('post', '/api/memos/', {'client_id': 'x', 'raw': '생각'}).status_code, 400)

    # 정리와 잇기
    def test_지난_결정과_충돌하면_되묻는다(self):
        memo = self.make()
        self.assertEqual(self.organize(memo).status_code, 200)
        self.assertEqual((memo.status, memo.links[0]['title']), ('asking', '독서 모임 횟수'))
        self.assertEqual(memo.talk, [{'who': '비서', 'text': '결정을 바꾸는 건가요?'}])

    def test_확정한_메모를_지우면_내보낸_파일도_지운다(self):
        memo, other = self.make(status='ready', title='지울 생각'), self.make(status='ready', title='남길 생각')
        for m in (memo, other):
            self.send('patch', f'/api/memos/{m.id}/', {'status': 'done'})
        path, kept = services.export_path(memo), services.export_path(other)
        self.assertTrue(path.exists())
        self.assertEqual(self.send('delete', f'/api/memos/{memo.id}/').status_code, 204)
        self.assertEqual((path.exists(), kept.exists()), (False, True))

    def test_확정한_생각도_다음_메모의_지난_기록이_된다(self):
        done = self.make(status='done', title='말로 같이 정하는 메모장', gist='메모할 내용을 비서와 같이 정한다.')
        self.make(status='ready', title='아직 고민', gist='확정하지 않은 생각')
        slug = f'메모-{done.id}'
        self.assertEqual(list(services.confirmed()), [slug])
        memo = self.make()
        self.organize(memo, first={'return_value': draft(related=(slug,))}, second={'return_value': connection('메모할 내용을 비서와 같이 정한다.', slug)})
        self.assertEqual((memo.links[0]['title'], memo.status), ('말로 같이 정하는 메모장', 'asking'))
        self.send('patch', f'/api/memos/{memo.id}/', {'status': 'done'})
        self.assertIn('확정한 생각 "말로 같이 정하는 메모장"', services.export_path(memo).read_text(encoding='utf-8'))

    def test_꺼낼_지난_기록이_없으면_생각을_짚어_준다(self):
        memo = self.make()
        said = self.organize(memo, first={'return_value': draft(related=())}).json()
        self.assertEqual((said['move'], said['say'], memo.status), ('짚기', '준비가 부담이라는 거네요.', 'ready'))

    def test_위키에_없는_문장을_인용하면_버리고_지난_기록을_꺼내지_않는다(self):
        memo = self.make()
        self.organize(memo, second={'return_value': connection(quote='모임은 반드시 매주 하기로 했다')})
        self.assertEqual((memo.status, memo.links, memo.question), ('ready', [], ''))
        self.assertEqual(memo.talk[0]['text'], '준비가 부담이라는 거네요.')

    def test_인용문의_마크다운_기호를_걷어낸다(self):
        memo = self.make()
        self.organize(memo, second={'return_value': connection(quote='- **상태:** 확정 (2026-03-08. ' + QUOTE + ')')})
        self.assertEqual(memo.links[0]['quote'], f'상태: 확정 (2026-03-08. {QUOTE})')

    def test_비공개_폴더는_목차에도_본문에도_나오지_않는다(self):
        self.assertNotIn('secret', wiki.catalog())
        self.assertIsNone(wiki.read('secret'))

    def test_AI가_실패해도_원문은_남고_다시_시도할_수_있다(self):
        for raised, status in ((llm.LLMError('x'), 502), (llm.LLMTimeout('x'), 504)):
            memo = self.make()
            self.assertEqual(self.organize(memo, first={'side_effect': raised}).status_code, status)
            self.assertEqual((memo.status, memo.raw), ('captured', '모임을 줄일까'))
            self.assertEqual(self.organize(memo).status_code, 200)

    def test_정리_중이면_409_오래_멈췄으면_다시_시도(self):
        memo = self.make(status='organizing')
        self.assertEqual(self.organize(memo).status_code, 409)
        self.assertEqual(self.send('delete', f'/api/memos/{memo.id}/').status_code, 409)
        Memo.objects.filter(pk=memo.pk).update(updated_at=timezone.now() - timedelta(minutes=6))
        self.assertEqual(self.organize(memo).status_code, 200)

    # 답하기, 고치기, 확정
    def test_확정하기_전까지_여러_번_주고받을_수_있다(self):
        memo = self.make(status='asking', title='전', talk=[{'who': '비서', 'text': '바꾸는 거예요?'}])
        after = llm.Replied(title='후', gist='', reason='준비 부담', open_questions=[], move='넘어가기', say='고쳐 적었어요.')
        with patch.object(llm, 'apply_reply', return_value=after):
            first, second = [self.send('post', f'/api/memos/{memo.id}/reply/', {'text': t}) for t in ('아직 고민', '줄이자')]
        memo.refresh_from_db()
        self.assertEqual((second.status_code, first.json()['say'], memo.title), (200, '고쳐 적었어요.', '후'))
        self.assertEqual([t['text'] for t in memo.talk], ['바꾸는 거예요?', '아직 고민', '고쳐 적었어요.', '줄이자', '고쳐 적었어요.'])
        self.send('patch', f'/api/memos/{memo.id}/', {'status': 'done'})
        self.assertEqual(self.send('post', f'/api/memos/{memo.id}/reply/', {'text': '또'}).status_code, 409)

    def test_되물음에_답하지_않고도_확정할_수_있다(self):
        memo = self.make(status='asking', title='제목', question='바꾸는 건가요?')
        self.assertEqual(self.send('patch', f'/api/memos/{memo.id}/', {'status': 'done'}).status_code, 200)

    def test_원문은_고칠_수_없다(self):
        memo = self.make(status='ready', title='제목')
        self.assertEqual(self.send('patch', f'/api/memos/{memo.id}/', {'raw': '다른 말'}).status_code, 400)

    def test_정리_전에는_확정할_수_없다(self):
        self.assertEqual(self.send('patch', f'/api/memos/{self.make().id}/', {'status': 'done'}).status_code, 409)

    def test_끝내_달라는_뜻이면_확정하고_파일도_남긴다(self):
        memo = self.make(status='ready', title='제목')
        after = llm.Replied(title='제목', gist='', reason='', open_questions=[], move='넘어가기', say='네, 확정했어요.', finished=True)
        with patch.object(llm, 'apply_reply', return_value=after):
            self.assertEqual(self.send('post', f'/api/memos/{memo.id}/reply/', {'text': '박정희'}).json()['status'], 'done')
        self.assertTrue(services.export_path(memo).exists())

    def test_확정을_되돌리면_파일이_없어지고_다시_이야기할_수_있다(self):
        memo = self.make(status='ready', title='제목')
        change = lambda status: self.send('patch', f'/api/memos/{memo.id}/', {'status': status}).status_code
        self.assertEqual((change('ready'), change('done')), (409, 200))
        path = services.export_path(Memo.objects.get(pk=memo.pk))
        self.assertTrue(path.exists())
        self.assertEqual(change('ready'), 200)
        self.assertEqual((path.exists(), Memo.objects.get(pk=memo.pk).status), (False, 'ready'))

    def test_확정하면_파일로_남고_위키는_그대로다(self):
        memo = self.make(status='ready', title='제목')
        self.assertEqual(self.send('patch', f'/api/memos/{memo.id}/', {'status': 'done'}).status_code, 200)
        self.assertIn('모임을 줄일까', next((self.root / 'ideas').glob('*.md')).read_text(encoding='utf-8'))
        self.assertEqual((self.root / 'wiki/decisions/book-club.md').read_text(encoding='utf-8'), PAGE)


class LoginTest(TestCase):
    def setUp(self):
        self.me = User.objects.create_superuser('me', password='right-one')

    def login(self, password, **more):
        return self.client.post('/login/', {'password': password, **more})

    def test_비밀번호만으로_로그인하고_90일_동안_유지한다(self):
        self.assertNotContains(self.client.get('/login/'), 'name="username"')
        self.assertEqual(self.client.get('/api/memos/').status_code, 401)
        response = self.login('right-one')
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.cookies['sessionid']['max-age'], 90 * 24 * 60 * 60)
        self.assertEqual(self.client.get('/api/memos/').status_code, 200)

    def test_주인이_아닌_계정의_비밀번호나_계정이_없을_때는_거절한다(self):
        User.objects.create_user('other', password='other-one')
        self.assertContains(self.login('other-one', username='other'), '비밀번호가 맞지 않습니다')
        self.me.delete()
        self.assertEqual(self.login('right-one').status_code, 200)

    def test_새_비밀번호를_만들면_예전_비밀번호와_로그인은_끊긴다(self):
        self.login('right-one')
        out = io.StringIO()
        call_command('newpassword', stdout=out)
        made = re.search(r'(\w{4}-){4}\w{4}', out.getvalue()).group()
        self.assertEqual(self.client.get('/api/memos/').status_code, 401)
        self.assertEqual((self.login('right-one').status_code, self.login(made).status_code), (200, 302))

    def test_이름을_바꿔_보내도_틀린_횟수는_함께_센다(self):
        self.assertEqual([self.login('wrong', username=f'n{n}').status_code for n in range(6)], [200, 200, 200, 200, 429, 429])

    def test_다섯_번_틀리면_맞는_비밀번호도_15분_동안_막는다(self):
        self.assertEqual([self.login('wrong').status_code for _ in range(5)], [200, 200, 200, 200, 429])
        blocked = self.login('right-one')
        self.assertEqual(blocked.status_code, 429)
        self.assertContains(blocked, '15분 뒤에', status_code=429)
        for minutes, status in ((14, 429), (16, 302)):   # 틀린 시각을 과거로 옮겨 시간이 지난 것처럼 만든다
            AccessAttempt.objects.update(attempt_time=timezone.now() - timedelta(minutes=minutes))
            self.assertEqual(self.login('right-one').status_code, status)

    def test_브라우저를_바꿔_가며_틀려도_막는다(self):
        tries = [Client(headers={'user-agent': f'browser-{n}'}).post('/login/', {'password': 'wrong'}).status_code
                 for n in range(6)]
        self.assertEqual(tries, [200, 200, 200, 200, 429, 429])

    def test_로그인에_성공하면_틀린_횟수를_다시_센다(self):
        for _ in range(2):
            self.assertEqual([self.login('wrong').status_code for _ in range(4)], [200] * 4)
            self.assertEqual(self.login('right-one').status_code, 302)


class SpeechTest(TestCase):
    def test_마지막_문장_전체가_명령일_때만_명령으로_본다(self):
        for text, want in {
            '정리해 줘.': ('', 'finish'), '이제 정리해줘': ('', 'finish'),
            '메모가 있으면 좋겠어. 정리해 줘.': ('메모가 있으면 좋겠어.', 'finish'),
            '있으면 좋을 것 같은데 정리해줘.': ('있으면 좋을 것 같은데', 'finish'),
            '테스트를 해볼게 음 뭐 지금까지 얘기한 거를 정리해서 한번 얘기해 볼래': ('테스트를 해볼게', 'finish'),
            '지금까지 말한 거 정리해 줘.': ('', 'finish'),
            '지금까지 얘기한 걸 정리해서 보여 주는 앱': ('지금까지 얘기한 걸 정리해서 보여 주는 앱', None),
            '방을 좀 정리해 줘야 할 것 같아': ('방을 좀 정리해 줘야 할 것 같아', None),
            '메모를 자동으로 정리해주는 앱': ('메모를 자동으로 정리해주는 앱', None),
            '아니, 됐어.': ('', 'stop'), '됐어 됐어': ('', 'stop'), '됐어. 됐어.': ('', 'stop'), '확정해.': ('', 'stop'),
            '이대로 확정해 줘': ('', 'stop'), '모임은 토요일로 확정해': ('모임은 토요일로 확정해', None),
            '이 정도면 됐어 보이는데': ('이 정도면 됐어 보이는데', None),
        }.items():
            self.assertEqual(speech.command(text), want, text)

    def test_조용할_때_지어낸_말은_버린다(self):
        with patch.object(speech, '_hear', return_value='감사합니다.'):
            self.assertEqual(speech.hear(b'00'), '')
        with patch.object(speech, '_hear', return_value='도와줘서 감사합니다.'):
            self.assertEqual(speech.hear(b'00'), '도와줘서 감사합니다.')

    @skipUnless(find_spec('numpy'), '음성 패키지를 설치하지 않음')
    def test_조용하면_모델을_부르지_않고_말은_앞뒤에_여백을_붙여_넘긴다(self):
        import numpy as np
        session = Mock()
        session.run.return_value.text = ' 확정해. '
        with patch.object(speech, '_ears', return_value=(None, session)):
            self.assertEqual(speech.hear(b'\0\0' * speech.RATE), '')
            session.run.assert_not_called()
            self.assertEqual(speech.hear(np.full(speech.RATE, 8000, '<i2').tobytes()), '확정해.')
        sound = session.run.call_args.args[0]
        self.assertEqual((len(sound), sound.dtype, sound[0], sound[-1]), (speech.RATE * 2, np.float32, 0, 0))
        self.assertEqual(session.run.call_args.kwargs['language'], 'ko')

    @skipUnless(find_spec('av'), '음성 패키지를 설치하지 않음')
    def test_목소리를_브라우저가_읽는_작은_파일로_줄인다(self):
        import av
        import numpy as np
        rate = 44100
        wave = (np.sin(np.arange(rate * 3) * 2 * np.pi * 220 / rate) * 12000).astype(np.int16)
        small = speech._shrink(wave, rate)
        self.assertLess(len(small), wave.nbytes / 5)
        with av.open(io.BytesIO(small)) as f:
            self.assertEqual((f.streams.audio[0].codec_context.name, f.streams.audio[0].rate), ('aac', rate))
            seconds = sum(x.samples for x in f.decode(audio=0)) / rate
        self.assertAlmostEqual(seconds, 3, delta=0.1)

    def test_음성_API도_로그인과_입력을_확인한다(self):
        self.assertEqual(self.client.post('/api/speech/hear/').status_code, 401)
        self.client.force_login(User.objects.create_user('me', password='x'))
        send = lambda data: self.client.post('/api/speech/hear/', data, content_type='application/octet-stream').status_code
        self.assertEqual([send(b''), send(b'123'), send(b'00' * 700_000)], [400, 400, 400])
        with patch.object(speech, '_hear', side_effect=RuntimeError):
            self.assertEqual(send(b'00'), 503)

    def test_비서_차례인지는_AI에게_묻고_실패해도_말은_남는다(self):
        send = lambda: self.client.post('/api/speech/turn/', '{"text": "어떻게 생각하냐 이거"}', content_type='application/json')
        self.assertEqual(send().status_code, 401)
        self.client.force_login(User.objects.create_user('me', password='x'))
        with patch.object(llm, '_ask', return_value=llm.Turn(yours=True)):
            self.assertEqual(send().json(), {'yours': True})
        with patch.object(llm, '_ask', side_effect=llm.LLMTimeout):
            self.assertEqual(send().status_code, 504)
