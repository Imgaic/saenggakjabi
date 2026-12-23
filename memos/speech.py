"""귀(Whisper)와 입(Supertonic). 둘 다 이 컴퓨터 안에서만 돌고, 소리는 저장하지 않는다."""
import io
import re
import subprocess
import tempfile
import wave
from concurrent.futures import ThreadPoolExecutor
from functools import cache, lru_cache
from pathlib import Path

from django.conf import settings

RATE = 16000                 # 받아쓰기가 받는 소리: 1초에 16,000번 잰 16비트 정수
QUIET = 0.004                # 이보다 작은 소리뿐이면 조용한 것으로 본다
# 조용하거나 잡음뿐일 때 Whisper가 지어내는 말. 이 말만 들렸다면 버린다
MADE_UP = {'감사합니다', '시청해주셔서감사합니다', '구독과좋아요부탁드립니다', '다음영상에서만나요', 'MBC뉴스이덕영입니다'}

# 모델은 만든 스레드에서만 안전하게 쓸 수 있어, 귀와 입에 전담 스레드를 하나씩 둔다
_ear = ThreadPoolExecutor(1, 'ear')
_mouth = ThreadPoolExecutor(1, 'mouth')


class SpeechError(Exception):
    """음성 기능을 쓸 수 없음"""


def _run(pool, work, *args):
    try:
        return pool.submit(work, *args).result(timeout=60)
    except Exception as e:
        raise SpeechError(f'이 컴퓨터의 음성 기능을 쓸 수 없습니다 ({type(e).__name__})') from e


# ---------- 귀 ----------
def _hear(pcm):
    import mlx_whisper
    import numpy as np
    sound = np.frombuffer(pcm, '<i2').astype(np.float32) / 32768
    frames = sound[:len(sound) // 480 * 480].reshape(-1, 480)
    if not len(frames) or np.sqrt((frames ** 2).mean(axis=1)).max() < QUIET:
        return ''
    edge = np.zeros(RATE // 2, np.float32)   # 앞뒤에 여백이 있어야 짧은 말을 덜 틀린다
    result = mlx_whisper.transcribe(
        np.concatenate([edge, sound, edge]), path_or_hf_repo=str(settings.VOICE_DIR / 'whisper-turbo'),
        language='ko', condition_on_previous_text=False)
    return result['text'].strip()


def hear(pcm):
    text = _run(_ear, _hear, pcm)
    return '' if re.sub(r'[\s.,!?]', '', text) in MADE_UP else text


FINISH = re.compile(r'((자|이제|그럼|이거|한번|좀)\s*)*정리(를|\s|좀)*해\s*(줘|주세요|주|봐|줄래|주겠습니다|요)?')
# "지금까지 얘기한 거 정리해서 한번 얘기해 볼래"
SUM_UP = re.compile(r'((음|어|뭐|자|이제|그럼)[\s,]+)*지금까지\s*(얘기|이야기|말)한\s*(거|것|걸)?\s*(를|을)?\s*(좀\s*|한번\s*)?정리(해\s?(줘|봐|줄래|볼래|주세요)|해서\s*(한번\s*|좀\s*)?(얘기|이야기|말)?해\s?(줘|봐|줄래|볼래|주세요))$')
END = r'(됐어|됐어요|됐습니다|됐다|그만|그만할래|그만하자|끝|끝이야|끝내|끝내자|끝낼게|더 없어|더 없어요|(이대로\s*|이걸로\s*|그냥\s*)*(확정|확정해|확정해 ?줘|확정해 ?주세요|확정할게|확정하자|저장해|저장해 ?줘))'
STOP = re.compile(rf'((응|어|음|자|아니|아니야|이제|그럼|네|예|아니요)[\s,.]*)*{END}([\s,.]+{END})*')   # "됐어 됐어"처럼 되풀이해도 된다
TAIL = re.compile(r'(?<=[데다요까고])\s+(이제\s+)?정리해\s?줘$')   # 쉬지 않고 "…좋겠는데 정리해 줘"


def command(text):
    """(명령을 뺀 말, 명령). 마지막 문장 전체가 명령일 때만 명령으로 본다."""
    *before, last = re.split(r'(?<=[.!?])\s+', text.strip())
    bare = re.sub(r'[.,!?]+$', '', last).strip()
    if FINISH.fullmatch(bare):
        return ' '.join(before), 'finish'
    if STOP.fullmatch(bare):
        while before and STOP.fullmatch(re.sub(r'[.,!?]+$', '', before[-1])):   # "됐어. 됐어."
            before.pop()
        return ' '.join(before), 'stop'
    for tail in (TAIL, SUM_UP):
        if tail.search(bare):
            return ' '.join([*before, tail.sub('', bare).strip()]).strip(), 'finish'
    return text.strip(), None


# ---------- 입 ----------
@cache
def _voice():
    from supertonic import TTS
    tts = TTS(model_dir=settings.VOICE_DIR / 'supertonic-3', auto_download=False)
    return tts, tts.get_voice_style(settings.VOICE_NAME)


def _say(text):
    import numpy as np
    tts, style = _voice()
    sound, _ = tts.synthesize(text, voice_style=style, lang='ko')
    out = io.BytesIO()
    with wave.open(out, 'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(tts.sample_rate)
        w.writeframes((np.clip(sound.squeeze(), -1, 1) * 32767).astype('<i2').tobytes())
    return _shrink(out.getvalue())


def _shrink(wav):
    """맥에 들어 있는 변환기로 줄인다. 10초에 900KB가 90KB가 된다"""
    with tempfile.TemporaryDirectory() as tmp:
        before, after = Path(tmp, 'a.wav'), Path(tmp, 'a.m4a')
        before.write_bytes(wav)
        subprocess.run(['/usr/bin/afconvert', '-f', 'm4af', '-d', 'aac', '-b', '64000', before, after],
                       check=True, capture_output=True, timeout=20)
        return after.read_bytes()


@lru_cache(maxsize=32)
def say(text):
    return _run(_mouth, _say, re.sub(r'\s+', ' ', re.sub(r"[^\w\s.,!?~%:-]", ' ', text)).strip())


def warm():
    """처음 말할 때 기다리지 않도록, 대화 화면을 열 때 모델을 미리 올린다"""
    _ear.submit(_hear, bytes(range(256)) * 125)
    _mouth.submit(_voice)
