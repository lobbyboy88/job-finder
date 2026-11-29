import json
import re
import requests
from bs4 import BeautifulSoup
from urllib.parse import urljoin

# 1. 단어장 (메뉴성 단어를 제외 목록에 추가)
INCLUDE_WORDS = ["공무직", "채용", "모집", "기간제", "계약직", "구인", "무기계약", "대체"]
EXCLUDE_WORDS = ["합격", "서류전형", "면접", "결과", "취소", "마감", "공개", "도움방", "인력풀"]

SITES = [
    {
        "region": "안성",
        "org": "안성시시설관리공단",
        "url": "https://www.asimc.or.kr/portal/contents.do?mid=0302000000",
    },
    {
        "region": "평택",
        "org": "평택교육지원청",
        "url": "https://yongi-m.goept.kr/goept/na/ntt/selectNttList.do?mi=10064&bbsId=10077",
    },
]

def is_good_job(title):
    has_include = any(word in title for word in INCLUDE_WORDS)
    has_exclude = any(word in title for word in EXCLUDE_WORDS)
    return has_include and not has_exclude

def extract_date(text):
    # 글 줄 안에서 2026-11-29, 2026.11.29, 2026/11/29 형태를 찾아 YYYY-MM-DD로 통일
    match = re.search(r"(20\d{2})[-./](\d{2})[-./](\d{2})", text)
    if match:
        return f"{match.group(1)}-{match.group(2)}-{match.group(3)}"
    return ""

def crawl():
    results = []
    headers = {"User-Agent": "Mozilla/5.0"}

    for site in SITES:
        print(f"🔎 [{site['region']}] {site['org']} 확인 중...")
        try:
            res = requests.get(site["url"], headers=headers, timeout=10)
            res.encoding = res.apparent_encoding
            soup = BeautifulSoup(res.text, "html.parser")

            # 핵심 변경: 전체 페이지가 아니라 게시판 표(tbody tr) 안쪽만 탐색!
            rows = soup.select("tbody tr")
            if not rows:
                rows = soup.find_all("tr")  # tbody가 없는 사이트 대비

            seen_titles = set()
            for row in rows:
                a = row.find("a")
                if not a:
                    continue

                title = " ".join(a.get_text().split())
                href = a.get("href", "")

                if len(title) < 6 or title in seen_titles:
                    continue

                if is_good_job(title):
                    seen_titles.add(title)
                    date = extract_date(row.get_text())  # 같은 줄(tr)에서 날짜 추출

                    if href.startswith("javascript") or href == "#" or not href:
                        link = site["url"]
                    else:
                        link = urljoin(site["url"], href)

                    results.append({
                        "region": site["region"],
                        "org": site["org"],
                        "title": title,
                        "date": date,
                        "link": link
                    })
        except Exception as e:
            print(f"❌ 에러 발생 ({site['org']}): {e}")

    # 핵심 변경: 날짜 기준 최신순 정렬 (날짜가 없는 글은 맨 아래로)
    results.sort(key=lambda x: x["date"], reverse=True)

    with open("jobs.json", "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)

    print(f"✅ 완료! 노이즈를 제거하고 총 {len(results)}개의 공고를 최신순으로 저장했습니다.")

if __name__ == "__main__":
    crawl()