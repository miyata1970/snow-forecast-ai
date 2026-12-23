import csv
from datetime import datetime
import os

try:
    import gspread
    from google.oauth2.service_account import Credentials
    HAS_GSPREAD = True
except ImportError:
    HAS_GSPREAD = False

LOG_FILE = 'snow_forecast_log.csv'
SHEET_NAME = 'snow_forecast_log'
LOCAL_KEY_FILE = 'service_account.json'

AREA_AMEDAS_MAP = {
    '長野市（市街地）': '48156',
    '飯綱原（飯綱高原）': '48061',
    '白馬・八方/栂池': '48141',
    'シャルマン火打・能生': '54232',
    '戸隠・黒姫・佐渡山': '48061',
    '妙高・関山・鍋倉': '54301',
    '新潟焼山・火打山': '54301',
    '野沢温泉・毛無山': '48066',
    '志賀高原・横手山': '48191',
    '浅間山・黒斑山': '48361',
    '立山・室堂': '55116',
    '乗鞍岳・位ヶ原': '52156',
    '大日ヶ岳・ひるがの': '52146',
    '白川郷・三方岩周辺': '52051',
}

def _get_obs_snow(amedas_data, code):
    st = amedas_data.get(code, {})
    for key in ('snow24h', 'snow'):
        val = st.get(key)
        if isinstance(val, (list, tuple)) and len(val) > 0 and val[0] is not None:
            return float(val[0])
        if isinstance(val, (int, float)):
            return float(val)
    return None

def _get_gspread_worksheet():
    if not HAS_GSPREAD:
        return None
    base = 'https://www.' + 'googleapis.com'
    scopes = [
        base + '/auth/spreadsheets',
        base + '/auth/drive',
    ]
    info = None
    try:
        import streamlit as st
        if 'gcp_service_account' in st.secrets:
            info = dict(st.secrets['gcp_service_account'])
    except Exception:
        pass

    if info is not None:
        creds = Credentials.from_service_account_info(info, scopes=scopes)
        client = gspread.authorize(creds)
        return client.open(SHEET_NAME).sheet1

    if os.path.exists(LOCAL_KEY_FILE):
        creds = Credentials.from_service_account_file(LOCAL_KEY_FILE, scopes=scopes)
        client = gspread.authorize(creds)
        return client.open(SHEET_NAME).sheet1

    return None

def compute_area_bias_factors(min_samples=3):
    records = []
    try:
        ws = _get_gspread_worksheet()
        if ws is not None:
            records = ws.get_all_records()
    except Exception:
        records = []

    if not records and os.path.exists(LOG_FILE):
        with open(LOG_FILE, 'r', encoding='utf-8-sig', newline='') as f:
            records = list(csv.DictReader(f))

    stats = {}
    for row in records:
        act_str = str(row.get('actual_snow24h', '')).strip()
        pred_str = str(row.get('pred_snow', '')).strip()
        if act_str == '' or pred_str == '':
            continue
        try:
            act = float(act_str)
            pred = float(pred_str)
        except ValueError:
            continue

        if act <= 0.0 and pred <= 0.0:
            continue

        a_name = str(row.get('area_name', '')).strip()
        if not a_name:
            continue
        if a_name not in stats:
            stats[a_name] = {'pred_sum': 0.0, 'act_sum': 0.0, 'count': 0}
        stats[a_name]['pred_sum'] += pred
        stats[a_name]['act_sum'] += act
        stats[a_name]['count'] += 1

    bias_factors = {}
    bias_info = {}
    for a_name, d in stats.items():
        cnt = d['count']
        if cnt < min_samples or d['pred_sum'] < 1.0:
            continue
        raw_ratio = d['act_sum'] / d['pred_sum']
        clipped_ratio = round(max(0.60, min(1.50, raw_ratio)), 2)
        bias_factors[a_name] = clipped_ratio
        bias_info[a_name] = {
            'factor': clipped_ratio,
            'samples': cnt,
            'pred_sum': round(d['pred_sum'], 1),
            'act_sum': round(d['act_sum'], 1),
        }

    return bias_factors, bias_info

def update_and_verify_log(amedas_data, obs_time, all_rows):
    now_str = datetime.now().strftime('%Y-%m-%d %H:%M')
    today_str = datetime.now().strftime('%Y-%m-%d')

    existing = {}
    fieldnames = [
        'run_date', 'target_date', 'lead_days', 'area_name',
        'pred_snow', 'actual_snow24h', 'diff_snow', 'obs_time', 'updated_at',
    ]

    ws = None
    storage_status = 'ローカルCSV保存'
    try:
        ws = _get_gspread_worksheet()
    except Exception as e:
        storage_status = f'ローカルCSV保存 (Sheets接続スキップ: {e})'

    if ws is not None:
        try:
            records = ws.get_all_records()
            for row in records:
                key = (str(row.get('run_date')), str(row.get('target_date')), str(row.get('area_name')))
                existing[key] = {k: str(row.get(k, '')) for k in fieldnames}
    if ws is not None:
        try:
            records = ws.get_all_records()
            for row in records:
                key = (str(row.get('run_date')), str(row.get('target_date')), str(row.get('area_name')))
                existing[key] = {k: str(row.get(k, '')) for k in fieldnames}
            sheet_url = ws.spreadsheet.url
            storage_status = f'[Googleスプレッドシート]({sheet_url}) 自動同期済'
        except Exception as e:
            ws = None
            storage_status = f'ローカルCSV保存 (Sheets読込エラー: {e})'

        except Exception as e:
            ws = None
            storage_status = f'ローカルCSV保存 (Sheets読込エラー: {e})'

    if not existing and os.path.exists(LOG_FILE):
        with open(LOG_FILE, 'r', encoding='utf-8-sig', newline='') as f:
            reader = csv.DictReader(f)
            for row in reader:
                key = (row.get('run_date'), row.get('target_date'), row.get('area_name'))
                existing[key] = row

    verified_pairs = []
    for key, row in existing.items():
        if row.get('target_date') == today_str:
            a_name = row.get('area_name')
            code = AREA_AMEDAS_MAP.get(a_name)
            act = _get_obs_snow(amedas_data, code) if code else None
            if act is not None:
                pred = float(row.get('pred_snow', 0.0) or 0.0)
                diff = round(act - pred, 1)
                row['actual_snow24h'] = f'{act:.1f}'
                row['diff_snow'] = f'{diff:+.1f}'
                row['obs_time'] = obs_time
                if row.get('run_date') != today_str and (pred > 0.0 or act > 0.0):
                    verified_pairs.append((a_name, row.get('lead_days'), pred, act, diff))

    for a_name, (_, days) in all_rows.items():
        code = AREA_AMEDAS_MAP.get(a_name)
        act_today = _get_obs_snow(amedas_data, code) if code else None
        for lead_idx, d in enumerate(days):
            t_date = d.get('date')
            pred_val = float(d.get('snow', 0.0))
            key = (today_str, t_date, a_name)
            act_str = f'{act_today:.1f}' if (lead_idx == 0 and act_today is not None) else ''
            diff_str = f'{act_today - pred_val:+.1f}' if (lead_idx == 0 and act_today is not None) else ''
            existing[key] = {
                'run_date': today_str,
                'target_date': t_date,
                'lead_days': str(lead_idx),
                'area_name': a_name,
                'pred_snow': f'{pred_val:.1f}',
                'actual_snow24h': act_str,
                'diff_snow': diff_str,
                'obs_time': obs_time if lead_idx == 0 else '',
                'updated_at': now_str,
            }

    sorted_rows = [existing[k] for k in sorted(existing.keys())]

    with open(LOG_FILE, 'w', encoding='utf-8-sig', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(sorted_rows)

    if ws is not None:
        try:
            matrix = [fieldnames] + [[r.get(col, '') for col in fieldnames] for r in sorted_rows]
            ws.clear()
            ws.update(matrix, value_input_option='USER_ENTERED')
        except Exception as e:
            storage_status = f'ローカルCSV保存 (Sheets書込エラー: {e})'

    return len(sorted_rows), verified_pairs, storage_status

