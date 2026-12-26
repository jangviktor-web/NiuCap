import sys, json, time, datetime, glob, sqlite3
sys.path.insert(0, 'server')
import store, review, datasource as ds

# 1) 读入仓库自带备份（取最新一份）
bak_files = sorted(glob.glob('backup_review_history_*.json'))
bak = json.load(open(bak_files[-1])) if bak_files else []
by_date = {x['date']: x for x in bak if x.get('date')}
for x in review._load_daily():
    by_date[x['date']] = x

# 2) 用本地日线重算最近交易日涨跌家数
conn = sqlite3.connect(store.DB_PATH)
dates = [r[0] for r in conn.execute(
    "select distinct date from daily_bars order by date desc limit 15")]
dates.sort()
br = review.recompute_breadth(dates)

idx_codes = [('sh000001', '上证指数'), ('sz399001', '深证成指'),
             ('sz399006', '创业板指'), ('sh000688', '科创50')]
series = {}
for c, _ in idx_codes:
    ks = ds.get_kline(c, '1d', 40, use_cache=True) or []
    series[c] = [k for k in ks if k.get('date')]

vol = {d: v for d, v in conn.execute(
    "select date, sum(volume) from daily_bars group by date")}
ref_vol = vol.get(dates[-1]) or 1
# 最近交易日两市成交额（亿元）：用实时快照估算，取不到时给默认值
try:
    import westock
    ref_turnover = (westock.changedist() or {}).get('turnover_yi') or 10000.0
except Exception:
    ref_turnover = 10000.0

added = 0
for d in dates:
    if d in by_date:
        continue
    b = br.get(d) or {}
    if not b:
        continue
    indices = []
    for c, name in idx_codes:
        ks = series[c]
        pos = next((i for i, k in enumerate(ks) if k['date'] == d), None)
        if pos is not None and pos > 0:
            cur, prev = ks[pos], ks[pos - 1]
            cp = round((cur['close'] / prev['close'] - 1) * 100, 2) if prev['close'] else None
            indices.append({'code': c, 'name': name, 'price': cur['close'], 'change_pct': cp})
    if vol.get(d):
        indices.append({'code': 'amount', 'name': '两市成交额',
                        'price': round(ref_turnover * vol[d] / ref_vol, 0), 'change_pct': None})
    up, down, flat = b.get('up'), b.get('down'), b.get('flat')
    data = {
        'ok': True, 'generated_at': d + ' 15:10:00', 'indices': indices,
        'breadth': {'up': up, 'down': down, 'flat': flat,
                    'up_limit': b.get('up_limit'), 'down_limit': b.get('down_limit'),
                    'up_ratio': round(up / (up + down) * 100) if (up and down and up + down) else None},
        'ladder': {}, 'sectors': [], 'overseas': [], 'funds': [], 'lhb': [], 'news': [],
        'missing': ['ai', 'ladder', 'sectors', 'lhb', 'news'],
        'source': 'local_recompute',
    }
    at = time.mktime(datetime.datetime.strptime(d + ' 15:10:00', '%Y-%m-%d %H:%M:%S').timetuple())
    by_date[d] = {'date': d, 'at': at, 'ai': None, 'data': data}
    added += 1

recs = sorted(by_date.values(), key=lambda x: x['date'])
review._save_daily(recs)
print('backup:', len(bak), 'added:', added, 'total:', len(recs),
      'range:', recs[0]['date'], '->', recs[-1]['date'])
