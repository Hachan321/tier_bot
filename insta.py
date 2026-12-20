import base64
import datetime
import hashlib
import itertools
import json
import os
import random
import time

import instaloader
import requests

WEBHOOK = os.environ["DISCORD_WEBHOOK_URL"]
IG_USER = os.environ["IG_USER"]
SESSION_B64 = os.environ["IG_SESSION_B64"]
ACCOUNTS = [
    a.strip().lstrip("@").lower()
    for a in os.environ.get("IG_ACCOUNTS", "").split(",")
    if a.strip()
]
STATE_FILE = "insta_state.json"
SESSION_FILE = "ig_session"


def key(username):
    # 저장소가 공개라서 계정 이름 대신 해시로 저장
    return hashlib.sha1(username.encode()).hexdigest()[:12]


def load_state():
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return {}


def save_state(state):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=1)


def post_webhook(payload):
    for _ in range(3):
        r = requests.post(WEBHOOK, json=payload, timeout=20)
        if r.status_code == 429:
            time.sleep(float(r.json().get("retry_after", 2)) + 0.5)
            continue
        r.raise_for_status()
        return


def send_post(username, profile, p):
    url = f"https://www.instagram.com/p/{p.shortcode}/"
    caption = p.caption or ""
    if len(caption) > 300:
        caption = caption[:300] + "…"
    embed = {
        "title": f"{'🎬' if p.is_video else '📸'} @{username} 새 게시물",
        "url": url,
        "description": caption,
        "color": 0xE1306C,
        "timestamp": p.date_utc.replace(tzinfo=datetime.timezone.utc).isoformat(),
        "author": {"name": profile.full_name or username, "icon_url": profile.profile_pic_url},
        "image": {"url": p.url},
        "footer": {"text": "Instagram"},
    }
    post_webhook({"content": url, "embeds": [embed]})


def fail(state, message):
    print(message)
    if not state.get("_failed"):  # 실패 알림은 한 번만
        post_webhook({"content": f"⚠️ 인스타 확인 실패: {message}\n(복구되면 자동으로 다시 동작해요)"})
        state["_failed"] = True
    save_state(state)


def main():
    if not ACCOUNTS:
        print("IG_ACCOUNTS가 비어 있어요.")
        return

    state = load_state()

    with open(SESSION_FILE, "wb") as f:
        f.write(base64.b64decode(SESSION_B64))

    L = instaloader.Instaloader(
        quiet=True,
        download_pictures=False,
        download_videos=False,
        download_video_thumbnails=False,
        save_metadata=False,
        compress_json=False,
    )

    try:
        L.load_session_from_file(IG_USER, SESSION_FILE)
        if not L.test_login():
            raise RuntimeError("세션이 만료됐거나 인스타가 로그인을 막았어요")
    except Exception as e:
        fail(state, f"로그인 실패 ({e})")
        return

    errors = 0
    for username in ACCOUNTS:
        try:
            profile = instaloader.Profile.from_username(L.context, username)
            posts = list(itertools.islice(profile.get_posts(), 5))
        except Exception as e:
            print(f"{username} 확인 실패: {e}")
            errors += 1
            time.sleep(random.uniform(5, 15))
            continue

        def ts(p):
            return p.date_utc.replace(tzinfo=datetime.timezone.utc).timestamp()

        k = key(username)
        if k not in state:
            # 처음 등록: 기존 게시물은 알리지 않고 기록만
            state[k] = max((ts(p) for p in posts), default=0)
            print(f"{k} 처음 등록")
        else:
            new = sorted((p for p in posts if ts(p) > state[k]), key=ts)
            for p in new:
                send_post(username, profile, p)
                time.sleep(1)
            if new:
                state[k] = ts(new[-1])
                print(f"{k} 새 게시물 {len(new)}개 전송")

        time.sleep(random.uniform(5, 15))

    if errors == len(ACCOUNTS):
        fail(state, "모든 계정 확인에 실패했어요 (인스타가 막았을 수 있어요)")
        return

    state.pop("_failed", None)  # 정상 복구
    save_state(state)


if __name__ == "__main__":
    main()
