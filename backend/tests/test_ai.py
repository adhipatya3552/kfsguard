"""AI assist tests: unavailable, invalid JSON, evidence validation, review flags."""
import json
import backend.extraction as ex


def test_ai_unavailable(monkeypatch):
    monkeypatch.setattr(ex, "ollama_status", lambda: {"available": False, "models": [], "hint": "nope"})
    fields = {"emi_amount": {"value": None, "status": "missing"}}
    out, st = ex.ai_assist(fields, "some text")
    assert st["available"] is False
    assert out["emi_amount"]["value"] is None


def test_ai_no_targets_needed(monkeypatch):
    monkeypatch.setattr(ex, "ollama_status", lambda: {"available": True, "models": ["qwen2.5:7b"]})
    fields = {"emi_amount": {"value": 100.0, "status": "found", "needs_review": False,
                             "evidence": "emi 100", "page": 1, "confidence": "high"}}
    out, st = ex.ai_assist(fields, "emi 100")
    assert st["attempted"] is False or st.get("filled", []) == []


def test_validate_rejects_unsupported_value():
    ok, _ = ex.validate_ai_value("emi_amount", 99999.0, "emi 100", "loan emi 100 per month")
    assert ok is False


def test_validate_rejects_missing_evidence():
    ok, reason = ex.validate_ai_value("emi_amount", 100.0, "", "loan emi 100 per month")
    assert ok is False and "evidence" in reason.lower()


def test_validate_accepts_supported_value():
    ok, _ = ex.validate_ai_value("emi_amount", 2496.21, "EMI amount: Rs 2496.21", "EMI amount: Rs 2496.21 for 24 months")
    assert ok is True


def test_ai_invalid_json(monkeypatch):
    monkeypatch.setattr(ex, "ollama_status", lambda: {"available": True, "models": ["qwen2.5:7b"]})

    class R:
        def read(self):
            return b'{"response": "not json{{{"}'
        def __enter__(self): return self
        def __exit__(self, *a): return False

    import urllib.request
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: R())
    fields = {"emi_amount": {"value": None, "status": "missing"}}
    out, st = ex.ai_assist(fields, "emi text")
    assert out["emi_amount"]["value"] is None  # unchanged
    assert st["attempted"] is True


def test_ai_filled_needs_review(monkeypatch):
    monkeypatch.setattr(ex, "ollama_status", lambda: {"available": True, "models": ["qwen2.5:7b"]})
    payload = {"response": json.dumps({"emi_amount": {"value": 2496.21, "evidence": "EMI amount: Rs 2496.21"}})}

    class R:
        def read(self):
            return json.dumps(payload).encode()
        def __enter__(self): return self
        def __exit__(self, *a): return False

    import urllib.request
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: R())
    fields = {"emi_amount": {"value": None, "status": "missing"}}
    out, st = ex.ai_assist(fields, "Key Facts: EMI amount: Rs 2496.21 for 24 months")
    assert out["emi_amount"]["value"] == 2496.21
    assert out["emi_amount"]["needs_review"] is True
    assert out["emi_amount"]["confidence"] == "ai-low"
    assert "emi_amount" in st["filled"]
