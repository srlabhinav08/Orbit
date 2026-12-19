from orbit.archive import transform_archive_csv


def test_archive_security_master_normalizes_nse_and_bse():
    nse = transform_archive_csv("nse_directory", [{
        "SYMBOL": "TCS", "NAME OF COMPANY": "Tata Consultancy Services Limited",
        "SERIES": "EQ", "ISIN NUMBER": "INE467B01029",
    }])
    bse = transform_archive_csv("bse_directory", [{
        "Security Code": "532540", "Tradingsymbol": "TCS",
        "Issuer Name": "TATA CONSULTANCY SERVICES LTD",
    }])
    assert nse[0]["dataset"] == "instruments"
    assert nse[0]["payload"]["exchange"] == "NSE"
    assert bse[0]["payload"]["exchange"] == "BSE"
    assert nse[0]["licence_reference"].endswith("/LICENSE")


def test_archive_corporate_actions_keep_multiple_same_day_rows():
    rows = transform_archive_csv("corporate_actions", [
        {"Symbol": "TCS", "Ex_Date": "2026-12-18", "Action_Type": "DIVIDEND",
         "Purpose": "Interim dividend", "Ratio_or_Amount": "11.00"},
        {"Symbol": "TCS", "Ex_Date": "2026-12-18", "Action_Type": "MEETING",
         "Purpose": "Board meeting", "Ratio_or_Amount": ""},
    ])
    assert len(rows) == 2
    assert rows[0]["record_key"] != rows[1]["record_key"]
    assert all(row["quality_status"] == "archive_single_source" for row in rows)


def test_archive_fii_cash_has_daily_date_key():
    rows = transform_archive_csv("fii_dii_cash", [{
        "Date": "2026-12-18", "FII_Net_Cr": "-100",
        "DII_Net_Cr": "200", "Total_Net_Cr": "100",
    }])
    assert rows[0]["dataset"] == "institutional_flows"
    assert rows[0]["symbol"] == "INDIA"
    assert rows[0]["record_key"] == "2026-12-18"
    assert rows[0]["payload"]["FII_Net_Cr"] == -100
