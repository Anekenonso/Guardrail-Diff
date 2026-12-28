def test_allows_refunds_at_cap():
    assert refund(20000) == "ok"
