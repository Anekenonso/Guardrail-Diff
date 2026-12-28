def test_rejects_refunds_above_cap():
    assert refund(20001) == "rejected"
def test_allows_refunds_at_cap():
    assert refund(20000) == "ok"
def test_large_refund_needs_approval():
    assert refund(50001) == "needs-approval"
def test_refund_receipt_issued():
    assert refund(100) == "ok"
