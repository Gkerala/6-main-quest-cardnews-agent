"""Gemini 키 연결 확인. 키 값은 출력하지 않는다.
사용: python -I scripts/check_gemini_key.py [요약이미지.png]
1) 모델 목록  2) 도구 호출 한 번  3) (선택) 이미지 읽기 한 번
"""
import base64
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
BASE = "https://generativelanguage.googleapis.com/v1beta"
ROOT = Path(__file__).resolve().parent.parent


def load_key():
    key = os.environ.get("GEMINI_API_KEY", "")
    env = ROOT / ".env"
    if not key and env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith("GEMINI_API_KEY="):
                key = line.split("=", 1)[1].strip().strip('"').strip("'")
    return key


def call(key, path, body=None):
    req = urllib.request.Request(
        f"{BASE}/{path}",
        data=json.dumps(body).encode() if body else None,
        headers={"x-goog-api-key": key, "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=60) as r:  # 키는 헤더로만 보냄(URL에 넣지 않음)
        return json.load(r)


def pick_model(key):
    names = [m["name"] for m in call(key, "models")["models"]
             if "generateContent" in m.get("supportedGenerationMethods", [])]
    flash = [n for n in names if "flash" in n and "lite" not in n and "image" not in n
             and "tts" not in n and "live" not in n and "preview" not in n and "exp" not in n]
    print(f"모델 {len(names)}개, flash 후보: {flash[:6]}")
    want = os.environ.get("GEMINI_MODEL")
    return want or "models/gemini-flash-latest"  # 자동 고르기는 무료 한도 없는 모델을 고를 수 있음(2026-12-14 429)


def main():
    key = load_key()
    if not key:
        print("키 없음: .env에 GEMINI_API_KEY= 를 넣어 주세요.")
        return 1
    print(f"키 읽음: 앞 3글자 {key[:3]}…, 길이 {len(key)}")
    try:
        model = pick_model(key)
        print(f"사용 모델: {model}")
        tool = {"functionDeclarations": [{
            "name": "get_patch_version", "description": "롤 패치 노트 주소에서 패치 버전을 뽑는다",
            "parameters": {"type": "OBJECT", "properties": {"url": {"type": "STRING"}}, "required": ["url"]}}]}
        r = call(key, f"{model}:generateContent", {
            "contents": [{"role": "user", "parts": [{"text":
                "https://www.leagueoflegends.com/ko-kr/news/game-updates/patch-26-24-notes/ 의 패치 버전을 도구로 확인해"}]}],
            "tools": [tool]})
        parts = r["candidates"][0]["content"]["parts"]
        fc = [p["functionCall"] for p in parts if "functionCall" in p]
        print("도구 호출:", "PASS " + json.dumps(fc[0], ensure_ascii=False) if fc else "FAIL(도구를 안 부름)")
        print("토큰:", r.get("usageMetadata", {}).get("totalTokenCount"))
        if len(sys.argv) > 1:
            img = base64.b64encode(Path(sys.argv[1]).read_bytes()).decode()
            r = call(key, f"{model}:generateContent", {"contents": [{"role": "user", "parts": [
                {"inlineData": {"mimeType": "image/png", "data": img}},
                {"text": "이 롤 패치 요약 이미지에서 구역(하향/상향/체계/신규 등)별 이름을 JSON 객체로만 답해."}]}]})
            print("이미지 읽기 결과:\n" + r["candidates"][0]["content"]["parts"][0]["text"])
            print("토큰:", r.get("usageMetadata", {}).get("totalTokenCount"))
    except urllib.error.HTTPError as e:
        print(f"HTTP {e.code}: {e.read().decode(errors='replace')[:300]}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
