import json
import time
import csv
import urllib.parse
import urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path

# ========= 配置区 =========
# 填入你最新的 Cookie
COOKIE_STR = (
    "SCF=Aot_4CpZUVWBpDDyh_dIlwpce-muifR3ET4lLCy9o3PRHGFVna3c8BWCB05xu7MVcqhb-zzrvtXl9dU07vJs-lo.; "
    "SUB=_2A25GJiqbDeRhGeBK7lYW9CrJyzyIHXVlWiJTrDV8PUNbmtAbLWnckW9NR5GMsYhVxXkOqgFvgGMXsEJdVy6d74ru; "
    "SUBP=0033WrSXqPxfM725Ws9jqgMF55529P9D9WhWHdVbEk8QWz4uso2h_1UX5JpX5KzhUgL.FoqXSKBNShBfeh52dJLoIXnLxK-L1h-LB.zLxKBLB.2L1hqLxK-L12BL1h2LxKBLBonL1h.LxK-L12qLB-2LxK-LBo5L12qLxK.LB.zL1K2LxKML12eLB-zt; "
    "ALF=02_1800005581; "
    "WBPSESS=73eypjz27CSvURqjcEcTJi7mtec695GqerfKQBUAe2FayWzjx-WA1oFDHUABRAZWXB2WMw3MUEJkkxE-iaO3tn6jCCMRGfomJp9UZY2tpk0ILrSQ3VJKQKHtQZBUGuvap0BdyVn5fwgBMGHsL545UQ==; "
    "PC_TOKEN=629f74c1b1; "
    "XSRF-TOKEN=Kca049lEkTvDTTitNhwY8tlR"
)

# 填入你原来 GitHub Secrets 里的这 5 个参数
QUERY = {
    'c': 'YOUR_C',
    'from': 'YOUR_FROM',
    's': 'YOUR_S',
    'gsid': 'YOUR_GSID',
    'uid': 'YOUR_UID',
}
# =========================

ENDPOINT = 'https://api.weibo.cn/2/!/brandengine/new_brand_star'
CSV_HEADER = ['采集时间', '周期', '排名', '条目ID', '品牌', '明星', '官宣日期', '心动数', '本轮新增', '涨幅(%)']
BJ_TZ = timezone(timedelta(hours=8))

def get_previous_data_from_csv(csv_path):
    if not csv_path.exists():
        return None, {}
    prev_period, prev_rows, last_time = None, {}, ""
    try:
        with csv_path.open('r', encoding='utf-8-sig', newline='') as f:
            reader = csv.DictReader(f)
            for row in reader:
                if row['采集时间'] != last_time:
                    last_time = row['采集时间']
                    prev_period = row['周期']
                    prev_rows = {}
                prev_rows[row['条目ID']] = int(row['心动数'])
    except Exception:
        pass
    return prev_period, prev_rows

def main():
    params = dict(QUERY)
    params.update(ts=str(int(time.time())), num='1000', last_index='0')
    url = ENDPOINT + '?' + urllib.parse.urlencode(params)

    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
                      '(KHTML, like Gecko) Chrome/120.0 Safari/537.36',
        'Cookie': COOKIE_STR,
        'Referer': 'https://m.weibo.cn/',
        'Accept': 'application/json, text/plain, */*',
    }
    req = urllib.request.Request(url, headers=headers)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    with opener.open(req, timeout=30) as resp:
        raw = json.load(resp)

    err_no = raw.get('err_no', raw.get('errno', 0))
    if err_no != 0:
        print('=== API 拒绝请求 ===')
        print('errno:', err_no)
        print('msg  :', raw.get('msg') or raw.get('errmsg') or raw.get('err_msg'))
        print('raw  :', json.dumps(raw, ensure_ascii=False)[:800])
        raise SystemExit('API rejected request.')

    data = raw.get('data')
    if not isinstance(data, dict) or not isinstance(data.get('item_list'), list):
        raise SystemExit('Unexpected response shape.')

    items = data['item_list']
    if not items or len(items) >= 1000:
        raise SystemExit('Empty board or page limit reached.')

    csv_path = Path('board.csv')
    prev_period, prev_rows = get_previous_data_from_csv(csv_path)
    current_period = data.get('date')

    now_bj = datetime.now(BJ_TZ)
    observed_at = now_bj.strftime('%Y-%m-%d %H:%M:%S')

    rows_to_write = []
    for item in items:
        score = item.get('atrraction_score')
        if type(score) is not int:
            raise SystemExit(f'Unexpected count for {item.get("id")}')
        item_id = str(item.get('id'))

        delta = None
        growth = None
        if prev_period == current_period and item_id in prev_rows:
            prev_count = prev_rows[item_id]
            delta = score - prev_count
            growth = round((delta / prev_count) * 100, 2) if prev_count > 0 else 0.0

        delta_str = f"{delta:+}" if delta is not None else '—'
        growth_str = f"{growth:+.2f}%" if growth is not None else '—'

        rows_to_write.append([
            observed_at,
            current_period,
            item.get('rank'),
            item_id,
            item.get('brand_name', ''),
            item.get('star_name', ''),
            item.get('start_time') or '—',
            score,
            delta_str,
            growth_str
        ])

    file_exists = csv_path.exists()
    with csv_path.open('a', encoding='utf-8-sig', newline='') as f:
        writer = csv.writer(f)
        if not file_exists:
            writer.writerow(CSV_HEADER)
        writer.writerows(rows_to_write)

    print(f'Appended {len(rows_to_write)} rows to board.csv')

if __name__ == '__main__':
    main()
