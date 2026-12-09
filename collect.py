import json
import os
import time
import csv
import urllib.parse
import urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path

ENDPOINT = 'https://api.weibo.cn/2/!/brandengine/new_brand_star'

def main():
    query = {
        'c': os.environ['WEIBO_C'],
        'from': os.environ['WEIBO_FROM'],
        's': os.environ['WEIBO_S'],
        'gsid': os.environ['WEIBO_GSID'],
        'uid': os.environ['WEIBO_UID'],
    }
    params = dict(query)
    params.update(ts=str(int(time.time())), num='1000', last_index='0')
    url = ENDPOINT + '?' + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    
    with opener.open(req, timeout=30) as resp:
        raw = json.load(resp)

    if raw.get('err_no', raw.get('errno', 0)) != 0:
        raise SystemExit('API rejected request; session may be invalid.')

    data = raw.get('data')
    if not isinstance(data, dict) or not isinstance(data.get('item_list'), list):
        raise SystemExit('Unexpected response shape.')

    items = data['item_list']
    if not items or len(items) >= 1000:
        raise SystemExit('Empty board or page limit reached.')

    rows = []
    for item in items:
        score = item.get('atrraction_score')
        if type(score) is not int:
            raise SystemExit(f'Unexpected count for {item.get("id")}')
        rows.append({
            'id': str(item.get('id')),
            'rank': item.get('rank'),
            'brand': item.get('brand_name', ''),
            'star': item.get('star_name', ''),
            'count': score,
            'announcement_date': item.get('start_time') or None,
        })

    observed_at = datetime.now(timezone(timedelta(hours=8))).isoformat(timespec='seconds')
    snapshot = {'observed_at': observed_at, 'period': data.get('date'), 'rows': rows}

    out_dir = Path('data')
    out_dir.mkdir(exist_ok=True)
    
    # 1. 保存原始 JSON 文件
    filename = f"snapshot_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    (out_dir / filename).write_text(
        json.dumps(snapshot, ensure_ascii=False, indent=2),
        encoding='utf-8',
    )
    print(f'Saved {len(rows)} rows to {filename}')

    # 2. 生成最新的 CSV 表格（始终覆盖同一个文件，方便你随时看最新数据）
    csv_path = out_dir / 'latest_board.csv'
    with csv_path.open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.writer(f)
        # 表头
        writer.writerow(['采集时间', '周期', '排名', '条目ID', '品牌', '明星', '官宣日期', '心动数'])
        for r in rows:
            writer.writerow([observed_at, data.get('date'), r['rank'], r['id'], r['brand'], r['star'], r['announcement_date'], r['count']])
    
    print(f'Updated table: latest_board.csv')

if __name__ == '__main__':
    main()
