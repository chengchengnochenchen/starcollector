import json
import os
import time
import csv
import urllib.parse
import urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path

ENDPOINT = 'https://api.weibo.cn/2/!/brandengine/new_brand_star'

def get_previous_data_from_csv(csv_path):
    """从历史 CSV 中提取上一条记录，用于计算增幅"""
    if not csv_path.exists():
        return None, {}
    
    prev_period = None
    prev_rows = {}
    last_time = ""
    
    try:
        with csv_path.open('r', encoding='utf-8-sig', newline='') as f:
            reader = csv.DictReader(f)
            for row in reader:
                # 只保留最后时间戳的数据
                if row['采集时间'] != last_time:
                    last_time = row['采集时间']
                    prev_period = row['周期']
                    prev_rows = {}
                prev_rows[row['条目ID']] = int(row['心动数'])
    except Exception:
        pass
    
    return prev_period, prev_rows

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

    out_dir = Path('data')
    out_dir.mkdir(exist_ok=True)
    csv_path = out_dir / 'history_board.csv'
    
    # 获取上一次的数据
    prev_period, prev_rows = get_previous_data_from_csv(csv_path)
    current_period = data.get('date')
    
    now_bj = datetime.now(timezone(timedelta(hours=8)))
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
            writer.writerow(['采集时间', '周期', '排名', '条目ID', '品牌', '明星', '官宣日期', '心动数', '本轮新增', '涨幅(%)'])
        writer.writerows(rows_to_write)
    
    print(f'Appended {len(rows_to_write)} rows to history_board.csv')

if __name__ == '__main__':
    main()
