"""OpenAI 키가 지금 쓸 수 있는지 확인한다. 키 값은 출력하지 않는다.

키는 환경 변수 OPENAI_API_KEY 또는 이 폴더 상위의 .env 에서 읽는다.
실행: python -I scripts/check_openai_key.py [모델]
"""
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

API = "https://api.openai.com/v1"
DEFAULT_MODEL = "gpt-4o-mini"


def load_key():
    key = os.environ.get("OPENAI_API_KEY", "").strip()
    if key:
        return key, "환경 변수"
    env = Path(__file__).resolve().parent.parent / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            name, _, value = line.partition("=")
            if name.strip() == "OPENAI_API_KEY" and value.strip():
                return value.strip().strip('"').strip("'"), ".env"
    return "", ""


def call(method, path, key, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(API + path, data=data, method=method, headers={
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
    })
    try:
        with urllib.request.urlopen(req, timeout=30) as res:
            return res.status, json.loads(res.read())
    except urllib.error.HTTPError as e:
        try:
            err = json.loads(e.read()).get("error", {})
        except ValueError:
            err = {}
        return e.code, {"error": err}
    except urllib.error.URLError as e:
        return 0, {"error": {"message": f"네트워크 오류: {e.reason}"}}


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    key, source = load_key()
    if not key:
        print("키 없음: OPENAI_API_KEY 환경 변수나 .env 를 설정하세요.")
        return 1
    print(f"키 출처: {source} (앞 3자 {key[:3]}…, 길이 {len(key)})")

    status, body = call("GET", "/models", key)
    if status != 200:
        e = body["error"]
        print(f"[1] 모델 목록 실패: HTTP {status} {e.get('code') or ''} {e.get('message', '')[:200]}")
        return 1
    ids = sorted(m["id"] for m in body.get("data", []))
    chat_ids = [i for i in ids if i.startswith(("gpt-", "o1", "o3", "o4"))]
    print(f"[1] 모델 목록 성공: 전체 {len(ids)}개, 대화용 예시 {chat_ids[:12]}")

    model = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_MODEL
    tool = {"type": "function", "function": {
        "name": "get_patch_version",
        "description": "현재 롤 패치 버전을 돌려준다.",
        "parameters": {"type": "object", "properties": {}, "required": []},
    }}
    status, body = call("POST", "/chat/completions", key, {
        "model": model,
        "messages": [{"role": "user", "content": "현재 패치 버전을 도구로 확인해."}],
        "tools": [tool],
        "max_completion_tokens": 50,
    })
    if status != 200:
        e = body["error"]
        print(f"[2] {model} 호출 실패: HTTP {status} {e.get('code') or ''} {e.get('message', '')[:200]}")
        return 1
    msg = body["choices"][0]["message"]
    calls = [c["function"]["name"] for c in msg.get("tool_calls") or []]
    usage = body.get("usage", {})
    print(f"[2] {model} 호출 성공: 도구 호출 {calls or '없음'}, 토큰 {usage.get('total_tokens')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
