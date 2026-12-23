import math
from datetime import datetime

AREA_COORDS = {
    '長野市（市街地）': (36.65, 138.19),
    '飯綱原（飯綱高原）': (36.73, 138.15),
    '白馬・八方/栂池': (36.70, 137.83),
    'シャルマン火打・能生': (37.05, 138.01),
    '戸隠・黒姫・佐渡山': (36.81, 138.11),
    '妙高・関山・鍋倉': (36.93, 138.18),
    '新潟焼山・火打山': (36.92, 138.04),
    '野沢温泉・毛無山': (36.92, 138.45),
    '志賀高原・横手山': (36.68, 138.51),
    '浅間山・黒斑山': (36.40, 138.51),
    '立山・室堂': (36.58, 137.60),
    '乗鞍岳・位ヶ原': (36.12, 137.56),
    '大日ヶ岳・ひるがの': (36.00, 136.88),
    '白川郷・三方岩周辺': (36.26, 136.89),
}

AREA_PATTERN_GROUP = {
    '白馬・八方/栂池': 'oito',
    '立山・室堂': 'oito',
    '乗鞍岳・位ヶ原': 'oito',
    '大日ヶ岳・ひるがの': 'oito',
    '白川郷・三方岩周辺': 'oito',
    '戸隠・黒姫・佐渡山': 'shinetsu',
    '妙高・関山・鍋倉': 'shinetsu',
    '新潟焼山・火打山': 'shinetsu',
    'シャルマン火打・能生': 'shinetsu',
    '野沢温泉・毛無山': 'iiyama',
    '志賀高原・横手山': 'shiga',
    '浅間山・黒斑山': 'nangan',
    '長野市（市街地）': 'nagano_city',
    '飯綱原（飯綱高原）': 'iizuna',
}


def _safe_val(arr):
    if isinstance(arr, (list, tuple)) and len(arr) > 0 and arr[0] is not None:
        return float(arr[0])
    if isinstance(arr, (int, float)):
        return float(arr)
    return None


def _deg_to_dir(deg):
    if deg is None:
        return '-'
    dirs = ['北', '北北東', '北東', '東北東', '東', '東南東', '南東', '南南東',
            '南', '南南西', '南西', '西南西', '西', '西北西', '北西', '北北西']
    idx = int((deg + 11.25) / 22.5) % 16
    return dirs[idx]


def analyze_upper_air_from_jma(amedas_data, forecasts, target_lat=36.70):
    wajima = amedas_data.get('56227', {})
    hachijo = amedas_data.get('44263', {})
    itoigawa = amedas_data.get('54236', {})
    teradomari = amedas_data.get('54181', {})

    p_wajima = _safe_val(wajima.get('normalPressure')) or _safe_val(wajima.get('pressure'))
    p_hachijo = _safe_val(hachijo.get('normalPressure')) or _safe_val(hachijo.get('pressure'))
    diff_wh = round(p_wajima - p_hachijo, 1) if (p_wajima and p_hachijo) else 0.0

    # 糸魚川・寺泊の沿岸風実況（長野市大雪判定用）
    w_ito = _safe_val(itoigawa.get('wind')) or 0.0
    w_ter = _safe_val(teradomari.get('wind')) or 0.0
    coast_wind_max = max(w_ito, w_ter)

    # 輪島地上気温から850hPa・500hPa気温を推定
    t_wajima = _safe_val(wajima.get('temp'))
    base_t850 = round(t_wajima - 8.5, 1) if t_wajima is not None else -6.0
    base_t500 = round(base_t850 - 24.5, 1)

    # 気圧傾度から風向・風速を推定
    if diff_wh >= 12.0:
        wdir_deg = 315.0  # 北西
        wspd850 = round(14.0 + (diff_wh - 12.0) * 0.8, 1)
    elif diff_wh >= 6.0:
        wdir_deg = 290.0  # 西北西
        wspd850 = round(9.0 + (diff_wh - 6.0) * 0.8, 1)
    elif diff_wh >= 1.0:
        wdir_deg = 270.0  # 西
        wspd850 = round(6.0 + diff_wh * 0.5, 1)
    elif diff_wh <= -4.0:
        wdir_deg = 90.0   # 南岸低気圧（東〜北東気流）
        wspd850 = round(8.0 + abs(diff_wh) * 0.6, 1)
    else:
        wdir_deg = 320.0
        wspd850 = 6.0

    # 気象台ルールに基づく大雪パターン判定
    pattern_code = 'normal'
    pattern_label = '通常冬型・標準'

    if diff_wh <= -4.0 and base_t850 <= 0.0:
        pattern_code = 'nangan'
        pattern_label = '南岸低気圧型（中部・南部〜全域雪）'
    elif base_t500 <= -35.0 or base_t850 <= -10.0:
        if (wspd850 >= 15.0 or coast_wind_max >= 10.0) and 300.0 <= wdir_deg <= 350.0:
            pattern_code = 'nagano_heavy'
            pattern_label = '長野市大雪型（強い北西風＋沿岸強風）'
        elif 260.0 <= wdir_deg <= 295.0:
            pattern_code = 'oito_heavy'
            pattern_label = '北西部山沿い型（大糸線・西〜西北西）'
        else:
            pattern_code = 'shinetsu_heavy'
            pattern_label = '北部全域型（信越線・北西季節風最盛期）'
    elif -10.0 < base_t850 <= -6.5 and 3.0 <= diff_wh <= 9.0:
        pattern_code = 'iiyama_heavy'
        pattern_label = '北東部局地型（飯山線・季節風衰弱期）'

       result = {}
    from datetime import timedelta
    today = datetime.now().date()
    dates = [(today + timedelta(days=i)).strftime('%Y-%m-%d') for i in range(7)]

    nagano_fc = forecasts.get('200000', {})
    dates = nagano_fc.get('dates', [])
    if not dates:
        today_str = datetime.now().strftime('%Y-%m-%d')
        dates = [today_str]

    for idx, d_str in enumerate(dates):
        decay = max(0.5, 1.0 - idx * 0.12)
        result[d_str] = {
            't850': round(base_t850 * decay + (-5.0) * (1 - decay), 1),
            't500': round(base_t500 * decay + (-28.0) * (1 - decay), 1),
            'wspd850': round(wspd850 * decay + 8.0 * (1 - decay), 1),
            'wdir_deg': wdir_deg,
            'dir_txt': _deg_to_dir(wdir_deg),
            'diff_wh': diff_wh,
            'coast_wind': coast_wind_max,
            'pattern_code': pattern_code if idx <= 1 else 'normal',
            'pattern_label': pattern_label if idx <= 1 else '週間予報（標準解析）',
        }
    return result


def calc_upper_air_multiplier(u_info, snow_type='neutral', area_name=''):
    if not u_info:
        return 1.0

    p_code = u_info.get('pattern_code', 'normal')
    grp = AREA_PATTERN_GROUP.get(area_name, '')
    mult = 1.0

    if p_code == 'oito_heavy':
        if grp == 'oito':
            mult = 1.35
        elif grp in ('nagano_city', 'shiga', 'nangan'):
            mult = 0.70
    elif p_code == 'shinetsu_heavy':
        if grp in ('shinetsu', 'iizuna'):
            mult = 1.35
        elif grp == 'oito':
            mult = 1.15
    elif p_code == 'iiyama_heavy':
        if grp == 'iiyama':
            mult = 1.30
        elif grp in ('oito', 'nagano_city'):
            mult = 0.85
    elif p_code == 'nagano_heavy':
        if grp == 'nagano_city':
            mult = 1.60
        elif grp in ('iizuna', 'shinetsu', 'iiyama'):
            mult = 1.35
    elif p_code == 'nangan':
        if grp in ('nangan', 'nagano_city', 'iizuna', 'shiga'):
            mult = 1.40
        elif grp in ('oito', 'shinetsu'):
            mult = 1.10

    return round(mult, 2)
