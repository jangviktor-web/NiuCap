import sys, time, requests
sys.path.insert(0, 'server')
import national_team as nt
import akshare as ak
from concurrent.futures import ThreadPoolExecutor
from collections import Counter

cache = nt._load(nt.SHARES_PATH, {'shares': {}})
shares = cache.setdefault('shares', {})

# 1) 交易日历
td = sorted({str(x)[:10].replace('-', '') for x in ak.tool_trade_date_hist_sina()['trade_date']})
cache['trade_days'] = {'days': td, 'end': td[-1]}
print('calendar:', len(td), td[-1])

# 2) 沪市份额：上交所官方接口，近 12 个交易日
sh_codes = {c for c, _, m, _ in nt.TARGETS if m == 'sh'}
days = [d for d in td if d <= time.strftime('%Y%m%d')][-12:]
url = 'https://query.sse.com.cn/commonQuery.do'
for d in days:
    ds = f'{d[:4]}-{d[4:6]}-{d[6:]}'
    params = {
        'isPagination': 'true', 'pageHelp.pageSize': '10000',
        'pageHelp.pageNo': '1', 'pageHelp.beginPage': '1',
        'pageHelp.cacheSize': '1', 'pageHelp.endPage': '1',
        'sqlId': 'COMMON_SSE_ZQPZ_ETFZL_XXPL_ETFGM_SEARCH_L', 'STAT_DATE': ds,
    }
    res, err = None, ''
    for _ in range(2):
        try:
            r = requests.get(url, params=params, timeout=10,
                             headers={'Referer': 'https://www.sse.com.cn/', 'User-Agent': 'Mozilla/5.0'})
            res = (r.json() or {}).get('result') or []
            break
        except Exception as e:
            err = str(e)[:60]
    if res is None:
        print('sse ERR', d, err); continue
    if not res:
        print('sse empty', d); continue
    row = shares.setdefault(d, {})
    cnt = 0
    for it in res:
        code = str(it.get('SEC_CODE') or '').zfill(6)
        if code in sh_codes:
            try:
                row[code] = float(it.get('TOT_VOL')) * 10000.0
                cnt += 1
            except Exception:
                pass
    print('sse', d, 'rows', len(res), 'matched', cnt)

# 3) 深市份额：pytdx 直连（最新一日）
sz_codes = [c for c, _, m, _ in nt.TARGETS if m == 'sz']
src = nt._fetch_pytdx_shares(sz_codes)
dsn = Counter(v[1] for v in src.values()).most_common(1)[0][0] if src else days[-1]
row = shares.setdefault(dsn, {})
for c, (v, _d) in src.items():
    row[c] = v
print('pytdx sz:', len(src), '-> day', dsn)

# 4) 净值：天天基金 lsjz，并发拉取
nav = nt._load(nt.NAV_PATH, {})

def fetch_nav(code):
    out = {}
    try:
        r = requests.get('https://api.fund.eastmoney.com/f10/lsjz',
                         params={'fundCode': code, 'pageIndex': 1, 'pageSize': 80},
                         headers={'User-Agent': 'Mozilla/5.0', 'Referer': 'https://fund.eastmoney.com/'},
                         timeout=12)
        data = (r.json() or {}).get('Data') or {}
        for it in data.get('LSJZList') or []:
            d = str(it.get('FSRQ') or '').replace('-', '')
            try:
                out[d] = float(it.get('DWJZ'))
            except Exception:
                pass
    except Exception:
        pass
    return code, out

with ThreadPoolExecutor(max_workers=10) as ex:
    for code, out in ex.map(fetch_nav, [c for c, _, _, _ in nt.TARGETS]):
        if out:
            nav.setdefault(code, {}).update(out)
print('nav codes:', len(nav))

nt._save(nt.SHARES_PATH, cache)
nt._save(nt.NAV_PATH, nav)
nt._save_meta({'last_refresh': time.time(), 'last_attempt': time.time(),
               'last_date': max(shares), 'covered_date': nt._covered_date(cache)})
print('covered:', nt._covered_date(cache))
