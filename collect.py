import json
import os
import time
import csv
import urllib.parse
import urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path

ENDPOINT = 'https://api.weibo.cn/2/!/brandengine/new_brand_star'
CSV_HEADER = ['采集时间', '周期', '排名', '条目ID', '品牌', '明星', '官宣日期', '心动数', '本轮新增', '涨幅(%)']
BJ_TZ = timezone(timedelta(hours=8))

LONG_COOKIE = os.environ.get('WEIBO_COOKIE', '').strip()

QUERY_C = os.environ.get('WEIBO_C', '').strip()
QUERY_FROM = os.environ.get('WEIBO_FROM', '').strip()
QUERY_S = os.environ.get('WEIBO_S', '').strip()
QUERY_GSID = os.environ.get('WEIBO_GSID', '').strip()
QUERY_UID = os.environ.get('WEIBO_UID', '').strip()

# 默认开启刷新（YML 里设为 1）
REFRESH_SESSION = os.environ.get('WEIBO_REFRESH_SESSION', '1') == '1'


def parse_cookie_str(cookie_str):
    d = {}
    for part in cookie_str.split(';'):
        if '=' in part:
            k, v = part.strip().split('=', 1)
            d[k.strip()] = v.strip()
    return d


def refresh_session(cookie_dict):
    """访问 m.weibo.cn，从 Set-Cookie 提取新的短期令牌"""
    url = 'https://m.weibo.cn/'
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
                      '(KHTML, like Gecko) Chrome/120.0 Safari/537.36',
        'Cookie': '; '.join(f'{k}={v}' for k, v in cookie_dict.items()),
        'Referer': 'https://m.weibo.cn/',
    }
    req = urllib.request.Request(url, headers=headers)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=20) as resp:
            set_cookies = resp.headers.get_all('Set-Cookie') or []
            for sc in set_cookies:
                for part in sc.split(';'):
                    part = part.strip()
                    if '=' in part:
                        k, v = part.split('=', 1)
                        k = k.strip()
                        if k in ('XSRF-TOKEN', 'WBPSESS', 'SUBP', 'SUB'):
                            cookie_dict[k] = v.strip()
        print('Session refresh OK, keys:', ', '.join(cookie_dict.keys()))
    except Exception as e:
        print('Session refresh failed (will try anyway):', e)
    return cookie_dict


def get_previous_data_from_csv(csv_path):
    if not csv_path.exists():
        return None, {}
    prev_period = None
    prev_rows = {}
    last_time = ""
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
    cookie_dict = parse_cookie_str(LONG_COOKIE) if LONG_COOKIE else {}

    if not cookie_dict and QUERY_GSID and '=' in QUERY_GSID and ';' in QUERY_GSID:
        cookie_dict = parse_cookie_str(QUERY_GSID)

    if not cookie_dict:
        raise SystemExit('未找到 WEIBO_COOKIE，请先在 GitHub Secrets 配置整串 Cookie。')

    print(f'Cookie loaded, keys: {", ".join(cookie_dict.keys())}')

    if REFRESH_SESSION:
        cookie_dict = refresh_session(cookie_dict)

    query = {
        'c': QUERY_C,
        'from': QUERY_FROM,
        's': QUERY_S,
        'gsid': QUERY_GSID,
        'uid': QUERY_UID,
    }
    missing = [k for k, v in query.items() if not v]
    if missing:
        raise SystemExit(f'缺少业务参数: {", ".join(missing)}')

    params = dict(query)
    params.update(ts=str(int(time.time())), num='1000', last_index='0')
    url = ENDPOINT + '?' + urllib.parse.urlencode(params)

    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
                      '(KHTML, like Gecko) Chrome/120.0 Safari/537.36',
        'Cookie': '; '.join(f'{k}={v}' for k, v in cookie_dict.items()),
        'Referer': 'https://m.weibo.cn/',
        'Accept': 'application/json, text/plain, */*',
    }
    req = urllib.request.Request(url, headers=headers)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    try:
        with opener.open(req, timeout=30) as resp:
            raw_text = resp.read().decode('utf-8', errors='replace')
    except Exception as e:
        raise SystemExit(f'HTTP 请求失败: {e}')

    try:
        raw = json.loads(raw_text)
    except Exception:
        print('非 JSON 响应前 500 字:', raw_text[:500])
        raise SystemExit('响应不是合法 JSON。')

    err_no = raw.get('err_no', raw.get('errno', 0))
    if err_no != 0:
        print('=== API 拒绝请求 ===')
        print('errno:', err_no)
        print('msg  :', raw.get('msg') or raw.get('errmsg') or raw.get('err_msg'))
        print('raw  :', json.dumps(raw, ensure_ascii=False)[:800])
        raise SystemExit('API rejected request.')

    data = raw.get('data')
    if not isinstance(data, dict) or not isinstance(data.get('item_list'), list):
        print('响应结构异常:', json.dumps(raw, ensure_ascii=False)[:800])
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
