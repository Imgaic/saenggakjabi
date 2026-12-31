"""늘 켜 두는 서버. 이 컴퓨터 안(127.0.0.1)에서만 받고, 폰의 요청은 Tailscale Funnel이 HTTPS로 받아 넘겨 준다."""
import os

from waitress import serve

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')

PORT = int(os.environ.get('PORT') or 8010)

if __name__ == '__main__':
    from config.wsgi import application
    print(f'http://127.0.0.1:{PORT} 에서 받는 중 (끄기: Ctrl+C)', flush=True)
    # 같은 컴퓨터의 Tailscale이 붙인 "원래 HTTPS였다"는 표시만 믿는다
    serve(application, host='127.0.0.1', port=PORT, threads=8,
          trusted_proxy='127.0.0.1', trusted_proxy_headers={'x-forwarded-proto'},
          max_request_body_size=3_000_000)   # 가장 긴 말(40초)이 1.3MB쯤이다
