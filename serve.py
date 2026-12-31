"""늘 켜 두는 서버. 이 컴퓨터 안(127.0.0.1)에서만 받고, 폰의 요청은 Tailscale Funnel이 HTTPS로 받아 넘겨 준다."""
import os
import sys

from waitress import serve

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')

PORT = int(os.environ.get('PORT') or 8010)


def log_to(path):
    """화면 없이 돌 때 모든 출력을 파일에 남긴다. 5MB를 넘으면 켤 때 .old로 옮긴다."""
    if os.path.exists(path) and os.path.getsize(path) > 5_000_000:
        os.replace(path, path + '.old')
    log = sys.stdout = sys.stderr = open(path, 'a', buffering=1, encoding='utf-8')
    os.dup2(log.fileno(), 1)   # 받아쓰기 라이브러리가 직접 쓰는 출력까지 옮긴다
    os.dup2(log.fileno(), 2)


if __name__ == '__main__':
    if len(sys.argv) > 1:
        log_to(sys.argv[1])
    from config.wsgi import application
    print(f'http://127.0.0.1:{PORT} 에서 받는 중 (끄기: Ctrl+C)', flush=True)
    # 같은 컴퓨터의 Tailscale이 붙인 "원래 HTTPS였다"는 표시만 믿는다
    serve(application, host='127.0.0.1', port=PORT, threads=8,
          trusted_proxy='127.0.0.1', trusted_proxy_headers={'x-forwarded-proto'},
          max_request_body_size=3_000_000)   # 가장 긴 말(40초)이 1.3MB쯤이다
