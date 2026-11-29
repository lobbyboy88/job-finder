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

def is_good_job(title):
    has_include = any(word in title for word in INCLUDE_WORDS)
    has_exclude = any(word in title for word in EXCLUDE_WORDS)
    return has_include and not has_exclude

def extract_date(text):
    match = re.search(r"(20\d{2})[-./](\d{2})[-./](\d{2})", text)
    if match:
        return f"{match.group(1)}-{match.group(2)}-{match.group(3)}"
    return ""

def send_telegram(new_jobs):
    token = os.environ.get("TELEGRAM_TOKEN")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID")
    if not token or not chat_id or not new_jobs:
        return

    lines = [f"📢 평택·안성 새 공고 {len(new_jobs)}건 도착!\n"]
    for job in new_jobs[:10]:
        lines.append(f"• [{job['region']} / {job['org']}]\n  {job['title']}\n  👉 {job['link']}")

    if len(new_jobs) > 10:
        lines.append(f"\n...외 {len(new_jobs) - 10}건 더 있음")

    lines.append(f"\n📱 전체 보기: {WEBAPP_URL}")
    text = "\n\n".join(lines)

    url = f"https://api.telegram.org/bot{token}/sendMessage"
    try:
        requests.post(url, data={"chat_id": chat_id, "text": text, "disable_web_page_preview": True}, timeout=10)
        print(f"📨 텔레그램으로 새 공고 {len(new_jobs)}건 알림 발송 완료!")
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