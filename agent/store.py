#!/usr/bin/env python3
"""
store.py — エージェントの「覚え書き」と画像の置き場（Supabase Storage）

なぜリポジトリに置かないか:
  見張りエージェントと SNS エージェントは毎日動く。覚え書き（どのお知らせを見たか・何を投稿したか）を
  main にコミットすると、そのたびに Vercel の本番ビルドが走る。中身はサイトに関係ないので、
  Supabase Storage に置いてビルドを起こさない。

置き場（どちらも初回に自動で作る）:
  agent-state  非公開。覚え書きの JSON（guardian/state.json、sns/history.json）
  sns-images   公開。SNS に載せる画像（Threads は画像を「公開URL」で渡す決まりのため）

必要な環境変数（既存の Secrets をそのまま使う）:
  SUPABASE_URL または NEXT_PUBLIC_SUPABASE_URL
  SUPABASE_SERVICE_KEY（無ければ SUPABASE_KEY）
どちらも無いときは agent/out/store/ に置く（手元の試し用。Actions では毎回消える）。
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import requests

STATE_BUCKET = "agent-state"
IMAGE_BUCKET = "sns-images"
LOCAL_DIR = Path(__file__).resolve().parent / "out" / "store"


def _env() -> tuple[str, str]:
    url = (os.environ.get("SUPABASE_URL") or os.environ.get("NEXT_PUBLIC_SUPABASE_URL") or "").rstrip("/")
    key = os.environ.get("SUPABASE_SERVICE_KEY") or os.environ.get("SUPABASE_KEY") or ""
    return url, key


def remote() -> bool:
    url, key = _env()
    return bool(url and key)


def _headers(extra: dict | None = None) -> dict:
    _, key = _env()
    h = {"apikey": key, "Authorization": f"Bearer {key}"}
    h.update(extra or {})
    return h


_bucket_ready: set[str] = set()


def _ensure_bucket(name: str, public: bool) -> None:
    if name in _bucket_ready:
        return
    url, _ = _env()
    r = requests.post(f"{url}/storage/v1/bucket", headers=_headers({"Content-Type": "application/json"}),
                      json={"id": name, "name": name, "public": public}, timeout=30)
    # 200=作った / 400・409=すでにある。それ以外は権限不足など
    if r.status_code not in (200, 201, 400, 409):
        print(f"[store] 置き場 {name} を用意できなかった: HTTP {r.status_code} {r.text[:200]}", file=sys.stderr)
    _bucket_ready.add(name)


def get_json(key: str, default):
    """覚え書きを読む。無ければ default"""
    if not remote():
        p = LOCAL_DIR / key
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return default
    url, _ = _env()
    _ensure_bucket(STATE_BUCKET, public=False)
    # 「まだ無い」（400/404）だけ default を返す。通信の失敗などで読めなかったときは止める
    # （読めなかったのに「初回」として進むと、覚え書きを空で上書きしてしまうため）
    last = ""
    for attempt in range(3):
        try:
            r = requests.get(f"{url}/storage/v1/object/{STATE_BUCKET}/{key}", headers=_headers(), timeout=30)
            if r.status_code == 200:
                return r.json()
            if r.status_code in (400, 404):
                return default
            last = f"HTTP {r.status_code} {r.text[:120]}"
        except (requests.RequestException, ValueError) as e:
            last = str(e)
        time.sleep(3 * (attempt + 1))
    raise RuntimeError(f"覚え書き {key} を読めませんでした（{last}）。Supabase の状態と SUPABASE_SERVICE_KEY を確認してください")


def put_json(key: str, data) -> bool:
    """覚え書きを書く"""
    body = json.dumps(data, ensure_ascii=False, indent=1).encode("utf-8")
    if not remote():
        p = LOCAL_DIR / key
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(body)
        return True
    url, _ = _env()
    _ensure_bucket(STATE_BUCKET, public=False)
    try:
        r = requests.post(f"{url}/storage/v1/object/{STATE_BUCKET}/{key}", data=body, timeout=60,
                          headers=_headers({"Content-Type": "application/json", "x-upsert": "true"}))
        if r.status_code in (200, 201):
            return True
        print(f"[store] {key} を書けなかった: HTTP {r.status_code} {r.text[:200]}", file=sys.stderr)
    except requests.RequestException as e:
        print(f"[store] {key} を書けなかった: {e}", file=sys.stderr)
    return False


def put_image(key: str, data: bytes, content_type: str = "image/png") -> str | None:
    """画像を公開の置き場に上げて、公開URLを返す（置き場が無い・失敗したときは None）"""
    if not remote():
        return None
    url, _ = _env()
    _ensure_bucket(IMAGE_BUCKET, public=True)
    try:
        r = requests.post(f"{url}/storage/v1/object/{IMAGE_BUCKET}/{key}", data=data, timeout=120,
                          headers=_headers({"Content-Type": content_type, "x-upsert": "true"}))
        if r.status_code in (200, 201):
            return f"{url}/storage/v1/object/public/{IMAGE_BUCKET}/{key}"
        print(f"[store] 画像 {key} を上げられなかった: HTTP {r.status_code} {r.text[:200]}", file=sys.stderr)
    except requests.RequestException as e:
        print(f"[store] 画像 {key} を上げられなかった: {e}", file=sys.stderr)
    return None
