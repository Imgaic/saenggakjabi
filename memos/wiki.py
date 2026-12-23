"""개인 위키를 읽는 유일한 통로. 이 파일에는 쓰기 함수가 없다."""
import re

from django.conf import settings

PRIVATE_DIRS = {'me'}       # AI에게 보내지 않는 폴더
PAGE_LIMIT = 6000           # 페이지 하나에서 AI에게 보내는 최대 글자 수
LINK = re.compile(r'\[\[([^\]|\\]+)')


def pages():
    """{페이지 이름: 파일 경로}. 비공개 폴더는 처음부터 뺀다."""
    root = settings.WIKI_DIR / 'wiki'
    return {
        f.stem: f for f in sorted(root.rglob('*.md'))
        if f.relative_to(root).parts[0] not in PRIVATE_DIRS
    }


def catalog():
    """위키 목차에서 페이지를 소개하는 줄만 고른다. 비공개 페이지가 언급된 줄은 뺀다."""
    index = settings.WIKI_DIR / 'index.md'
    if not index.exists():
        return ''
    known = pages()
    lines = []
    for line in index.read_text(encoding='utf-8').splitlines():
        names = LINK.findall(line)
        if names and all(n in known for n in names):
            lines.append(line.strip())
    return '\n'.join(lines)


def read(slug):
    path = pages().get(slug)
    return path.read_text(encoding='utf-8')[:PAGE_LIMIT] if path else None


def title_of(text, slug):
    found = re.search(r'^# (.+)$', text, re.M)
    return found.group(1).strip() if found else slug


def clean(quote):
    """화면에 보여 줄 때 거슬리는 마크다운 기호를 걷어낸다"""
    return re.sub(r'\*\*|`|^[\s\-#>|]+|[\s|]+$', '', quote)


def _plain(text):
    """마크다운 기호와 공백 차이를 무시하고 비교하기 위한 형태"""
    return re.sub(r'[\s*`>|_]+', '', text)


def contains(text, quote):
    """AI가 인용한 문장이 정말 그 페이지에 있는가"""
    quote = _plain(quote)
    return len(quote) >= 6 and quote in _plain(text)
