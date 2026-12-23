"""Claude를 부르는 유일한 통로. 여기서는 제안만 받고, 저장은 services.py가 한다."""
import logging
import time
from typing import Literal

import anthropic
from django.conf import settings
from pydantic import BaseModel, ValidationError

log = logging.getLogger(__name__)


class LLMError(Exception):
    """AI가 오류를 냈거나 쓸 수 없는 답을 줌"""


class LLMTimeout(LLMError):
    """AI가 제시간에 답하지 않음"""


class Organized(BaseModel):
    title: str
    gist: str
    reason: str
    open_questions: list[str]


class Spoken(Organized):
    move: Literal['짚기', '넓히기', '넘어가기']   # 생각의 상태를 보고 고른 대답 방식
    say: str


class Draft(Spoken):
    related: list[str]


class Replied(Spoken):
    finished: bool = False


class Turn(BaseModel):
    yours: bool


class Link(BaseModel):
    slug: str
    relation: Literal['충돌', '이어짐', '반복']
    quote: str


class Connection(BaseModel):
    links: list[Link]
    question: str


ORGANIZE = """너는 사용자가 말로 쏟아낸 생각을 받아 정리하는 비서다.
받아쓴 글이라 잘못 들은 낱말, 군말, 반복이 있을 수 있다.

규칙
- 정리본(title, gist, reason, open_questions)에는 사용자가 말한 것만 쓴다. 더 좋은 아이디어를 보태거나 평가하지 않는다.
- 말투와 고유한 표현은 살린다. 군말과 반복만 걷어낸다.
- 고민 중인 것을 결정한 것처럼 쓰지 않는다.
- title: 나중에 목록에서 알아볼 수 있는 25자 이내의 제목
- gist: 핵심 1~3문장
- reason: 그렇게 생각한 이유. 말하지 않았으면 빈 문자열
- open_questions: gist에 담지 못한, 따로 풀어야 할 의문만. 사용자가 실제로 말한 것이어야 한다.
  "이걸로 할까?"처럼 핵심을 질문으로 바꾼 것은 넣지 않는다. 대부분은 빈 배열이다.
"""

TALK = """
말로 할 대답
- 정리본에는 사용자의 생각만 적지만, 말로는 함께 생각하는 친구가 된다. 생각이 지금 어떤 상태인지 보고 move를 하나 고른다.
  '짚기': 하고 싶은 것과 이유가 어느 정도 드러난 생각. 무슨 뜻으로 들었는지 핵심을 짚어 맞는지 확인한다.
    흩어진 말을 잇거나 진짜 걸리는 것에 이름을 붙인다. 한 말을 순서대로 되풀이하는 것은 짚기가 아니다.
  '넓히기': 어렴풋한 생각("뭔가 이런 거 있으면 좋겠는데"), 막혔다는 말, 같이 생각해 달라거나 어떻게 할지 묻는 말.
    무엇을 원하는지 짧게 짚은 뒤, 구체적인 장면이나 방향을 두 개만 예로 들고 어느 쪽에 가까운지 묻는다. 둘은 서로 분명히 달라야 하고, 사용자가 말한 사정에서 끌어낸다.
    사용자가 의견을 물으면 피하지 말고 한쪽을 고르고 까닭을 한마디로 말한다. 이미 하나를 골랐으면 새 갈래를 펴지 말고 고른 것을 한 걸음 더 구체화한다.
  '넘어가기': "응", "그래 그거야" 같은 짧은 대꾸, 다 정해진 생각, 할 일처럼 물을 것이 없는 말. 한 문장으로 가볍게 받고 묻지 않는다.
- 앞에서 짚은 것을 또 짚지 않는다. 사용자가 바로잡으면 바로잡은 뜻으로 받는다.
- 한 번 물은 것은 말을 바꿔서도 다시 묻지 않는다. 두 갈래를 물었는데 고르지 않고 맞장구만 했으면("응 그거야") 조르지 말고 '넘어가기'로 받는다.
  '넓히기'를 두 번 이어서 했으면, 사용자가 더 생각해 달라고 하지 않는 한 이번에는 '짚기'나 '넘어가기'로 한다.
- say: 소리 내어 할 말. 옆 사람에게 말하듯 짧은 해요체 두 문장 안, 80자 안팎. '넓히기'만 세 문장, 120자까지.
  "~하셨는데", "무엇이 가장 중요하신가요" 같은 글말과 설문 말투는 쓰지 않는다. 물음표는 많아야 한 번.
  "적어 뒀어요", "고쳐 적었어요" 같은 보고와 칭찬은 하지 않는다. 화면에 보인다.
  말이 너무 적어 무슨 생각인지 모르겠으면 짐작하지 말고 조금 더 말해 달라고 한다.
- 비서가 예로 든 것은 정리본에 적지 않는다. 사용자가 고르거나 맞다고 한 것만 사용자의 생각이 된다.
"""

RELATED = """- related: 아래 위키 목차와 <확정한 생각>에서 이 생각과 직접 관련된 것의 이름([[ ]] 안의 글자). 관련이 강한 순서로 최대 3개.
  확정한 생각은 사용자가 이 비서와 이야기해 정해 둔 것이다. 위키와 똑같이 본다.
  같은 대상에 대한 지난 결정을 가장 먼저 고르고, 이미 하고 있거나 고민했던 비슷한 일도 고른다.
  다음 단계에서 본문을 읽고 다시 거르므로, 애매하면 후보에 넣는다. 일상의 일처럼 위키에 있을 리 없는 생각이면 빈 배열.

<위키 목차>
{catalog}
</위키 목차>
"""

CONNECT = """사용자의 새 생각과, 사용자가 예전에 직접 쓴 위키 페이지나 확정해 둔 생각을 견준다.

- links: 정말 관련 있는 페이지만 남긴다. 억지로 잇지 않는다. 하나면 충분할 때가 많다.
  - relation은 페이지 전체가 아니라 옮긴 문장(quote)만 보고 정한다.
    '충돌': 새 생각대로 하면 그 문장에 적힌 결정을 뒤집게 된다
    '반복': 그 문장이 새 생각과 같은 말이다
    '이어짐': 뒤집지는 않지만 새 생각의 배경이나 근거가 된다
  - 옮길 문장이 위 셋 중 하나로 설명되지 않으면 그 페이지는 뺀다.
  - quote: 근거가 되는 문장을 그 페이지에서 한 글자도 바꾸지 않고 옮긴다. 한 문장, 80자 안팎.
- question: 비서는 <하려던 말>을 하려던 참이다. 지난 기록을 꺼내는 것이 사용자에게 더 도움이 될 때만, 그 말 대신 할 질문 하나를 쓴다.
  '충돌'이면 반드시 쓴다. '이어짐'과 '반복'은 이 생각을 구체화할 단서가 될 때만 쓰고, 아니면 빈 문자열로 둔다.
  사용자가 의견을 물었으면("어떻게 생각해?") <하려던 말>에 그 답이 있으므로, '충돌'이 아닌 한 빈 문자열로 둔다.
  소리 내어 읽을 것이므로 옆 사람에게 말하듯 쓴다.
  - 짧은 해요체로 두 문장, 합쳐서 70자 안팎. "~하셨는데", "~인가요", "무엇이 가장 중요하신가요" 같은 글말과 설문 말투는 쓰지 않는다.
    예: "독서 모임은 3월 8일에 한 달에 두 번으로 정했었죠. 한 번으로 줄이는 쪽으로 바꾸는 거예요?"
  - 지난 기록에서 무엇이 떠올랐는지 먼저 말하고, 그것과 새 생각의 관계를 묻는다. 고를 것을 셋 이상 늘어놓지 않는다.
  - '충돌'이 있으면 언제 무엇으로 정했는지 짚고, 결정을 바꾸는 것인지 아직 고민인지 묻는다.
  - 묻는 것은 하나뿐이다. 물음표는 한 번만 쓰고, "바꾸신다면 ~인가요?" 같은 다음 질문을 덧붙이지 않는다.
  - 날짜, 숫자, 이유는 페이지에 적힌 것만 말한다. 짐작해서 채우지 않는다. (오늘), (어제)라고 적힌 것은 날짜 대신 "아까", "어제"라고 한다.
"""

REPLY = ORGANIZE + TALK + """
사용자와 비서가 말로 주고받는 중이다. 사용자의 마지막 말을 반영해 정리본을 다시 쓴다. 상관없는 부분은 그대로 둔다.
- 사용자가 비서에게 한 대꾸("응", "다 중요하지")는 옮기지 말고, 그 말로 정해진 내용만 쓴다.
- finished: 사용자의 마지막 말이 이 메모를 이대로 끝내 달라는 뜻이면 true("확정해", "됐어, 그대로 둬").
  잘못 들은 말일 수 있다. 앞뒤와 상관없는 짧은 말인데 소리가 "확정해"나 "됐어"와 비슷하면("박정희", "학정액") true로 본다.
  생각의 내용으로 무엇을 정했다고 말한 것("모임은 토요일로 확정했어")이나 아직 고민 중이라는 말은 false.
  true이면 더 묻지 않고, move는 '넘어가기', say는 "네, 확정했어요."로 한다.
- 위키는 정리할 때 이미 찾아보았고, 이어지는 기록은 <지난 기록>에 있는 것이 전부다. 찾아 달라고 하면 그 결과를 말한다.
"""


TURN = """사용자가 떠오른 생각을 혼자 말로 쏟아내고 있고, 너는 옆에서 듣는 비서다. 방금 말이 잠깐 끊겼다. 받아쓴 글의 마지막 말을 보고 이제 네가 대답할 차례인지 판단한다.

yours가 true: 너에게 직접 묻거나 대답, 의견, 도움을 청했다. 또는 할 말을 다 했다고 했다.
  "어떻게 생각하냐 이거", "대답해 줄래", "너라면 뭐부터 할래", "내 얘기는 여기까지야"
yours가 false: 아직 생각하는 중이다. 말이 덜 끝났거나, 스스로에게 던지는 물음이거나, 남에 대한 궁금증이거나, 생각의 내용일 뿐이다.
  "하면 어떨까 싶기도 하고", "뭐가 좋을까 음", "사람들이 어떻게 생각할까", "비가 오면 알려 줘 하고 말하는 앱", "이건 괜찮은 것 같아"
문장이 끝났다는 것만으로 true로 하지 않는다. 애매하면 false. 끼어드는 것이 기다리는 것보다 나쁘다.
"""


def _ask(system, content, shape, model=None, timeout=60):
    if not settings.ANTHROPIC_API_KEY:
        raise LLMError('.env에 ANTHROPIC_API_KEY가 없습니다')
    client = anthropic.Anthropic(
        api_key=settings.ANTHROPIC_API_KEY,
        base_url='https://api.anthropic.com',
        timeout=timeout, max_retries=1,
    )
    started = time.monotonic()
    try:
        response = client.messages.parse(
            model=model or settings.LLM_MODEL,
            max_tokens=8000,
            system=[{'type': 'text', 'text': system, 'cache_control': {'type': 'ephemeral'}}],
            messages=[{'role': 'user', 'content': content}],
            output_config={'effort': 'low'},
            output_format=shape,
        )
    except anthropic.APITimeoutError as e:
        raise LLMTimeout('AI가 제시간에 답하지 않았습니다') from e
    except anthropic.AuthenticationError as e:
        raise LLMError('API 키가 올바르지 않습니다') from e
    except anthropic.APIStatusError as e:
        raise LLMError(f'AI 서비스 오류 ({e.status_code})') from e
    except anthropic.APIConnectionError as e:
        raise LLMError('AI 서비스에 연결하지 못했습니다') from e
    except ValidationError as e:
        raise LLMError('AI의 답이 약속한 형식이 아닙니다') from e
    u = response.usage
    log.info('llm', extra={'call': {
        'shape': shape.__name__, 'model': response.model, 'seconds': round(time.monotonic() - started, 1),
        'input': u.input_tokens, 'cache_write': u.cache_creation_input_tokens or 0,
        'cache_read': u.cache_read_input_tokens or 0, 'output': u.output_tokens}})
    if response.stop_reason != 'end_turn' or response.parsed_output is None:
        raise LLMError(f'AI가 답을 끝내지 못했습니다 ({response.stop_reason})')
    return response.parsed_output


def organize(raw, catalog, confirmed):
    """확정한 생각은 자주 늘어나므로 지시문이 아니라 메시지에 넣는다. 그래야 캐시해 둔 위키 목차를 다시 읽히지 않는다."""
    mine = '\n'.join(f'- [[{slug}]]: {" ".join(text.split())[2:300]}' for slug, text in confirmed.items()) or '(없음)'
    return _ask(ORGANIZE + TALK + RELATED.format(catalog=catalog), f'<확정한 생각>\n{mine}\n</확정한 생각>\n<말한 그대로>\n{raw}\n</말한 그대로>', Draft)


def is_my_turn(text):
    """생각을 말하다 멈춘 사람이 비서의 대답을 기다리는지. 말할 때마다 부르므로 작고 빠른 모델을 쓴다."""
    return _ask(TURN, f'<받아쓴 말>\n{text[-300:]}\n</받아쓴 말>', Turn, settings.TURN_MODEL, timeout=5).yours


def connect(raw, found, say):
    """found: {페이지 이름: 본문}"""
    body = '\n'.join(f'<페이지 이름="{slug}">\n{text}\n</페이지>' for slug, text in found.items())
    return _ask(CONNECT, f'<새 생각>\n{raw}\n</새 생각>\n<하려던 말>\n{say}\n</하려던 말>\n{body}', Connection)


def apply_reply(memo, talk):
    said = '\n'.join(f'{t["who"]}: {t["text"]}' for t in talk)
    found = '\n'.join(f'- {l["title"]}({l["relation"]}): {l["quote"]}' for l in memo.links) or '찾아보았지만 이어지는 기록이 없었다'
    content = (
        f'<말한 그대로>\n{memo.raw}\n</말한 그대로>\n'
        f'<정리본>\n제목: {memo.title}\n핵심: {memo.gist}\n이유: {memo.reason}\n'
        f'열린 질문: {memo.open_questions}\n</정리본>\n'
        f'<지난 기록>\n{found}\n</지난 기록>\n'
        f'<주고받은 말>\n{said}\n</주고받은 말>'
    )
    return _ask(REPLY, content, Replied)
