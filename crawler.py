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

def get_available_flash_model(api_key):
    url = f"https://generativelanguage.googleapis.com/v1beta/models?key={api_key}"
    try:
        res = requests.get(url, timeout=10)
        res.raise_for_status()
        models = res.json().get("models", [])
        preferred = []
        fallback = []
        for m in models:
            name = m.get("name", "").replace("models/", "")
            methods = m.get("supportedGenerationMethods", [])
            if "generateContent" not in methods or "gemini" not in name.lower():
                continue
            if any(x in name.lower() for x in ["image", "audio", "tts", "vision", "embedding"]):
                continue
            if "flash" in name.lower():
                preferred.append(name)
            else:
                fallback.append(name)

        if preferred:
            preferred.sort(reverse=True)
            return preferred[0]
        if fallback:
            fallback.sort(reverse=True)
            return fallback[0]
    except Exception as e:
        print(f"⚠️ 모델 목록 조회 실패: {e}")
    return "gemini-2.0-flash"

def analyze_jobs_with_ai(new_jobs):
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key or not new_jobs:
        return None

    model_name = get_available_flash_model(api_key)
    print(f"🤖 선택된 AI 모델: {model_name}")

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

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={api_key}"
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "responseMimeType": "application/json",
            "temperature": 0.2
        }
    }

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

        # 별점 높은 순으로 정렬
        recommended.sort(key=lambda x: x["stars"], reverse=True)
        print(f"🤖 AI 분석 완료: 추천 {len(recommended)}건 / 제외 {excluded_count}건")
        return recommended, excluded_count

    except Exception as e:
        print(f"⚠️ AI 분석 실패 (기존 방식으로 대체 발송): {e}")
        return None

def send_telegram(new_jobs):
    token = os.environ.get("TELEGRAM_TOKEN")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID")
    if not token or not chat_id or not new_jobs:
        return

    ai_output = analyze_jobs_with_ai(new_jobs)

    if ai_output is not None:
        recommended, excluded_count = ai_output
        if not recommended:
            print(f"🧹 신규 공고 {len(new_jobs)}건이 모두 제외 조건에 해당해 텔레그램 알림을 생략합니다.")
            return

        header = f"🤖 평택·안성 AI 맞춤 공고 브리핑 ({len(recommended)}건)"
        if excluded_count > 0:
            header += f"\n(청소·단기 등 {excluded_count}건 자동 제외됨)"
        lines = [header]

        for job in recommended[:10]:
            star_str = "⭐" * job["stars"]
            lines.append(
                f"{star_str} [{job['region']} / {job['org']}]\n"
                f"{job['title']}\n"
                f"💡 {job['reason']}\n"
                f"👉 {job['link']}"
            )

        if len(recommended) > 10:
            lines.append(f"...외 추천 공고 {len(recommended) - 10}건 더 있음")
    else:
        # AI 오류 시 기존 방식으로 안전하게 발송
        lines = [f"📢 평택·안성 새 공고 {len(new_jobs)}건 도착!"]
        for job in new_jobs[:10]:
            lines.append(f"• [{job['region']} / {job['org']}]\n  {job['title']}\n  👉 {job['link']}")
        if len(new_jobs) > 10:
            lines.append(f"...외 {len(new_jobs) - 10}건 더 있음")

    lines.append(f"📱 전체 보기: {WEBAPP_URL}")
    text = "\n\n".join(lines)

    url = f"https://api.telegram.org/bot{token}/sendMessage"
    try:
        requests.post(url, data={"chat_id": chat_id, "text": text, "disable_web_page_preview": True}, timeout=10)
        print("📨 텔레그램 알림 발송 완료!")
    except Exception as e:
        print(f"❌ 텔레그램 발송 실패: {e}")

def parse_rows(rows, site, seen_titles):
    found = []
    for row in rows:
        a = row.find("a") if row.name != "a" else row
        if not a:
            continue

        title = " ".join(a.get_text().split())
        href = a.get("href", "")

        if len(title) < 6 or title in seen_titles:
            continue

        if is_good_job(title):
            seen_titles.add(title)
            date = extract_date(row.get_text())

            if href.startswith("javascript") or href.startswith("#") or not href:
                link = site["url"]
            else:
                link = urljoin(site["url"], href)

            found.append({
                "region": site["region"],
                "org": site["org"],
                "title": title,
                "date": date,
                "link": link
            })
    return found

def crawl():
    old_keys = set()
    if os.path.exists("jobs.json"):
        try:
            with open("jobs.json", "r", encoding="utf-8") as f:
                raw = json.load(f)
                old_jobs = raw["jobs"] if isinstance(raw, dict) else raw
                old_keys = {(j["org"], j["title"]) for j in old_jobs}
        except Exception:
            pass

    with open("sites.json", "r", encoding="utf-8") as f:
        sites = json.load(f)

    results = []
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    }

    for site in sites:
        print(f"🔎 [{site['region']}] {site['org']} 확인 중...")
        try:
            res = requests.get(site["url"], headers=headers, timeout=15, verify=False)
            res.encoding = res.apparent_encoding
            soup = BeautifulSoup(res.text, "html.parser")

            seen_titles = set()
            selector = site.get("selector", "tbody tr")

            rows = soup.select(selector)
            site_jobs = parse_rows(rows, site, seen_titles)

            if len(site_jobs) == 0:
                alt_rows = soup.select("ul li, .board_list tr, .list_box li, .bbs_list tr")
                site_jobs = parse_rows(alt_rows, site, seen_titles)

            results.extend(site_jobs)
            print(f"   👉 {len(site_jobs)}개 수집 성공" if site_jobs else "   ⚠️ 0개 수집")

        except Exception as e:
            print(f"   ❌ 에러 발생 ({site['org']}): {e}")

    results.sort(key=lambda x: x["date"], reverse=True)
    new_jobs = [j for j in results if (j["org"], j["title"]) not in old_keys]

    # 한국 시간(KST) 기준 업데이트 시각 기록
    kst = timezone(timedelta(hours=9))
    updated_at = datetime.now(kst).strftime("%Y-%m-%d %H:%M")

    payload = {
        "updated_at": updated_at,
        "jobs": results
    }

    with open("jobs.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    print(f"\n✅ 전체 완료! 총 {len(results)}개 저장 (신규 {len(new_jobs)}개) - {updated_at}")

    if old_keys and new_jobs:
        send_telegram(new_jobs)

if __name__ == "__main__":
    crawl()
