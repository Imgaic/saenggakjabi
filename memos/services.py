"""서버가 책임지는 규칙. AI의 제안을 검사해서 통과한 것만 저장한다."""
from datetime import timedelta

from django.conf import settings
from django.db.models import Q
from django.utils import timezone

from . import llm, wiki
from .models import Memo

Status = Memo.Status
STUCK_AFTER = timedelta(minutes=5)   # 서버가 꺼져 '정리 중'에 멈춘 메모를 다시 시도할 수 있는 시간


class Conflict(Exception):
    """지금 상태에서는 할 수 없는 요청"""


def require_idle(memo):
    """정리 중인 메모를 고치거나 지우면 AI의 결과와 엉키므로 막는다"""
    if memo.status == Status.ORGANIZING:
        raise Conflict('정리하는 중입니다. 잠시 뒤에 다시 시도해 주세요')


def fill(memo, organized):
    memo.title = organized.title[:100]
    memo.gist = organized.gist
    memo.reason = organized.reason
    memo.open_questions = organized.open_questions


def confirmed():
    """확정한 생각도 위키 페이지처럼 찾아볼 수 있게 한다. {이름: 본문}. 확정하지 않은 메모는 아직 바뀔 수 있어 뺀다."""
    today = timezone.localdate()
    pages = {}
    for memo in Memo.objects.filter(status=Status.DONE):
        day = timezone.localdate(memo.created_at)
        when = {0: ' (오늘)', 1: ' (어제)'}.get((today - day).days, '')
        reason = f'\n\n이유: {memo.reason}' if memo.reason else ''
        pages[f'메모-{memo.id}'] = f'# {memo.title}\n\n확정한 생각, {day}{when}\n\n{memo.gist}{reason}'
    return pages


def verified_links(links, found):
    """AI가 만든 연결 가운데, 인용문이 실제 페이지에 있는 것만 남긴다."""
    return [
        {'slug': l.slug, 'title': wiki.title_of(found[l.slug], l.slug), 'relation': l.relation, 'quote': wiki.clean(l.quote)}
        for l in links
        if l.slug in found and wiki.contains(found[l.slug], l.quote)
    ]


def organize(memo):
    # 같은 메모를 동시에 두 번 정리하지 않도록, 상태를 바꾸는 데 성공한 요청 하나만 진행한다
    can_start = Q(status=Status.CAPTURED) | Q(
        status=Status.ORGANIZING, updated_at__lt=timezone.now() - STUCK_AFTER)
    started = Memo.objects.filter(can_start, pk=memo.pk).update(
        status=Status.ORGANIZING, updated_at=timezone.now())
    if not started:
        raise Conflict('이미 정리했거나 정리하는 중입니다')

    try:
        mine = confirmed()
        draft = llm.organize(memo.raw, wiki.catalog(), mine)
        found = {s: t for s in draft.related[:3] if (t := mine.get(s) or wiki.read(s))}
        links, move, say = [], draft.move, draft.say
        if found:
            connection = llm.connect(memo.raw, found, say)
            links = verified_links(connection.links, found)
            if links and connection.question:   # 근거가 있을 때만 지난 기록을 꺼낸다
                move, say = '잇기', connection.question
    except Exception:
        Memo.objects.filter(pk=memo.pk).update(status=Status.CAPTURED)  # 원문은 그대로, 다시 시도 가능
        raise

    fill(memo, draft)
    memo.links, memo.question = links, say if '?' in say else ''
    memo.talk = [{'who': '비서', 'text': say}]
    memo.status = Status.ASKING if memo.question else Status.READY
    memo.save()
    return {'say': say, 'move': move}


def reply(memo, text):
    """답은 확정하기 전까지 몇 번이고 이어서 할 수 있다. 비서가 소리로 할 말과 그 방식을 돌려준다."""
    if memo.status not in (Status.ASKING, Status.READY):
        raise Conflict('정리가 끝나고 확정하기 전인 메모에만 답할 수 있습니다')
    talk = [*memo.talk, {'who': '나', 'text': text}]
    answer = llm.apply_reply(memo, talk)
    fill(memo, answer)
    memo.talk = [*talk, {'who': '비서', 'text': answer.say}]
    memo.reply = f'{memo.reply}\n{text}'.strip()
    memo.status = Status.DONE if answer.finished else Status.READY
    memo.save()
    if answer.finished:
        export(memo)
    return {'say': answer.say, 'move': answer.move}


def confirm(memo):
    if memo.status not in (Status.ASKING, Status.READY):
        raise Conflict('정리가 끝난 메모만 확정할 수 있습니다')
    memo.status = Status.DONE


def reopen(memo):
    """확정을 되돌린다. 확정할 때 만든 파일도 거둔다(다시 확정하면 새로 만든다)."""
    if memo.status != Status.DONE:
        raise Conflict('확정한 메모만 되돌릴 수 있습니다')
    memo.status = Status.READY
    export_path(memo).unlink(missing_ok=True)


def export_path(memo):
    return settings.IDEAS_DIR / f'{timezone.localtime(memo.created_at).date()}-{memo.id}.md'


def source_of(link):
    """위키 페이지는 위키 링크로, 확정한 생각은 제목으로 적는다. 파일을 위키에 옮겨도 끊긴 링크가 생기지 않게 한다."""
    return f'확정한 생각 "{link["title"]}"' if link['slug'].startswith('메모-') else f'[[{link["slug"]}]]'


def export(memo):
    """확정한 아이디어를 마크다운 파일로도 남긴다. 위키에는 쓰지 않는다."""
    settings.IDEAS_DIR.mkdir(exist_ok=True)
    lines = [f'# {memo.title}', '', memo.gist]
    if memo.reason:
        lines += ['', f'**이유:** {memo.reason}']
    if memo.open_questions:
        lines += ['', '## 열린 질문', *(f'- {q}' for q in memo.open_questions)]
    if memo.links:
        lines += ['', '## 지난 생각', *(f'- {l["relation"]} {source_of(l)}: "{l["quote"]}"' for l in memo.links)]
    if memo.reply:
        lines += ['', '## 주고받은 말', *(f'- {t["who"]}: {t["text"]}' for t in memo.talk)]
    lines += ['', '## 말한 그대로', memo.raw, '']
    export_path(memo).write_text('\n'.join(lines), encoding='utf-8')
