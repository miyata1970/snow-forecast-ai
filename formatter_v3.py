import unicodedata


def pad_jp(text, width, align='left'):
    s = str(text)
    cur_w = sum(2 if unicodedata.east_asian_width(ch) in ('F', 'W', 'A') else 1 for ch in s)
    pad = max(0, width - cur_w)
    if align == 'right':
        return ' ' * pad + s
    if align == 'center':
        left = pad // 2
        return ' ' * left + s + ' ' * (pad - left)
    return s + ' ' * pad


def print_snow_table(title, rows_dict, show_rel=False, check_snow_alert=False):
    col_w = 30
    line_w = col_w + 88
    print('\n' + '-' * line_w)
    print(title)
    print('-' * line_w)
    first_days = next((v[1] for v in rows_dict.values() if v and v[1]), None)
    if not first_days:
        print('  データなし')
        return

    h_dates = ' | '.join(pad_jp(f"{d.get('date')[5:]}({d.get('weekday')})", 9, 'center') for d in first_days)
    print(f"  {pad_jp('拠点・山域（想定標高）', col_w)} | {h_dates} | {pad_jp('7日計', 7, 'right')}")

    if show_rel:
        h_rels = ' | '.join(pad_jp(f"[{d.get('reliability')}]", 9, 'center') for d in first_days)
        print(f"  {pad_jp('予測種別 / JMA信頼度', col_w)} | {h_rels} |")

    print('  ' + '-' * (line_w - 2))

    for name, (elev, days) in rows_dict.items():
        if not days:
            continue
        label = f"{name}({elev}m)" if elev else name
        vals = ' | '.join(pad_jp(f"{d.get('snow'):.1f}cm", 9, 'right') for d in days)
        tot = sum(d.get('snow', 0.0) for d in days)
        alert_txt = ''
        if check_snow_alert:
            alerts = list()
            for d in days:
                s_day = d.get('snow', 0.0)
                ss = d.get('slot_snows', {})
                s_night = ss.get(0, 0.0) + ss.get(18, 0.0)
                if s_day >= 15.0 or s_night >= 10.0:
                    alerts.append(f"{d.get('date')[5:]}({d.get('weekday')}):{s_day:.0f}cm")
            if alerts:
                alert_txt = f"  【要除雪: {', '.join(alerts)}】"
        print(f"  {pad_jp(label, col_w)} | {vals} | {pad_jp(f'{tot:.1f}cm', 7, 'right')}{alert_txt}")
