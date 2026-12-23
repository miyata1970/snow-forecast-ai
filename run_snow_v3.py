import os
os.chdir(os.path.dirname(os.path.abspath(__file__)))

import pickle
import predict_weekly_v2 as v2
import upper_air_v3 as ua
import formatter_v3 as fmt
import logger_v3 as lg


def predict_with_upper_air(models, hist_medians, amedas_data, forecasts, area_cfg, upper_cache):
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
        new_snow = round(d.get('snow', 0.0) * mult, 1)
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


def main():
    print('=' * 118)
    print('   広域バックカントリー ＆ 長野市・飯綱原 積雪予報AI (統合版 v3.7 - 気象台大雪パターン解析＆自動ログ対応)')
    print('=' * 118)

    with open('snow_models_v2.pkl', 'rb') as f:
        models = pickle.load(f)
    hist_medians = v2.load_hist_medians()

    amedas_data, obs_time = v2.fetch_latest_amedas()
    forecasts = v2.fetch_jma_forecasts()

    upper_cache = {}
    base_upper = ua.analyze_upper_air_from_jma(amedas_data, forecasts, 36.70)
    upper_cache[round(36.70, 1)] = base_upper

    living_rows = {}
    for l_cfg in v2.LIVING_AREAS:
        days = predict_with_upper_air(models, hist_medians, amedas_data, forecasts, l_cfg, upper_cache)
        living_rows[l_cfg.get('name')] = (l_cfg.get('elev'), days)

    bc_rows = {}
    for m_cfg in v2.MOUNTAIN_AREAS:
        days = predict_with_upper_air(models, hist_medians, amedas_data, forecasts, m_cfg, upper_cache)
        bc_rows[m_cfg.get('name')] = (m_cfg.get('elev'), days)

    all_rows = {**living_rows, **bc_rows}
    total_rec, verified, storage_status = lg.update_and_verify_log(amedas_data, obs_time, all_rows)

    first_u = next(iter(base_upper.values())) if base_upper else {}
    pattern_label = first_u.get('pattern_label', '通常冬型・標準')
    coast_w = first_u.get('coast_wind', 0.0)
    diff_wh = first_u.get('diff_wh', 0.0)

    print(f'\n【観測時刻】 {obs_time} ｜ 【ログ保存】 {storage_status}（累計 {total_rec}件）')
    print(f'【気象台大雪パターン判定】 {pattern_label} （気圧傾度: {diff_wh:+.1f} hPa / 沿岸最大風速: {coast_w:.1f} m/s）\n')

    if hasattr(fmt, 'print_snow_table'):
        fmt.print_snow_table('【生活・除雪エリア 週間降雪予測 (cm)】', living_rows, check_snow_alert=True)
        fmt.print_snow_table('【バックカントリー全12山域 7日間新雪予測 (cm)】', bc_rows, show_rel=True)
    elif hasattr(fmt, 'print_living_table'):
        fmt.print_living_table(living_rows)
        fmt.print_bc_table(bc_rows)
    else:
        for section_title, rows_dict in [('【生活・除雪エリア】', living_rows), ('【BC全12山域】', bc_rows)]:
            print(section_title)
            for a_name, (elev, days) in rows_dict.items():
                vals = ' | '.join([f"{d.get('date')[5:]}:{d.get('snow', 0.0):.1f}" for d in days])
                tot = sum(d.get('snow', 0.0) for d in days)
                print(f"  {a_name} ({elev}m): {vals} ｜ 7日計:{tot:.1f}cm")
            print()

    if hasattr(fmt, 'print_short_timelines'):
        fmt.print_short_timelines(all_rows)
    if hasattr(fmt, 'print_upper_air_summary'):
        fmt.print_upper_air_summary(base_upper)

    if verified:
        print('\n【過去の予測と実況の答え合わせ】')
        for a_name, lead, pred, act, diff in verified:
            print(f'  ・{a_name} ({lead}日前予測): 予測 {pred:.1f}cm → 実況 {act:.1f}cm (誤差 {diff:+.1f}cm)')


if __name__ == '__main__':
    main()
