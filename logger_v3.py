def _get_gspread_worksheet():
    if not HAS_GSPREAD:
        return None
    base = 'https://googleapis.com'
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
