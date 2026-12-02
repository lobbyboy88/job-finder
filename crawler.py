import json
import os
import re
from datetime import datetime, timezone, timedelta
import requests
import urllib3
from bs4 import BeautifulSoup
from urllib.parse import urljoin

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

INCLUDE_WORDS = ["공무직", "채용", "모집", "기간제", "계약직", "구인", "무기계약", "대체", "직원", "강사"]
EXCLUDE_WORDS = ["합격", "서류전형", "면접", "결과", "취소", "마감", "공개", "도움방", "인력풀", "공고문서"]
WEBAPP_URL = "https://lobbyboy88.github.io/job-finder/"

# ==========================================
# 🤖 AI 추천/제외 기준 (나중에 여기만 고치면 됩니다!)
# ==========================================
AI_CRITERIA = """
- 선호 직군: 사회복지, 전산·IT, 행정·사무, 시설·운전
- 선호 고용형태: 정규직, 공무직, 무기계약직, 임기제 우선 (별점 높게)
- 제외 대상: 청소, 미화, 단순 노무, 방과후/초단기 알바 등
"""

def is_good_job(title):
    has_include = any(word in title for word in INCLUDE_WORDS)
    has_exclude = any(word in title for word in EXCLUDE_WORDS)
    return has_include and not has_exclude

def extract_date(text):
    match = re.search(r"(20\d{2})[-./](\d{2})[-./](\d{2})", text)
    if match:
        return f"{match.group(1)}-{match.group(2)}-{match.group(3)}"
    return ""

def get_candidate_models(api_key):
    url = f"https://generativelanguage.googleapis.com/v1beta/models?key={api_key}"
    stable_flash = []
    other_flash = []
    stable_other = []

    try:
        res = requests.get(url, timeout=10)
        res.raise_for_status()
        models = res.json().get("models", [])
        bad_keywords = ["image", "audio", "tts", "vision", "embedding", "live", "omni", "robotics", "computer-use"]

        for m in models:
            name = m.get("name", "").replace("models/", "")
            methods = m.get("supportedGenerationMethods", [])
            lower = name.lower()

            if "generateContent" not in methods or "gemini" not in lower:
                continue
            if any(x in lower for x in bad_keywords):
                continue

            is_preview = any(x in lower for x in ["preview", "exp", "experimental"])

            if "flash" in lower and not is_preview:
                stable_flash.append(name)
            elif "flash" in lower:
                other_flash.append(name)
            elif not is_preview:
                stable_other.append(name)

        stable_flash.sort(reverse=True)
        other_flash.sort(reverse=True)
        stable_other.sort(reverse=True)

        candidates = stable_flash + stable_other + other_flash
        if candidates:
            return candidates[:5]
    except Exception as e:
        print(f"⚠️ 모델 목록 조회 실패: {e}")

    return ["gemini-2.0-flash", "gemini-2.0-flash-lite", "gemini-1.5-flash"]

def analyze_jobs_with_ai(new_jobs):
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key or not new_jobs:
        return None

    candidates = get_candidate_models(api_key)
    target_jobs = new_jobs[:20]  # 한 번에 최대 20건 분석
    job_list_text = "\n".join(
        [f"{i}. [{j['region']} / {j['org']}] {j['title']}" for i, j in enumerate(target_jobs)]
    )

    prompt = f"""
당신은 평택·안성 지역 공무직/계약직 채용 공고를 분석하는 AI 비서입니다.
아래 [사용자 기준]에 따라 [신규 공고 목록]을 분석해 주세요.

[사용자 기준]
{AI_CRITERIA}

[신규 공고 목록]
{job_list_text}

각 공고에 대해 아래 형식의 JSON 배열로만 응답하세요.
[
  {{
    "index": 0,
    "exclude": false,
    "stars": 5,
    "reason": "사회복지 관련 정규직 공고로 우선 검토 추천 (25자 이내 한 줄 요약)"
  }}
]
- exclude: 제외 대상(청소, 미화, 단기알바 등)에 명확히 해당하면 true, 아니면 false
- stars: 1~5 정수 (선호 직군 + 공무직/정규직이면 5, 선호 직군 기간제면 4, 일반 행정/기타면 3, 관련성 낮으면 1~2)
- reason: 추천 이유 또는 공고 핵심 특징을 25자 이내 한글로 간결하게 작성
"""

    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "responseMimeType": "application/json",
            "temperature": 0.2
        }
    }

    for model_name in candidates:
        print(f"🤖 AI 모델 시도 중: {model_name}")
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={api_key}"
        try:
            res = requests.post(url, json=payload, timeout=30)
            res.raise_for_status()
            data = res.json()
            raw_text = data["candidates"][0]["content"]["parts"][0]["text"]
            ai_results = json.loads(raw_text)

            recommended = []
            excluded_count = 0

            for item in ai_results:
                idx = item.get("index")
                if idx is None or not (0 <= idx < len(target_jobs)):
                    continue
                if item.get("exclude", False):
                    excluded_count += 1
                    continue

                job_copy = target_jobs[idx].copy()
                job_copy["stars"] = max(1, min(5, int(item.get("stars", 3))))
                job_copy["reason"] = item.get("reason", "")
                recommended.append(job_copy)

            recommended.sort(key=lambda x: x["stars"], reverse=True)
            print(f"🤖 AI 분석 완료 ({model_name}): 추천 {len(recommended)}건 / 제외 {excluded_count}건")
            return recommended, excluded_count

        except Exception as e:
            print(f"⚠️ {model_name} 실패, 다음 모델 시도: {e}")

    print("⚠️ 모든 AI 모델 호출 실패 (기존 방식으로 대체 발송)")
    return None

def send_telegram(new_jobs):
    token = os.environ.get("TELEGRAM_TOKEN")
    chat_
