# -*- coding: utf-8 -*-
"""抖音视频提取器（无水印）

原理: headless Chromium 打开分享链接, 通过抖音 acrawler 反爬挑战后,
从页面数据里取无水印视频地址直接下载。
策略1: 拦截 aweme/detail 接口 JSON (标题 + 最高码率)
策略2: 兜底拦截 douyinvod 播放流 (选 br 最大的)
用法: python extractor.py "整段分享文本或链接"
"""
import json
import os
import re
import sys
import time

import requests
from playwright.sync_api import sync_playwright

SAVE_DIR = os.path.join(os.path.expanduser("~"), "Downloads", "抖音提取")
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36")


def extract_url(text):
    m = re.search(r"https?://[a-zA-Z0-9./?=_&%#\-]+", text)
    return m.group(0) if m else None


def clean_name(name, max_len=80):
    name = re.sub(r'[\\/:*?"<>|\r\n\t]', "_", name).strip()
    return name[:max_len] if name else "video"


def parse_detail(body):
    """从 aweme/detail 响应里挖标题 + 无水印视频地址(取最高码率)。"""
    d = json.loads(body)
    item = d.get("aweme_detail")
    if not item:
        return None
    video = item.get("video") or {}
    best = None
    for br in video.get("bit_rate") or []:
        lst = (br.get("play_addr") or {}).get("url_list") or []
        if lst:
            k = br.get("bit_rate", 0)
            if best is None or k > best[0]:
                best = (k, lst[0])
    if best is None:
        lst = (video.get("play_addr") or {}).get("url_list") or []
        if lst:
            best = (0, lst[0])
    if best is None:
        return None
    # playwm = 带水印, 换 play 拿无水印
    url = best[1].replace("playwm", "play")
    return {"desc": item.get("desc") or "", "url": url,
            "aweme_id": item.get("aweme_id", "")}


def parse_stream_br(u):
    """从 douyinvod 播放流 URL 里取码率 br。"""
    m = re.search(r"br=(\d+)", u)
    return int(m.group(1)) if m else 0


def fetch(url):
    """返回 info 字典或 None。"""
    detail_body = [None]
    streams = {}
    page_title = [""]

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context(
            user_agent=UA,
            viewport={"width": 1280, "height": 800},
            locale="zh-CN",
        )
        page = ctx.new_page()

        def on_response(resp):
            try:
                u = resp.url
                if resp.status not in (200, 206):
                    return
                if ("aweme/v1/web/aweme/detail" in u and "aweme_id=" in u
                        and not detail_body[0]):
                    detail_body[0] = resp.text()
                elif "douyinvod.com" in u and "/video/tos/" in u:
                    if u not in streams:
                        streams[u] = parse_stream_br(u)
            except Exception:
                pass

        page.on("response", on_response)
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=40000)
        except Exception:
            pass

        t0 = time.time()
        while time.time() - t0 < 50:
            if detail_body[0] or streams:
                # 有数据后再多等 8 秒, 让更高码率流都发出来
                extra = time.time()
                while time.time() - extra < 8:
                    time.sleep(0.5)
                break
            time.sleep(1)
        try:
            page_title[0] = page.title()
        except Exception:
            pass
        browser.close()

    # 策略1: detail JSON
    if detail_body[0]:
        info = parse_detail(detail_body[0])
        if info:
            info["src"] = "detail"
            return info
    # 策略2: 播放流
    if streams:
        best_u = max(streams, key=lambda u: streams[u])
        clean = re.sub(r"&range=\d+-\d+", "", best_u)
        title = page_title[0].replace(" - 抖音", "").strip()
        return {"desc": title, "url": clean, "aweme_id": "", "src": "stream"}
    return None


def download(info):
    os.makedirs(SAVE_DIR, exist_ok=True)
    suffix = f" [{info['aweme_id']}]" if info["aweme_id"] else ""
    fname = f"{clean_name(info['desc'])}{suffix}.mp4"
    path = os.path.join(SAVE_DIR, fname)
    headers = {"User-Agent": UA, "Referer": "https://www.douyin.com/"}
    with requests.get(info["url"], headers=headers, stream=True, timeout=60) as r:
        r.raise_for_status()
        total = int(r.headers.get("Content-Length") or 0)
        done = 0
        with open(path, "wb") as f:
            for chunk in r.iter_content(1 << 20):
                f.write(chunk)
                done += len(chunk)
                if total:
                    pct = done * 100 // total
                    print(f"\r  下载中 {done / 1048576:.1f}MB / {total / 1048576:.1f}MB "
                          f"({pct}%)", end="")
        print()
    size = os.path.getsize(path)
    if size < 10000:
        os.remove(path)
        print("[失败] 下载文件异常小，可能链接已过期")
        return None
    print(f"[完成] {fname}  ({size / 1048576:.1f}MB)")
    print(f"位置: {SAVE_DIR}")
    return path


def main():
    raw = " ".join(sys.argv[1:]).strip()
    if not raw:
        print("请粘贴抖音分享内容或链接")
        return 1
    url = extract_url(raw)
    if not url:
        print("[失败] 没从粘贴内容里找到链接，请重新复制")
        return 1
    print(f"链接: {url}")
    print("正在获取视频信息（约 10-30 秒）...")
    info = fetch(url)
    if not info:
        print("[失败] 未能获取视频。可能原因: 链接失效/私密视频/图文作品/风控，稍后重试")
        return 1
    if info["desc"]:
        print(f"标题: {info['desc'][:60]}")
    print(f"来源: {info['src']}  开始下载...")
    path = download(info)
    return 0 if path else 1


if __name__ == "__main__":
    sys.exit(main())
