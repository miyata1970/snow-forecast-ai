import os
import pickle
import numpy as np
import pandas as pd
from sklearn.ensemble import GradientBoostingRegressor
import streamlit as st
import predict_weekly_v2 as v2
import upper_air_v3 as ua
import logger_v3 as lg

os.chdir(os.path.dirname(os.path.abspath(__file__)))

st.set_page_config(
    page_title='広域BC・長野 積雪予報AI',
    page_icon='🏔️',
    layout='wide',
)

def _dir_to_deg(val):
    dirs = {
        '北': 0, '北北東': 22.5, '北東': 45, '東北東': 67.5,
        '東': 90, '東南東': 112.5, '南東': 135, '南南東': 157.5,
        '南': 180, '南南西': 202.5, '南西': 225, '西南西': 247.5,
        '西': 270, '西北西': 292.5, '北西': 315, '北北西': 337.5,
    }
    s = str(val).strip()
    return dirs.get(s, np.nan)

def _train_models_from_csv():
    df = pd.read_csv('weather_history_10years_v2.csv')
    df['date_dt'] = pd.to_datetime(df.get('date'))
    df = df.sort_values('date_dt').reset_index(drop=True)

    if 'hachijo_press' in df.columns and 'wajima_press' in df.columns:
        df['press_diff_wajima_hachijo'] = df.get('hachijo_press') - df.get('wajima_press')
    if 'hachijo_press' in df.columns and 'takada_press' in df.columns:
        df['press_diff_takada_hachijo'] = df.get('hachijo_press') - df.get('takada_press')

    for st_name in ('wajima', 'takada', 'hachijo', 'karuizawa'):
        if f'{st_name}_wind_dir' in df.columns and f'{st_name}_wind_spd' in df.columns:
            deg = df.get(f'{st_name}_wind_dir').map(_dir_to_deg)
            rad = np.deg2rad(deg.fillna(0))
            wspd = pd.to_numeric(df.get(f'{st_name}_wind_spd'), errors='coerce').fillna(0)
            df[f'{st_name}_u_wind'] = -wspd * np.sin(rad)
            df[f'{st_name}_v_wind'] = -wspd * np.cos(rad)

    exclude_suffixes = ('_snow', '_wind_dir')
    base_features = [
        c for c in df.columns
        if c not in ('date', 'date_dt') and not c.endswith(exclude_suffixes)
    ]

    lag_dict = {}
    for lag in (1, 2, 3):
        for col in base_features:
            shifted = df.get(col).shift(lag)
            valid_mask = (df.get('date_dt') - df.get('date_dt').shift(lag)).dt.days == lag
            lag_dict[f'{col}_lag{lag}'] = np.where(valid_mask, shifted, np.nan)

    feat_df = pd.concat((df.loc[:, base_features], pd.DataFrame(lag_dict, index=df.index)), axis=1)
    feat_df = feat_df.dropna(axis=1, how='all')
    feat_df = feat_df.fillna(feat_df.median()).fillna(0.0)
    feature_cols = list(feat_df.columns)

    target_cols = [
        c for c in df.columns
        if c.endswith('_snow') and not c.startswith(('wajima', 'takada', 'hachijo'))
    ]
    models = {}

    for t_col in target_cols:
        y = df.get(t_col).fillna(0).values
        if np.sum(y > 0) < 15:
            continue

        model = GradientBoostingRegressor(
            n_estimators=250,
            learning_rate=0.05,
            max_depth=4,
            subsample=0.8,
            random_state=42
        )
        model.fit(feat_df, y)
        models[t_col] = {
            'model': model,
            'features': feature_cols,
        }

    try:
        with open('snow_models_v2.pkl', 'wb') as f:
            pickle.dump(models, f)
    except Exception:
        pass

    return models

@st.cache_resource
def load_ml_assets():
    models = None
    if os.path.exists('snow_models_v2.pkl'):
        try:
            with open('snow_models_v2.pkl', 'rb') as f:
                models = pickle.load(f)
        except Exception:
            models = None

    if models is None:
        models = _train_models_from_csv()

    hist_medians = v2.load_hist_medians()
    return models, hist_medians

def predict_with_upper_air(models, hist_medians, amedas_data, forecasts, area_cfg, upper_cache, bias_factor=1.0):
    name = area_cfg.get('name')
    lat, _ = ua.AREA_COORDS.get(name, (36.70, 137.83))
    key = round(lat, 1)
    if key not in upper_cache:
        upper_cache[key] = ua.analyze_upper_air_from_jma(amedas_data, forecasts, lat)
    u_days = upper_cache[key]

    res_days = v2.predict_area_7days(models, hist_medians, amedas_data, forecasts, area_cfg)
    snow_type = area_cfg.get('snow_type', 'neutral')

    for idx, d in enumerate(res_days):
        u_info = u_days.get(d.get('date'))
        mult = ua.calc_upper_air_multiplier(u_info, snow_type, name)
        new_snow = round(d.get('snow', 0.0) * mult * bias_factor, 1)
        d['snow'] = new_snow

        if idx <= 2:
            d['is_short'] = True
            ss = d.get('slot_snows', {})
            old_sum = sum(ss.values())
            if old_sum > 0.0 and new_snow > 0.0:
                ratio = new_snow / old_sum
                d['slot_snows'] = {k: round(v * ratio, 1) for k, v in ss.items()}
            elif new_snow > 0.0:
                q = round(new_snow / 4.0, 1)
                d['slot_snows'] = {0: q, 6: q, 12: q, 18: q}
    return res_days
def build_summary_df(rows_dict, show_rel=True, check_alert=False):
    records = []
    date_cols = []
    for a_name, (elev, days) in rows_dict.items():
        if not date_cols:
            date_cols = [f"{d.get('date')[5:]}({d.get('weekday')})" for d in days]
        row = {'エリア': a_name, '標高': f'{elev}m'}
        total_7d = 0.0
        alert_flag = False
        for d in days:
            col = f"{d.get('date')[5:]}({d.get('weekday')})"
            val = float(d.get('snow', 0.0))
            total_7d += val
            if check_alert and val >= 15.0:
                alert_flag = True
            row[col] = f'{val:.1f}' if val > 0 else '-'
        row['7日計(cm)'] = round(total_7d, 1)
        if show_rel and days:
            row['信頼度'] = days[0].get('rel', '-')
        if check_alert:
            row['除雪目安'] = '⚠️要除雪' if alert_flag else '通常'
        records.append(row)
    return pd.DataFrame(records)

def main():
    st.title('🏔️ 広域BC ＆ 長野市・飯綱原 積雪予報AI (v3.8 Web)')

    if st.button('🔄 最新気象データに更新'):
        st.cache_data.clear()

    with st.spinner('AIモデルの準備・気象庁データの解析・バイアス補正を実行中...'):
        models, hist_medians = load_ml_assets()
        amedas_data, obs_time = v2.fetch_latest_amedas()
        forecasts = v2.fetch_jma_forecasts()
        upper_cache = {}
        base_upper = ua.analyze_upper_air_from_jma(amedas_data, forecasts, 36.70)
        upper_cache[round(36.70, 1)] = base_upper

        bias_factors, bias_info = lg.compute_area_bias_factors()

        living_rows = {}
        for l_cfg in v2.LIVING_AREAS:
            b_fac = bias_factors.get(l_cfg.get('name'), 1.0)
            days = predict_with_upper_air(models, hist_medians, amedas_data, forecasts, l_cfg, upper_cache, b_fac)
            living_rows[l_cfg.get('name')] = (l_cfg.get('elev'), days)

        bc_rows = {}
        for m_cfg in v2.MOUNTAIN_AREAS:
            b_fac = bias_factors.get(m_cfg.get('name'), 1.0)
            days = predict_with_upper_air(models, hist_medians, amedas_data, forecasts, m_cfg, upper_cache, b_fac)
            bc_rows[m_cfg.get('name')] = (m_cfg.get('elev'), days)

        all_rows = {**living_rows, **bc_rows}
        total_rec, verified, storage_status = lg.update_and_verify_log(amedas_data, obs_time, all_rows)

    active_bias_cnt = len(bias_factors)
    st.caption(f'観測時刻: {obs_time} ｜ ログ状態: {storage_status}（累計 {total_rec}件 / 自動バイアス補正適用: {active_bias_cnt}エリア）')

    nagano_obs = amedas_data.get('48156', {})
    n_snow = v2.safe_get(nagano_obs.get('snow', ()), 0)
    n_temp = v2.safe_get(nagano_obs.get('temp', ()), 0)
    iizuna_snow, iizuna_temp, iizuna_src = v2.fetch_iizunahara_telemetry(amedas_data)

    first_u = next(iter(base_upper.values())) if base_upper else {}
    diff_wh = first_u.get('diff_wh', 0.0)
    coast_w = first_u.get('coast_wind', 0.0)
    pattern_label = first_u.get('pattern_label', '通常冬型・標準')

    st.info(f'🧭 **本日の降雪分布パターン判定**: **{pattern_label}** （気圧傾度: {diff_wh:+.1f} hPa / 沿岸最大風速[糸魚川・寺泊]: {coast_w:.1f} m/s）')

    c1, c2, c3 = st.columns(3)
    c1.metric('長野市 (418m)', f"{int(n_snow) if n_snow is not None else 0} cm", f"{float(n_temp):.1f} ℃" if n_temp is not None else '-')
    c2.metric('飯綱原 (1050m)', f'{iizuna_snow} cm', f"{iizuna_temp:.1f} ℃ ({iizuna_src})" if iizuna_temp is not None else iizuna_src)
    c3.metric('気圧傾度 (輪島−八丈島)', f'{diff_wh:+.1f} hPa', '強い冬型 (+10hPa↑)' if diff_wh >= 10.0 else '標準気圧配置')

    tab1, tab2, tab3, tab4 = st.tabs(['⛷️ BC全12山域', '🏠 生活・除雪', '⏱️ 短期タイムライン', '🌤️ 高層寒気・ログ'])

    with tab1:
        st.subheader('バックカントリー全12山域 7日間新雪予測 (cm)')
        st.dataframe(build_summary_df(bc_rows, show_rel=True, check_alert=False), use_container_width=True, hide_index=True)

    with tab2:
        st.subheader('生活・除雪エリア 週間降雪予測 (cm)')
        st.dataframe(build_summary_df(living_rows, show_rel=False, check_alert=True), use_container_width=True, hide_index=True)

    with tab3:
        st.subheader('短期（今日〜明後日）時間帯別 降雪タイムライン (cm)')
        target_names = [
            '飯綱原（飯綱高原）', '白馬・八方/栂池', '戸隠・黒姫・佐渡山',
            '妙高・関山・鍋倉', '野沢温泉・毛無山', '志賀高原・横手山', '立山・室堂',
        ]
        selected = st.selectbox('表示エリアを選択', target_names, index=1)
        pair = all_rows.get(selected)
        if pair:
            _, r_days = pair
            tl_rows = []
            for d in r_days:
                if d.get('is_short'):
                    ss = d.get('slot_snows', {})
                    tl_rows.append({
                        '日付': f"{d.get('date')[5:]}({d.get('weekday')})",
                        '合計(cm)': d.get('snow'),
                        '0-6時': ss.get(0, 0.0),
                        '6-12時': ss.get(6, 0.0),
                        '12-18時': ss.get(12, 0.0),
                        '18-24時': ss.get(18, 0.0),
                        '標高気温': f"{d.get('alt_t_min')}〜{d.get('alt_t_max')}℃",
                        '風': d.get('wind_txt'),
                    })
            st.dataframe(pd.DataFrame(tl_rows), use_container_width=True, hide_index=True)

    with tab4:
        st.subheader('高層天気図 ＆ 降雪分布パターン解析（北信・白馬エリア上空）')
        u_rows = []
        for d_str in sorted(base_upper.keys()):
            info = base_upper[d_str]
            u_rows.append({
                '日付': d_str[5:],
                'パターン判定': info.get('pattern_label', '-'),
                '850hPa気温': f"{info.get('t850'):.1f}℃" if info.get('t850') is not None else '-',
                '850hPa風': f"{info.get('dir_txt', '-')} ({info.get('wspd850'):.1f}m/s)" if info.get('wspd850') is not None else '-',
                '500hPa寒気': f"{info.get('t500'):.1f}℃" if info.get('t500') is not None else '-',
            })
        st.dataframe(pd.DataFrame(u_rows), use_container_width=True, hide_index=True)

        st.subheader('山域別 自動バイアス補正状況（実績ログ学習）')
        if bias_info:
            b_rows = []
            for a_name, b_data in sorted(bias_info.items()):
                b_rows.append({
                    'エリア': a_name,
                    '自動補正倍率': f"× {b_data['factor']:.2f}",
                    '学習サンプル数': f"{b_data['samples']}回",
                    '過去予測累計': f"{b_data['pred_sum']:.1f} cm",
                    '過去実況累計': f"{b_data['act_sum']:.1f} cm",
                })
            st.dataframe(pd.DataFrame(b_rows), use_container_width=True, hide_index=True)
        else:
            st.info('各山域の降雪実況サンプルが3件以上蓄積されると、ここに自動計算された補正倍率が表示されます（それまでは標準の ×1.00 で計算されます）。')

            try:
            ws_tmp = lg._get_gspread_worksheet()
            if ws_tmp is not None:
                ws_tmp.spreadsheet.share('miyata1970@gmail.com', perm_type='user', role='writer', notify=False)
                st.link_button('📊 Googleスプレッドシート（snow_forecast_log）を直接開く', ws_tmp.spreadsheet.url)
        except Exception:
            pass


        st.subheader('過去の予測と実況の答え合わせ')
        if verified:
            v_df = pd.DataFrame(verified, columns=['エリア', '何日前予測', '予測(cm)', '実況(cm)', '誤差(cm)'])
            st.dataframe(v_df, use_container_width=True, hide_index=True)
        else:
            st.info('本日の実況突合データはまだありません（次回以降、対象日にアクセスすると自動表示されます）。')

if __name__ == '__main__':
    main()
