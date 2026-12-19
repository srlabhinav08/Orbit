from orbit_data.features import calculate_price_features

def test_price_features_are_daily_and_deterministic():
    rows=[{"session_date":f"2026-01-{i:02d}","close":float(100+i),"volume":1000+i,"delivery_pct":40.0} for i in range(1,25)]
    result=calculate_price_features(rows)
    assert "return_1m_pct" in result
    assert result["latest_delivery_pct"]==40.0
    assert "volatility_annualised_pct" in result
