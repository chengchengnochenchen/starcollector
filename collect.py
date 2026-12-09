import json
import os
import time
import csv
import urllib.parse
import urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path

ENDPOINT = 'https://api.weibo.cn/2/!/brandengine/new_brand_star'

def get_previous_snapshot(data_dir):
    """读取上一次最新的 JSON 快照（如果有的话）"""
    json_files = sorted(data_dir.glob('snapshot_*.json'))
    if not json_files:
        return None
    # 取最新的一个文件
    latest_file = json_files[-1]
    try:
        return json.loads(latest_file.read_text(encoding='utf-8'))
    except Exception:
        return None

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

    # 获取上一次的数据用于对比
    out_dir = Path('data')
    out_dir.mkdir(exist_ok=True)
    prev_snapshot = get_previous_snapshot(out_dir)
    prev_rows = {}
    prev_period = None
    if prev_snapshot:
        prev_period = prev_snapshot.get('period')
        for r in prev_snapshot.get('rows', []):
            prev_rows[r['id']] = r['count']

    current_period = data.get('date')
    rows = []
    for item in items:
        score = item.get('atrraction_score')
        if type(score) is not int:
            raise SystemExit(f'Unexpected count for {item.get("id")}')
        
        item_id = str(item.get('id'))
        
        # 计算新增和涨幅
        delta = None
        growth = None
        # 只有当前周期和上一次周期一致时，才进行对比
        if prev_period == current_period and item_id in prev_rows:
            prev_count = prev_rows[item_id]
            delta = score - prev_count
            growth = round((delta / prev_count) * 100, 2) if prev_count > 0 else 0.0
            
        rows.append({
            'id': item_id,
            'rank': item.get('rank'),
            'brand': item.get('brand_name', ''),
            'star': item.get('star_name', ''),
            'count': score,
            'delta': delta,
            'growth': growth,
            'announcement_date': item.get('start_time') or None,
        })

    # 获取纯北京时间格式
    now_bj = datetime.now(timezone(timedelta(hours=8)))
    observed_at = now_bj.strftime('%Y-%m-%d %H:%M:%S')
    file_timestamp = now_bj.strftime('%Y%m%d_%H%M%S')
    
    snapshot = {'observed_at': observed_at, 'period': current_period, 'rows': rows}

    # 1. 保存原始 JSON 文件
    filename = f"snapshot_{file_timestamp}.json"
    (out_dir / filename).write_text(
        json.dumps(snapshot, ensure_ascii=False, indent=2),
        encoding='utf-8',
    )
    print(f'Saved {len(rows)} rows to {filename}')

    # 2. 生成最新的 CSV 表格
    csv_path = out_dir / 'latest_board.csv'
    with csv_path.open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.writer(f)
        # 表头增加了“本轮新增”和“涨幅”
        writer.writerow(['采集时间', '周期', '排名', '条目ID', '品牌', '明星', '官宣日期', '心动数', '本轮新增', '涨幅(%)'])
        for r in rows:
            # 格式化显示：如果没有对比数据，显示 “—”
            delta_str = f"{r['delta']:+}" if r['delta'] is not None else '—'
            growth_str = f"{r['growth']:+.2f}%" if r['growth'] is not None else '—'
            
            writer.writerow([
                observed_at, 
                current_period, 
                r['rank'], 
                r['id'], 
                r['brand'], 
                r['star'], 
                r['announcement_date'], 
                r['count'],
                delta_str,
                growth_str
            ])
    
    print(f'Updated table: latest_board.csv')

if __name__ == '__main__':
    main()
