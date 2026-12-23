from datetime import datetime, timedelta
import math
import pickle
import re
import unicodedata
from urllib.parse import urlunparse
import numpy as np
import pandas as pd
import requests

AMEDAS_CODES = {
    'wajima': '56227',
    'takada': '54157',
    'hachijo': '44263',
    'karuizawa': '48361',
    'hakuba': '48141',
    'otari': '48056',
    'nou': '54232',
    'shinanomachi': '48061',
    'sekiyama': '54301',
    'nozawa': '48066',
    'sugadaira': '48191',
    'kusatsu': '42226',
    'kamiichi': '55116',
    'miyamae': '52156',
    'nagataki': '52146',
    'shirakawa': '52051',
    'kinasa': '48151',
    'hiraiwa': '54261',
    'ashikura': '55146',
    'hirugano': '52106',
    'nagawa': '48331',
    'nagano': '48156',
}

FORECAST_OFFICES = {
    'nagano': '200000',
    'niigata': '150000',
    'toyama': '160000',
    'gifu': '210000',
    'gunma': '100000',
    'ishikawa': '170000',
}

MOUNTAIN_AREAS = (
    {
        'name': '白馬・八方/栂池',
        'elev': 1800,
        'base_elev': 700,
        'office': 'nagano',
        'area_idx': 0,
        'models': (('hakuba_snow', 0.6), ('otari_snow', 0.4)),
        'snow_type': 'sato',
        'elev_gain': 1.45,
    },
    {
        'name': 'シャルマン火打・能生',
        'elev': 1000,
        'base_elev': 150,
        'office': 'niigata',
        'area_idx': 2,
        'models': (('nou_snow', 1.0),),
        'snow_type': 'sato',
        'elev_gain': 1.35,
    },
    {
        'name': '戸隠・黒姫・佐渡山',
        'elev': 1700,
        'base_elev': 685,
        'office': 'nagano',
        'area_idx': 0,
        'models': (('shinanomachi_snow', 1.0),),
        'snow_type': 'sato',
        'elev_gain': 1.30,
    },
    {
        'name': '妙高・関山・鍋倉',
        'elev': 1600,
        'base_elev': 350,
        'office': 'niigata',
        'area_idx': 2,
        'models': (('sekiyama_snow', 1.0),),
        'snow_type': 'sato',
        'elev_gain': 1.40,
    },
    {
        'name': '新潟焼山・火打山',
        'elev': 2000,
        'base_elev': 350,
        'office': 'niigata',
        'area_idx': 2,
        'models': (('sekiyama_snow', 0.6), ('otari_snow', 0.4)),
        'snow_type': 'sato',
        'elev_gain': 1.55,
    },
    {
        'name': '野沢温泉・毛無山',
        'elev': 1650,
        'base_elev': 576,
        'office': 'nagano',
        'area_idx': 0,
        'models': (('nozawa_snow', 1.0),),
        'snow_type': 'sato',
        'elev_gain': 1.35,
    },
    {
        'name': '志賀高原・横手山',
        'elev': 2000,
        'base_elev': 1240,
        'office': 'nagano',
        'area_idx': 0,
        'models': (('sugadaira_snow', 0.55), ('kusatsu_snow', 0.45)),
        'snow_type': 'yama',
        'elev_gain': 1.35,
    },
    {
        'name': '浅間山・黒斑山',
        'elev': 2000,
        'base_elev': 999,
        'office': 'nagano',
        'area_idx': 1,
        'models': (('karuizawa_snow', 1.0),),
        'snow_type': 'yama',
        'elev_gain': 1.45,
    },
    {
        'name': '立山・室堂',
        'elev': 2450,
        'base_elev': 300,
        'office': 'toyama',
        'area_idx': 0,
        'models': (('kamiichi_snow', 1.0),),
        'snow_type': 'yama',
        'elev_gain': 1.85,
    },
    {
        'name': '乗鞍岳・位ヶ原',
        'elev': 2300,
        'base_elev': 1000,
        'office': 'gifu',
        'area_idx': 1,
        'models': (('miyamae_snow', 1.0),),
        'snow_type': 'yama',
        'elev_gain': 1.65,
    },
    {
        'name': '大日ヶ岳・ひるがの',
        'elev': 1700,
        'base_elev': 430,
        'office': 'gifu',
        'area_idx': 1,
        'models': (('nagataki_snow', 1.0),),
        'snow_type': 'neutral',
        'elev_gain': 1.45,
    },
    {
        'name': '白川郷・三方岩周辺',
        'elev': 1200,
        'base_elev': 480,
        'office': 'gifu',
        'area_idx': 1,
        'models': (('shirakawa_snow', 1.0),),
        'snow_type': 'sato',
        'elev_gain': 1.30,
    },
)

LIVING_AREAS = (
    {
        'name': '長野市（市街地）',
        'elev': 418,
        'base_elev': 685,
        'office': 'nagano',
        'area_idx': 0,
        'models': (('shinanomachi_snow', 0.65), ('sugadaira_snow', 0.35)),
        'snow_type': 'neutral',
        'elev_gain': 0.55,
    },
    {
        'name': '飯綱原（飯綱高原）',
        'elev': 1050,
        'base_elev': 685,
        'office': 'nagano',
        'area_idx': 0,
        'models': (('shinanomachi_snow', 1.0),),
        'snow_type': 'sato',
        'elev_gain': 1.08,
    },
)

session = requests.Session()
session.headers.update({'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'})


def make_url(host_parts, path_parts):
    host = '.'.join(host_parts)
    path = '/' + '/'.join(path_parts)
    return urlunparse(('https', host, path, '', '', ''))


def safe_get(seq, idx, default=None):
    try:
        for i, val in enumerate(iter(seq)):
            if i == idx:
                return val
    except Exception:
        pass
    return default


def parse_wind_text(wind_str):
    s = str(wind_str)
    deg = 315.0
    if '北西' in s:
        deg = 315.0
    elif '北東' in s:
        deg = 45.0
    elif '南西' in s:
        deg = 225.0
    elif '南東' in s:
        deg = 135.0
    elif '北' in s:
        deg = 0.0
    elif '西' in s:
        deg = 270.0
    elif '南' in s:
        deg = 180.0
    elif '東' in s:
        deg = 90.0

    spd = 5.0
    if '非常に強く' in s:
        spd = 14.0
    elif '強く' in s:
        spd = 10.0
    elif 'やや強く' in s:
        spd = 7.5
    return deg, spd


def fetch_latest_amedas():
    jma_host = ('www', 'jma', 'go', 'jp')
    time_url = make_url(jma_host, ('bosai', 'amedas', 'data', 'latest_time.txt'))
    try:
        t_res = session.get(time_url, timeout=10)
        dt = datetime.fromisoformat(t_res.text.strip())
        stamp = dt.strftime('%Y%m%d%H0000')
        map_url = make_url(jma_host, ('bosai', 'amedas', 'data', 'map', f'{stamp}.json'))
        data = session.get(map_url, timeout=10).json()
        return data, dt.strftime('%Y-%m-%d %H:%M')
    except Exception as e:
        print(f'[警告] アメダス実況取得エラー: {e}')
        return {}, '取得失敗'


def fetch_iizunahara_telemetry(amedas_data):
    try:
        telem_host = ('road', 'pref', 'nagano', 'lg', 'jp')
        telem_url = make_url(telem_host, ('s', 'camera', 'detail', '404_iizunahara.html'))
        res = session.get(telem_url, timeout=6)
        if res.status_code == 200:
            res.encoding = res.apparent_encoding
            txt = res.text
            m_snow = re.search(r'積雪[^\d]{0,15}(\d+)\s*cm', txt)
            m_temp = re.search(r'気温[^\d\-]{0,15}([\-]?\d+(?:\.\d+)?)\s*℃', txt)
            if m_snow:
                snow_cm = int(m_snow.group(1))
                temp_c = float(m_temp.group(1)) if m_temp else None
                return snow_cm, temp_c, '長野県道路気象テレメータ(飯綱原)'
    except Exception:
        pass

    shinano = amedas_data.get('48061', {})
    snow_val = safe_get(shinano.get('snow', ()), 0)
    temp_val = safe_get(shinano.get('temp', ()), 0)
    snow_cm = int(snow_val) if snow_val is not None else 0
    temp_c = round(float(temp_val) - 2.2, 1) if temp_val is not None else None
    return snow_cm, temp_c, '信濃町アメダス換算(標高1050m補正)'


def fetch_jma_forecasts():
    jma_host = ('www', 'jma', 'go', 'jp')
    forecasts = {}
    for key, code in FORECAST_OFFICES.items():
        url = make_url(jma_host, ('bosai', 'forecast', 'data', 'forecast', f'{code}.json'))
        try:
            forecasts[key] = session.get(url, timeout=10).json()
        except Exception as e:
            print(f'[警告] 予報JSON取得失敗 ({key}): {e}')
    return forecasts

def extract_forecast_timeline(forecasts, office_key, area_idx):
    raw = forecasts.get(office_key)
    if not raw:
        return list()

    short_part = safe_get(raw, 0, {})
    weekly_part = safe_get(raw, 1, {})

    short_ts = short_part.get('timeSeries', ())
    ts0 = safe_get(short_ts, 0, {})
    ts1 = safe_get(short_ts, 1, {})
    ts2 = safe_get(short_ts, 2, {})

    areas0 = ts0.get('areas', ())
    a0 = safe_get(areas0, area_idx, safe_get(areas0, 0, {}))
    winds_list = list(a0.get('winds', ()))
    wind_times = list(ts0.get('timeDefines', ()))

    pop_times = list(ts1.get('timeDefines', ()))
    areas1 = ts1.get('areas', ())
    a1 = safe_get(areas1, area_idx, safe_get(areas1, 0, {}))
    pops_list = list(a1.get('pops', ()))

    temp_times = list(ts2.get('timeDefines', ()))
    areas2 = ts2.get('areas', ())
    a2 = safe_get(areas2, area_idx, safe_get(areas2, 0, {}))
    temps_list = list(a2.get('temps', ()))

    weekly_ts = weekly_part.get('timeSeries', ())
    wts0 = safe_get(weekly_ts, 0, {})
    wts1 = safe_get(weekly_ts, 1, {})

    w_dates = list(wts0.get('timeDefines', ()))
    wareas0 = wts0.get('areas', ())
    wa0 = safe_get(wareas0, area_idx, safe_get(wareas0, 0, {}))
    w_pops = list(wa0.get('pops', ()))
    w_rels = list(wa0.get('reliabilities', ()))

    wareas1 = wts1.get('areas', ())
    wa1 = safe_get(wareas1, area_idx, safe_get(wareas1, 0, {}))
    w_tmins = list(wa1.get('tempsMin', ()))
    w_tmaxs = list(wa1.get('tempsMax', ()))

    today = datetime.now().date()
    days_out = list()

    for d_offset in range(7):
        target_d = today + timedelta(days=d_offset)
        d_str = target_d.strftime('%Y-%m-%d')
        is_short = d_offset <= 2

        slot_pops = {0: None, 6: None, 12: None, 18: None}
        for idx_p, t_iso in enumerate(pop_times):
            dt_p = datetime.fromisoformat(t_iso)
            if dt_p.date() == target_d:
                val_p = safe_get(pops_list, idx_p)
                if val_p is not None and str(val_p).isdigit():
                    slot_pops[dt_p.hour] = int(val_p)

        day_temps = list()
        slot_temps = {0: list(), 6: list(), 12: list(), 18: list()}
        for idx_t, t_iso in enumerate(temp_times):
            dt_t = datetime.fromisoformat(t_iso)
            if dt_t.date() == target_d:
                val_t = safe_get(temps_list, idx_t)
                if val_t is not None and str(val_t).strip() != '':
                    tf = float(val_t)
                    day_temps.append(tf)
                    blk = (dt_t.hour // 6) * 6
                    slot_temps[blk].append(tf)

        wind_txt = '北西の風'
        for idx_w, w_iso in enumerate(wind_times):
            dt_w = datetime.fromisoformat(w_iso)
            if dt_w.date() == target_d:
                w_cand = safe_get(winds_list, idx_w)
                if w_cand:
                    wind_txt = w_cand
                    break

        w_pop_val = None
        w_rel_val = '-'
        w_tmin_val = None
        w_tmax_val = None
        for idx_wd, wd_iso in enumerate(w_dates):
            dt_wd = datetime.fromisoformat(wd_iso)
            if dt_wd.date() == target_d:
                wp = safe_get(w_pops, idx_wd)
                if wp is not None and str(wp).isdigit():
                    w_pop_val = int(wp)
                wr = safe_get(w_rels, idx_wd)
                if wr:
                    w_rel_val = str(wr)
                wmn = safe_get(w_tmins, idx_wd)
                if wmn is not None and str(wmn).strip() != '':
                    w_tmin_val = float(wmn)
                wmx = safe_get(w_tmaxs, idx_wd)
                if wmx is not None and str(wmx).strip() != '':
                    w_tmax_val = float(wmx)
                break

        valid_spops = list(v for v in slot_pops.values() if v is not None)
        if valid_spops:
            max_pop = max(valid_spops)
            mean_pop = sum(valid_spops) / len(valid_spops)
        elif w_pop_val is not None:
            max_pop = w_pop_val
            mean_pop = float(w_pop_val)
        else:
            max_pop = 20
            mean_pop = 20.0

        if day_temps:
            t_min = min(day_temps)
            t_max = max(day_temps)
            t_mean = sum(day_temps) / len(day_temps)
        elif w_tmin_val is not None and w_tmax_val is not None:
            t_min = w_tmin_val
            t_max = w_tmax_val
            t_mean = (t_min + t_max) / 2.0
        else:
            t_min = -2.0
            t_max = 4.0
            t_mean = 1.0

        days_out.append({
            'date': d_str,
            'weekday': ('月', '火', '水', '木', '金', '土', '日')[target_d.weekday()],
            'is_short': is_short and len(valid_spops) > 0,
            'max_pop': max_pop,
            'mean_pop': mean_pop,
            't_min': t_min,
            't_max': t_max,
            't_mean': t_mean,
            'wind_txt': wind_txt,
            'reliability': '短期' if (is_short and len(valid_spops) > 0) else w_rel_val,
            'slot_pops': slot_pops,
            'slot_temps': slot_temps,
        })

    return days_out

def build_feature_row(hist_medians, amedas_data, day_info):
    row = dict(hist_medians)

    for st_name, code in AMEDAS_CODES.items():
        st_obs = amedas_data.get(code, {})
        t_val = safe_get(st_obs.get('temp', ()), 0)
        p_val = safe_get(st_obs.get('precipitation1h', ()), 0)
        if t_val is not None and f'{st_name}_temp' in row:
            row[f'{st_name}_temp'] = float(t_val)
        if p_val is not None and f'{st_name}_precip' in row:
            row[f'{st_name}_precip'] = float(p_val) * 6.0

    est_precip = max(0.0, (day_info.get('mean_pop', 0) - 25.0) * 0.35)
    t_mean = day_info.get('t_mean', 0.0)
    deg, spd = parse_wind_text(day_info.get('wind_txt', '北西の風'))
    rad = math.radians(deg)
    u_w = -spd * math.sin(rad)
    v_w = -spd * math.cos(rad)

    for k in list(row.keys()):
        if k.endswith('_temp') and '_lag' not in k:
            row[k] = t_mean
        elif k.endswith('_precip') and '_lag' not in k:
            row[k] = est_precip
        elif k.endswith('_u_wind') and '_lag' not in k:
            row[k] = u_w
        elif k.endswith('_v_wind') and '_lag' not in k:
            row[k] = v_w

    if 'press_diff_wajima_hachijo' in row:
        if 270.0 <= deg <= 350.0 and t_mean <= 2.0:
            row['press_diff_wajima_hachijo'] = max(row.get('press_diff_wajima_hachijo', 8.0), 14.0)
    if 'press_diff_takada_hachijo' in row:
        if 270.0 <= deg <= 350.0 and t_mean <= 2.0:
            row['press_diff_takada_hachijo'] = max(row.get('press_diff_takada_hachijo', 8.0), 13.5)

    return row

FALLBACK_MODELS = {
    'kamiichi_snow': (('hakuba_snow', 0.4), ('otari_snow', 0.3), ('nou_snow', 0.3)),
    'ashikura_snow': (('hakuba_snow', 0.4), ('otari_snow', 0.3), ('nou_snow', 0.3)),
    'miyamae_snow': (('shirakawa_snow', 0.4), ('nagataki_snow', 0.3), ('hakuba_snow', 0.3)),
    'hirugano_snow': (('nagataki_snow', 0.6), ('shirakawa_snow', 0.4)),
}

def _resolve_model_list(models, raw_models):
    resolved = []
    for m_key, weight in raw_models:
        if m_key in models:
            resolved.append((m_key, weight))
        elif m_key in FALLBACK_MODELS:
            for fb_key, fb_w in FALLBACK_MODELS[m_key]:
                if fb_key in models:
                    resolved.append((fb_key, weight * fb_w))
    # 該当するキーが1つも無い場合は、学習済みモデル全体の平均を自動使用する
    if not resolved and len(models) > 0:
        w = 1.0 / len(models)
        resolved = [(k, w) for k in models.keys()]
    return resolved

def _pick_valid_area(areas, area_idx, required_key):
    if not areas:
        return {}
    cand = safe_get(areas, area_idx, None)
    if isinstance(cand, dict) and cand.get(required_key):
        return cand
    for a in areas:
        if isinstance(a, dict) and a.get(required_key):
            return a
    return safe_get(areas, 0, {})


def predict_area_7days(models, hist_medians, amedas_data, forecasts, area_cfg):
    timeline = extract_forecast_timeline(forecasts, area_cfg.get('office'), area_cfg.get('area_idx', 0))
    elev_diff = area_cfg.get('elev', 1000) - area_cfg.get('base_elev', 500)
    lapse_temp = -0.006 * elev_diff
    elev_gain = area_cfg.get('elev_gain', 1.0)
    snow_type = area_cfg.get('snow_type', 'neutral')
    active_models = _resolve_model_list(models, area_cfg.get('models', ()))

    results = list()
    for day_info in timeline:
        feat_dict = build_feature_row(hist_medians, amedas_data, day_info)
        raw_snow = 0.0
        for m_key, weight in active_models:
            m_pack = models.get(m_key)
            if not m_pack:
                continue
            mdl = m_pack.get('model')
            f_cols = m_pack.get('features', ())
            x_vec = pd.DataFrame((tuple(feat_dict.get(c, 0.0) for c in f_cols),), columns=f_cols)

            pred_val = max(0.0, float(safe_get(mdl.predict(x_vec), 0, 0.0)))
            raw_snow += pred_val * weight


        alt_t_mean = day_info.get('t_mean', 0.0) + lapse_temp
        alt_t_min = day_info.get('t_min', 0.0) + lapse_temp

        if alt_t_mean <= -1.0:
            snow_ratio = 1.0
        elif alt_t_mean >= 1.5:
            snow_ratio = 0.0 if alt_t_min > 0.0 else 0.25
        else:
            snow_ratio = (1.5 - alt_t_mean) / 2.5

        wind_mult = 1.0
        if day_info.get('is_short'):
            deg, _ = parse_wind_text(day_info.get('wind_txt', ''))
            if snow_type == 'sato' and (290.0 <= deg <= 360.0 or 0.0 <= deg <= 20.0):
                wind_mult = 1.18
            elif snow_type == 'yama' and (210.0 <= deg <= 285.0):
                wind_mult = 1.20

        pop_factor = 1.0
        mp = day_info.get('max_pop', 0)
        if mp < 30:
            pop_factor = 0.15
        elif mp < 50:
            pop_factor = 0.65

        daily_snow = round(raw_snow * elev_gain * snow_ratio * wind_mult * pop_factor, 1)

        slot_snows = {0: 0.0, 6: 0.0, 12: 0.0, 18: 0.0}
        if day_info.get('is_short') and daily_snow > 0:
            spops = day_info.get('slot_pops', {})
            stemps = day_info.get('slot_temps', {})
            weights = {}
            w_sum = 0.0
            for hr in (0, 6, 12, 18):
                p_val = spops.get(hr)
                p_num = float(p_val) if p_val is not None else 10.0
                t_list = stemps.get(hr, ())
                t_val = (sum(t_list) / len(t_list) + lapse_temp) if t_list else alt_t_mean
                t_fac = 1.0 if t_val <= 0.0 else (0.3 if t_val <= 1.5 else 0.0)
                w = max(0.0, p_num) * t_fac
                weights[hr] = w
                w_sum += w
            if w_sum > 0:
                for hr in (0, 6, 12, 18):
                    slot_snows[hr] = round(daily_snow * (weights[hr] / w_sum), 1)
            else:
                for hr in (0, 6, 12, 18):
                    slot_snows[hr] = round(daily_snow / 4.0, 1)

        results.append({
            'date': day_info.get('date'),
            'weekday': day_info.get('weekday'),
            'is_short': day_info.get('is_short'),
            'snow': daily_snow,
            'alt_t_min': round(day_info.get('t_min', 0.0) + lapse_temp, 1),
            'alt_t_max': round(day_info.get('t_max', 0.0) + lapse_temp, 1),
            'max_pop': day_info.get('max_pop'),
            'wind_txt': day_info.get('wind_txt'),
            'reliability': day_info.get('reliability'),
            'slot_snows': slot_snows,
        })

    return results
def load_hist_medians():
    df = pd.read_csv('weather_history_10years_v2.csv')
    num_df = df.select_dtypes(include=(np.number,))
    med = num_df.median().fillna(0.0).to_dict()
    base_keys = list(med.keys())
    for lag in (1, 2, 3):
        for k in base_keys:
            med[f'{k}_lag{lag}'] = med.get(k, 0.0)
    return med


def main():
    print('================================================================================')
    print('   広域バックカントリー ＆ 長野市・飯綱原 積雪予報AI (統合版 v2)')
    print('================================================================================')

    with open('snow_models_v2.pkl', 'rb') as f:
        models = pickle.load(f)

    hist_medians = load_hist_medians()
    amedas_data, obs_time = fetch_latest_amedas()
    forecasts = fetch_jma_forecasts()

    # 1. 現在積雪深のリアルタイム表示（長野市・飯綱原）
    nagano_obs = amedas_data.get('48156', {})
    n_snow = safe_get(nagano_obs.get('snow', ()), 0)
    n_temp = safe_get(nagano_obs.get('temp', ()), 0)
    n_snow_str = f'{int(n_snow)} cm' if n_snow is not None else '欠測/0 cm'
    n_temp_str = f'{float(n_temp):.1f} ℃' if n_temp is not None else '-'

    iizuna_snow, iizuna_temp, iizuna_src = fetch_iizunahara_telemetry(amedas_data)
    i_temp_str = f'{iizuna_temp:.1f} ℃' if iizuna_temp is not None else '-'

    print(f'\n【現在の積雪深・実況】 (観測時刻: {obs_time})')
    print(f'  ・長野市（市街地 / 標高418m）  : 積雪 {n_snow_str:<8} | 気温 {n_temp_str}')
    print(f'  ・飯綱原（飯綱高原 / 標高1050m）: 積雪 {iizuna_snow} cm     | 気温 {i_temp_str}  [{iizuna_src}]')

    # 2. 生活・除雪別枠エリアの7日間予報＆除雪アラート
    print('\n--------------------------------------------------------------------------------')
    print('【生活・除雪エリア 週間降雪予測（cm）】 ※日降雪15cm以上または夜間10cm以上で要除雪')
    print('--------------------------------------------------------------------------------')
    living_results = {}
    for l_cfg in LIVING_AREAS:
        res_days = predict_area_7days(models, hist_medians, amedas_data, forecasts, l_cfg)
        living_results[l_cfg.get('name')] = res_days
        if not res_days:
            continue
        header_dates = ' | '.join(f"{d.get('date')[5:]}({d.get('weekday')})" for d in res_days)
        vals_str = ' | '.join(f"{d.get('snow'):>5.1f}cm" for d in res_days)
        total_7d = sum(d.get('snow', 0.0) for d in res_days)
        print(f"  拠点名               | {header_dates} | 7日計")
        break

    for l_name, res_days in living_results.items():
        if not res_days:
            continue
        vals_str = ' | '.join(f"{d.get('snow'):>5.1f}cm" for d in res_days)
        total_7d = sum(d.get('snow', 0.0) for d in res_days)
        alerts = list()
        for d in res_days:
            s_day = d.get('snow', 0.0)
            s_night = d.get('slot_snows', {}).get(0, 0.0) + d.get('slot_snows', {}).get(18, 0.0)
            if s_day >= 15.0 or s_night >= 10.0:
                alerts.append(f"{d.get('date')[5:]}({d.get('weekday')}):{s_day:.0f}cm")
        alert_txt = f" 【要除雪: {', '.join(alerts)}】" if alerts else ''
        print(f"  {l_name:<18} | {vals_str} | {total_7d:>5.1f}cm{alert_txt}")

    # 3. 全12山域の7日間降雪予測
    print('\n--------------------------------------------------------------------------------')
    print('【バックカントリー全12山域 7日間新雪予測（cm / 標高換算）】')
    print('--------------------------------------------------------------------------------')
    bc_results = {}
    first_days = None
    for m_cfg in MOUNTAIN_AREAS:
        res_days = predict_area_7days(models, hist_medians, amedas_data, forecasts, m_cfg)
        bc_results[m_cfg.get('name')] = (m_cfg.get('elev'), res_days)
        if res_days and first_days is None:
            first_days = res_days

    if first_days:
        h_dates = ' | '.join(f"{d.get('date')[5:]}({d.get('weekday')})" for d in first_days)
        h_rels = ' | '.join(f"  [{d.get('reliability'):^2}] " for d in first_days)
        print(f"  山域（想定標高）     | {h_dates} | 7日計")
        print(f"  予測種別/JMA信頼度   | {h_rels} |")
        print('  ' + '-' * 94)

    for m_name, (elev, res_days) in bc_results.items():
        if not res_days:
            continue
        label = f"{m_name}({elev}m)"
        vals_str = ' | '.join(f"{d.get('snow'):>5.1f}cm" for d in res_days)
        total_7d = sum(d.get('snow', 0.0) for d in res_days)
        print(f"  {label:<20} | {vals_str} | {total_7d:>5.1f}cm")

    # 4. 短期（今日〜明後日）時間帯別降雪タイムライン
    print('\n--------------------------------------------------------------------------------')
    print('【短期（今日〜明後日）時間帯別 降雪タイムライン（cm）】 ※朝イチパウダー・早朝除雪の目安')
    print('--------------------------------------------------------------------------------')
    target_short_names = (
        '飯綱原（飯綱高原）',
        '白馬・八方/栂池',
        '戸隠・黒姫・佐渡山',
        '妙高・関山・鍋倉',
        '野沢温泉・毛無山',
        '志賀高原・横手山',
        '立山・室堂',
    )
    all_combined = {**living_results, **{k: v[1] for k, v in bc_results.items()}}

    for t_name in target_short_names:
        r_days = all_combined.get(t_name, ())
        short_days = [d for d in r_days if d.get('is_short')]
        if not short_days:
            continue
        print(f"\n  ■ {t_name}")
        for d in short_days:
            ss = d.get('slot_snows', {})
            s0, s6, s12, s18 = ss.get(0, 0.0), ss.get(6, 0.0), ss.get(12, 0.0), ss.get(18, 0.0)
            print(
                f"    {d.get('date')[5:]}({d.get('weekday')}) 計{d.get('snow'):>4.1f}cm "
                f"[0-6時:{s0:>4.1f} | 6-12時:{s6:>4.1f} | 12-18時:{s12:>4.1f} | 18-24時:{s18:>4.1f}] "
                f"気温:{d.get('alt_t_min')}〜{d.get('alt_t_max')}℃ 風:{d.get('wind_txt')}"
            )


if __name__ == '__main__':
    main()
