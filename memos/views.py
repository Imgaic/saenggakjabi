import json
import uuid

from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404
from django.views import View
from django.views.generic import TemplateView

from . import llm, services, speech
from .models import Memo


class HomeView(LoginRequiredMixin, TemplateView):
    template_name = 'memos/home.html'


class TalkView(LoginRequiredMixin, TemplateView):
    template_name = 'memos/talk.html'

    def get(self, request, *args, **kwargs):
        speech.warm()
        return super().get(request, *args, **kwargs)


class BadInput(Exception):
    pass


def error(message, status):
    return JsonResponse({'error': message}, status=status)


class ApiView(View):
    """모든 API의 공통 부분: 로그인 확인, JSON 읽기, 오류를 상태 코드로 바꾸기"""

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return error('로그인이 필요합니다', 401)
        try:
            return super().dispatch(request, *args, **kwargs)
        except BadInput as e:
            return error(str(e), 400)
        except services.Conflict as e:
            return error(str(e), 409)
        except speech.SpeechError as e:
            return error(str(e), 503)
        except llm.LLMTimeout as e:
            return error(str(e), 504)
        except llm.LLMError as e:
            return error(str(e), 502)

    def body(self):
        try:
            data = json.loads(self.request.body)
        except ValueError:
            raise BadInput('JSON 형식이 아닙니다')
        if not isinstance(data, dict):
            raise BadInput('JSON 객체를 보내야 합니다')
        return data


def text_of(data, key):
    value = data.get(key)
    if not isinstance(value, str) or not value.strip():
        raise BadInput(f'{key}가 비어 있습니다')
    return value.strip()


class MemoList(ApiView):
    def get(self, request):
        return JsonResponse({'memos': [m.as_dict() for m in Memo.objects.all()]})

    def post(self, request):
        """원문만 저장한다. AI를 부르지 않으므로 빠르고, AI 때문에 실패할 일이 없다."""
        data = self.body()
        raw = text_of(data, 'raw')
        try:
            client_id = uuid.UUID(str(data.get('client_id')))
        except ValueError:
            raise BadInput('client_id가 올바르지 않습니다')
        memo, created = Memo.objects.get_or_create(client_id=client_id, defaults={'raw': raw})
        return JsonResponse(memo.as_dict(), status=201 if created else 200)


class MemoDetail(ApiView):
    EDITABLE = ('title', 'gist', 'reason')

    def get(self, request, pk):
        return JsonResponse(get_object_or_404(Memo, pk=pk).as_dict())

    def patch(self, request, pk):
        memo = get_object_or_404(Memo, pk=pk)
        services.require_idle(memo)
        data = self.body()
        if 'raw' in data:
            raise BadInput('말한 그대로의 원문은 고칠 수 없습니다')
        for key in self.EDITABLE:
            if key in data:
                if not isinstance(data[key], str):
                    raise BadInput(f'{key}는 글자여야 합니다')
                setattr(memo, key, data[key].strip())
        if not memo.title and memo.status != Memo.Status.CAPTURED:
            raise BadInput('title이 비어 있습니다')
        if len(memo.title) > 100:
            raise BadInput('title은 100자까지입니다')
        if data.get('status') == Memo.Status.DONE:
            services.confirm(memo)
        elif data.get('status') == Memo.Status.READY:
            services.reopen(memo)
        elif 'status' in data:
            raise BadInput('status는 done(확정)이나 ready(확정 취소)로만 바꿀 수 있습니다')
        memo.save()
        if memo.status == Memo.Status.DONE:
            services.export(memo)
        return JsonResponse(memo.as_dict())

    def delete(self, request, pk):
        memo = get_object_or_404(Memo, pk=pk)
        services.require_idle(memo)
        services.export_path(memo).unlink(missing_ok=True)      # 확정할 때 내보낸 파일에도 원문이 있다
        memo.delete()
        return HttpResponse(status=204)


class MemoOrganize(ApiView):
    def post(self, request, pk):
        memo = get_object_or_404(Memo, pk=pk)
        spoken = services.organize(memo)
        return JsonResponse(memo.as_dict() | spoken)


class MemoReply(ApiView):
    def post(self, request, pk):
        memo = get_object_or_404(Memo, pk=pk)
        spoken = services.reply(memo, text_of(self.body(), 'text'))
        return JsonResponse(memo.as_dict() | spoken)


class Hear(ApiView):
    LONGEST = 40 * speech.RATE * 2   # 40초

    def post(self, request):
        """말한 조각을 글로 바꾼다. 소리는 저장하지 않는다."""
        pcm = request.body
        if not pcm or len(pcm) % 2 or len(pcm) > self.LONGEST:
            raise BadInput('40초 이내의 16비트 소리를 보내야 합니다')
        text = speech.hear(pcm)
        rest, command = speech.command(text)
        return JsonResponse({'text': text, 'rest': rest, 'command': command})


class Turn(ApiView):
    def post(self, request):
        """말이 멈췄을 때, 비서가 대답할 차례인지 가린다. 정리는 하지 않는다."""
        return JsonResponse({'yours': llm.is_my_turn(text_of(self.body(), 'text'))})


class Say(ApiView):
    def post(self, request):
        text = text_of(self.body(), 'text')
        if len(text) > 400:
            raise BadInput('400자까지 읽을 수 있습니다')
        return HttpResponse(speech.say(text), content_type='audio/mp4')
