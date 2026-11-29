import json
import re
import requests
import urllib3
from bs4 import BeautifulSoup
from urllib.parse import urljoin

# SSL 경고 메시지 숨기기 (평택도시공사 등 관공서 인증서 우회용)
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

INCLUDE_WORDS = ["공무직", "채용", "모집", "기간제", "계약직", "구인", "무기계약", "대체", "직원", "강사"]
EXCLUDE_WORDS = ["합격", "서류전형", "면접", "결과", "취소", "마감", "공개", "도움방", "인력풀", "공고문서"]

def is_good_job(title):
    has_include = any(word in title for word in INCLUDE_WORDS)
    has_exclude = any(word in title for word in EXCLUDE_WORDS)
    return has_include and not has_exclude

def extract_date(text):
    match = re.search(r"(20\d{2})[-./](\d{2})[-./](\d{2})", text)
    if match:
        return f"{match.group(1)}-{match.group(2)}-{match.group(3)}"
    return ""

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
    with open("sites.json", "r", encoding="utf-8") as f:
        sites = json.load(f)

    results = []
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    }

    for site in sites:
        print(f"🔎 [{site['region']}] {site['org']} 확인 중...")
        try:
            # verify=False 추가로 SSL 인증서 에러 해결
            res = requests.get(site["url"], headers=headers, timeout=15, verify=False)
            res.encoding = res.apparent_encoding
            soup = BeautifulSoup(res.text, "html.parser")

            seen_titles = set()
            selector = site.get("selector", "tbody tr")

            # 1차 시도: 기본 표(tbody tr) 탐색
            rows = soup.select(selector)
            site_jobs = parse_rows(rows, site, seen_titles)

            # 2차 시도: 표에서 0개면 리스트(li)나 게시판 영역에서 재탐색
            if len(site_jobs) == 0:
                alt_rows = soup.select("ul li, .board_list tr, .list_box li, .bbs_list tr")
                site_jobs = parse_rows(alt_rows, site, seen_titles)

            results.extend(site_jobs)

            if len(site_jobs) == 0:
                print(f"   ⚠️ 0개 수집 (자바스크립트 로딩 게시판일 수 있음)")
            else:
                print(f"   👉 {len(site_jobs)}개 수집 성공")

        except Exception as e:
            print(f"   ❌ 에러 발생 ({site['org']}): {e}")

    results.sort(key=lambda x: x["date"], reverse=True)

    with open("jobs.json", "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)

    print(f"\n✅ 전체 완료! 총 {len(results)}개의 공고를 저장했습니다.")

if __name__ == "__main__":
    crawl()