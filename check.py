import html
import json
import os
import re
import time

import feedparser
import requests

WEBHOOK = os.environ["DISCORD_WEBHOOK_URL"]
FEEDS_FILE = "feeds.txt"
STATE_FILE = "state.json"
MAX_PER_RUN = 5  # 한 번에 너무 많이 올라오는 것 방지
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; blog-to-discord/1.0)"}


def load_state():
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return {}


def save_state(state):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=1)


def clean(text, limit=250):
    text = html.unescape(re.sub(r"<[^>]+>", " ", text or ""))
    text = re.sub(r"\s+", " ", text).strip()
    return text[:limit] + ("…" if len(text) > limit else "")


def send(feed_title, entry):
    link = entry.get("link", "")
    embed = {
        "title": clean(entry.get("title", "새 글"), 250),
        "url": link,
        "description": clean(entry.get("summary", "")),
        "color": 0x2D7FF9,
        "footer": {"text": feed_title},
    }
    for _ in range(3):
        r = requests.post(WEBHOOK, json={"content": link, "embeds": [embed]}, timeout=20)
        if r.status_code == 429:  # 디스코드 속도 제한
            time.sleep(float(r.json().get("retry_after", 2)) + 0.5)
            continue
        r.raise_for_status()
        return
    print("전송 실패(속도 제한):", link)


def main():
    state = load_state()
    with open(FEEDS_FILE, encoding="utf-8") as f:
        urls = [l.strip() for l in f if l.strip() and not l.startswith("#")]

    for url in urls:
        try:
            resp = requests.get(url, headers=HEADERS, timeout=30)
            resp.raise_for_status()
            feed = feedparser.parse(resp.content)
        except Exception as e:
            print(f"{url} 가져오기 실패: {e}")
            continue

        entries = feed.entries
        ids = [e.get("id") or e.get("link") for e in entries]
        feed_title = feed.feed.get("title", url)

        if url not in state:
            # 처음 등록한 피드: 기존 글은 알리지 않고 기록만 함
            state[url] = ids
            print(f"{url} 처음 등록 - 기존 글 {len(ids)}개는 알리지 않음")
            continue

        seen = set(state[url])
        new = [e for e, i in zip(entries, ids) if i and i not in seen]
        for e in reversed(new[:MAX_PER_RUN]):  # 오래된 글부터 전송
            send(feed_title, e)
            time.sleep(1)
            print("전송:", e.get("link"))

        # 최근 글 200개까지만 기억
        state[url] = (ids + state[url])[:200] if new else state[url]
        state[url] = list(dict.fromkeys(state[url]))[:200]

    save_state(state)


if __name__ == "__main__":
    main()
