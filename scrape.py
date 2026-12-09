#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import csv
import os
import re
import time
from datetime import datetime, timezone, timedelta
from playwright.sync_api import sync_playwright

# 确保这个链接是最新的
URL = "https://i2.y.qq.com/n3/ocs/template/monthly_star/1Hu2t1/index.html?k=8338bd4d-8114-4248-849e-07ffb3cc6a2b_Yl3yl.Z1twxmk_page&ADTAG=nr_dfb_starpower&searchid=11658094526657496386,&hosteuin=oK6kowEAoK4z7K-5NKvPoeSk7n**"
CSV_FILE = "star_power_top10.csv"
HEADERS = ["时间", "排名", "排名变化", "歌曲", "歌手", "Power指数", "涨幅"]
BEIJING_TZ = timezone(timedelta(hours=8))


def fetch_rendered_text():
    max_retries = 3
    for attempt in range(1, max_retries + 1):
        print(f"尝试加载页面 (第 {attempt}/{max_retries} 次)...")
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
                viewport={"width": 1280, "height": 800}
            )
            # 拦截图片视频等资源加速
            context.route("**/*", lambda route: route.abort() if route.request.resource_type in ["image", "media",
                                                                                                 "font"] else route.continue_())

            page = context.new_page()
            try:
                # 🔥 优化1：等待 networkidle（网络空闲），超时增加到 60 秒
                page.goto(URL, wait_until="networkidle", timeout=60000)

                # 等待数据加载出来
                page.wait_for_timeout(3000)
                text = page.inner_text("body")

                if "Power指数" in text or "梓渝" in text:
                    print("✅ 页面加载成功，数据已获取。")
                    browser.close()
                    return text
                else:
                    print("⚠️ 页面加载了，但未找到数据。可能数据还没渲染出来。")
                    page.wait_for_timeout(3000)
                    text = page.inner_text("body")
                    if "Power指数" in text:
                        browser.close()
                        return text
            except Exception as e:
                print(f"❌ 第 {attempt} 次请求失败: {e}")

            browser.close()
            time.sleep(5)
    return ""


def parse_top10(text):
    if not text:
        return []

    # 把一整段文字按行分开，去掉空白
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    results = []

    # 使用正则匹配，从截图中看，数据一般是：排名(2位数字) -> 歌曲名 -> 歌手名 -> Power指数...
    for i in range(len(lines) - 3):
        # 寻找 01, 02 这种格式的排名
        if re.fullmatch(r"\d{2}", lines[i]):
            rank = int(lines[i])
            song = lines[i + 1]
            artist = lines[i + 2]
            power_line = lines[i + 3]

            # 提取 Power 后面的数字
            m = re.search(r"Power指数[：:]\s*([\d,]+)", power_line)
            if not m:
                # 如果没带逗号，试试直接找数字
                m = re.search(r"Power指数.*?(\d+)", power_line)

            if m:
                power_str = m.group(1).replace(",", "")  # 去掉千分位逗号
                results.append({
                    "rank": rank,
                    "song": song,
                    "artist": artist,
                    "power": int(power_str),
                })

            # 如果找到了 10 条，提前结束
            if len(results) >= 10:
                break

    return results


# ... 后面的 load_last_snapshot 和 main 函数和你原来的代码完全一样，可以直接用 ...

def load_last_snapshot():
    if not os.path.exists(CSV_FILE):
        return {}
    rows = []
    try:
        with open(CSV_FILE, encoding="utf-8-sig") as f:
            rows = list(csv.DictReader(f))
    except UnicodeDecodeError:
        with open(CSV_FILE, encoding="gb18030", errors="ignore") as f:
            rows = list(csv.DictReader(f))
    if not rows:
        return {}
    try:
        last_ts = max(r["时间"] for r in rows if r.get("时间"))
    except Exception:
        return {}
    snapshot = {}
    for r in rows:
        if r.get("时间") == last_ts:
            try:
                snapshot[r["歌曲"]] = {"rank": int(r["排名"]), "power": int(r["Power指数"])}
            except:
                pass
    return snapshot


def main():
    print(f"[{datetime.now(BEIJING_TZ):%Y-%m-%d %H:%M:%S}] 开始抓取...")
    text = fetch_rendered_text()
    current = parse_top10(text)

    if not current:
        print("⚠️ 未解析到任何数据。")
        if not os.path.exists(CSV_FILE):
            with open(CSV_FILE, "w", newline="", encoding="utf-8-sig") as f:
                csv.writer(f).writerow(HEADERS)
        return

    last_snapshot = load_last_snapshot()
    enriched = []
    now_str = datetime.now(BEIJING_TZ).strftime("%Y-%m-%d %H:%M")

    for item in current:
        song = item["song"]
        rank = item["rank"]
        power = item["power"]

        if song in last_snapshot:
            prev = last_snapshot[song]
            rank_change = prev["rank"] - rank
            rank_change_str = f"+{rank_change}" if rank_change > 0 else str(rank_change)
            if rank_change == 0: rank_change_str = "0"

            power_gain = power - prev["power"]
            power_gain_str = f"+{power_gain}" if power_gain > 0 else str(power_gain)
            if power_gain == 0: power_gain_str = "0"
        else:
            rank_change_str = "NEW"
            power_gain_str = "—"

        enriched.append({
            "时间": now_str,
            "排名": rank,
            "排名变化": rank_change_str,
            "歌曲": song,
            "歌手": item["artist"],
            "Power指数": power,
            "涨幅": power_gain_str,
        })

    file_exists = os.path.exists(CSV_FILE) and os.path.getsize(CSV_FILE) > 0
    with open(CSV_FILE, "a", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=HEADERS)
        if not file_exists:
            writer.writeheader()
        writer.writerows(enriched)

    print(f"✅ 成功追加 {len(enriched)} 条数据到 {CSV_FILE}")


if __name__ == "__main__":
    main()