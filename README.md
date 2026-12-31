# 생각잡이

말하면서 생각을 정리하는 개인 웹서버. 떠오른 생각을 폰에 대고 두서없이 말하면, 집 컴퓨터의 Django 서버가 원문을 저장하고, 개인 위키에서 관련된 지난 결정을 찾아 소리로 되묻는다. 몇 마디 주고받아 생각이 또렷해지면 확정한다.

2026년 2학기 웹 프로그래밍 기말과제로 만들었다. 왜 이렇게 만들었고 무엇이 안 되는지는 제출한 보고서에 적었다.

## 구조

| 파일 | 맡은 일 |
|---|---|
| `memos/views.py` | 로그인 확인, 입력 검사, 오류를 상태 코드로 바꾸기 |
| `memos/services.py` | 상태 바꾸기, 인용 대조, 저장, 파일로 내보내기 |
| `memos/llm.py` | Claude에 묻고 정해진 형식으로 답 받기 |
| `memos/wiki.py` | 위키 읽기 (쓰기 함수는 없다) |
| `memos/speech.py` | 받아쓰기(Cohere Transcribe 2), 목소리 만들기(Supertonic), 명령어 알아듣기 |
| `memos/static/memos/talk.js` | 마이크, 말 조각 나누기, 언제 보낼지 정하기 |

## 실행

Python 3.13에서 만들었다. `python3 --version`이 그보다 낮으면 먼저 새로 설치한다.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env        # 열어서 아래 값을 채운다
.venv/bin/python manage.py migrate
.venv/bin/python manage.py createsuperuser
.venv/bin/python manage.py test
.venv/bin/python manage.py runserver 8010
```

윈도우(PowerShell)에서는 `python3` 대신 `py -3.13`, `.venv/bin/` 대신 `.venv\Scripts\`를 쓴다. 한글이 깨지면 먼저 `$env:PYTHONUTF8 = "1"`을 실행한다.

`.env`에는 두 가지가 꼭 있어야 한다.

- `ANTHROPIC_API_KEY`: Claude API 키. 없으면 원문만 저장되고 정리는 되지 않는다.
- `DJANGO_SECRET_KEY`: 아래 명령으로 만든다.

```bash
.venv/bin/python -c "from django.core.management.utils import get_random_secret_key as k; print(repr(k()))"
```

`WIKI_DIR`에는 마크다운 위키 폴더를 적는다. `index.md`가 목차, `wiki/` 아래의 `.md` 파일이 페이지다. 비워 두면 지난 기록 없이 동작한다.

## 음성

음성이 없어도 글로는 모두 쓸 수 있다. 그래픽카드 없이 CPU로 돈다. 윈도우 11(i5-9600KF)에서 확인했고, 맥에서는 이 구성을 아직 돌려 보지 않았다. 맥 전용이던 이전 구성(`mlx-whisper`)은 커밋 `2f0b175`에 있다.

```bash
.venv/bin/pip install -r requirements-voice.txt
```

모델 두 개(약 2.8GB)를 받아 한 폴더에 두고, 그 폴더를 `.env`의 `VOICE_DIR`에 적는다. 비워 두면 이 폴더 옆의 `voice-lab/models`를 본다.

| 둘 곳 | Hugging Face |
|---|---|
| `asr/cohere-transcribe-2.0-Q8_0.gguf` | `handy-computer/cohere-transcribe-2.0-gguf` |
| `supertonic-3/` | `Supertone/supertonic-3` |

## 늘 켜 두고 폰으로 쓰기

`runserver`는 고치면서 볼 때만 쓰고, 늘 켜 둘 때는 `serve.py`(Waitress)로 켠다.

```bash
.venv/bin/python serve.py              # 기록을 파일로 남기려면 뒤에 server.log
```

폰의 브라우저는 HTTPS 주소에서만 마이크를 켜 준다. 폰용 HTTPS 주소를 만들어 `.env`의 `EXTRA_HOSTS`에 적고 `DEBUG`를 비운다. `serve.py`는 이 컴퓨터 안(127.0.0.1:8010)에서만 받으므로, HTTPS로 받아 넘겨 주는 프로그램(예: Tailscale Serve나 Funnel)이 따로 있어야 한다.

혼자 쓰는 서버라 로그인은 비밀번호만 받고, `createsuperuser`로 만든 첫 계정과 견준다. 주소를 인터넷에 공개한다면 비밀번호를 길고 추측할 수 없게 정한다(`manage.py newpassword`를 실행하면 무작위로 만들어 바꾼 뒤 한 번 보여 준다). 한 번 로그인하면 90일 동안 유지된다. 다섯 번 틀리면 15분 동안 막힌다. 바로 풀려면 `manage.py axes_reset`을 실행한다.

윈도우에서는 작업 스케줄러에 `serve.py server.log`를 등록해 둔다. 부팅할 때와 1분마다 실행하고, 이미 돌고 있으면 새로 켜지 않게 하면(`IgnoreNew`) 서버가 꺼져도 1분 안에 다시 켜진다. 코드를 고친 뒤에는 `schtasks /end /tn saenggakjabi`로 끄면 새 코드로 다시 켜진다.

## 아직 안 되는 것

- 짧은 말("확정해", "됐어")은 잘못 들을 때가 있다.
- 컴퓨터를 켤 때 서버가 저절로 켜지게 하는 설정은 아직 없다.
