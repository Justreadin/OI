from app.compensation import extract_advertised_compensation, assess_compensation


def test_extracts_euro_range_with_k_suffix():
    result = extract_advertised_compensation("Compensation €105K – €132K • Offers Equity")
    assert result["status"] == "advertised"
    assert result["currency"] == "EUR"
    assert result["minimum"] == 105000
    assert result["maximum"] == 132000


def test_undisclosed_salary_does_not_receive_score():
    result = assess_compensation("Competitive salary and benefits", {"compensation_currency": "EUR", "compensation_minimum": 50000})
    assert result["score"] is None
    assert result["classification"] == "Insufficient Data"


def test_currency_mismatch_does_not_silently_convert():
    result = assess_compensation("Salary $90,000 - $120,000 annually", {"compensation_currency": "EUR", "compensation_minimum": 50000})
    assert result["score"] is None
    assert any("No exchange rate" in x for x in result["explanation"])


def test_assessment_uses_candidate_minimum_and_target():
    result = assess_compensation("Salary $90,000 - $120,000 annually", {"compensation_currency": "USD", "compensation_minimum": 85000, "compensation_target": 110000})
    assert result["score"] == 80
    assert result["classification"] == "Good Fit"
