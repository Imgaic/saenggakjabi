from django.db import models


class Memo(models.Model):
    """생각 하나. raw(말한 그대로)는 저장한 뒤로 절대 바꾸지 않는다."""

    class Status(models.TextChoices):
        CAPTURED = 'captured', '잡음'          # 원문만 있음
        ORGANIZING = 'organizing', '정리 중'
        ASKING = 'asking', '되묻는 중'
        READY = 'ready', '확인 대기'
        DONE = 'done', '확정'

    client_id = models.UUIDField(unique=True)  # 브라우저가 붙인 번호. 다시 보내도 두 번 저장되지 않게 한다
    raw = models.TextField()
    status = models.CharField(max_length=12, choices=Status, default=Status.CAPTURED)

    title = models.CharField(max_length=100, blank=True)
    gist = models.TextField(blank=True)
    reason = models.TextField(blank=True)
    open_questions = models.JSONField(default=list)

    links = models.JSONField(default=list)     # [{slug, title, relation, quote}]
    question = models.TextField(blank=True)
    reply = models.TextField(blank=True)
    talk = models.JSONField(default=list)      # 주고받은 말 [{who: '비서'|'나', text}]

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def as_dict(self):
        return {
            'id': self.id, 'raw': self.raw, 'status': self.status,
            'title': self.title, 'gist': self.gist, 'reason': self.reason,
            'open_questions': self.open_questions, 'links': self.links,
            'question': self.question, 'reply': self.reply, 'talk': self.talk,
            'created_at': self.created_at.isoformat(),
        }
