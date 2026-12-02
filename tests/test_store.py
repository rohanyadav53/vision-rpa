from vrpa import LocatorStore


def heal(store, status, new="role=button[name=\"Log in\"]"):
    return store.record_heal(
        key="login.submit", old_selector="#login-btn", new_selector=new, tier="dom", score=0.91, margin=0.3,
        verified=True, status=status, evidence={"broken_reason": "no element matches"},
        new_fingerprint={"tag": "button", "text": "Log in"}, new_crop=b"png",
    )


def test_baseline_roundtrip(store):
    store.put_baseline("login.submit", "#login-btn", {"tag": "button"}, b"crop")
    rec = store.get("login.submit")
    assert rec.active_selector == rec.original_selector == "#login-btn"
    assert rec.fingerprint == {"tag": "button"} and rec.crop == b"crop"
    assert store.get("nope") is None


def test_pending_heal_leaves_active_selector(store):
    store.put_baseline("login.submit", "#login-btn", {"tag": "button"}, b"crop")
    heal_id = heal(store, "pending")
    assert store.get("login.submit").active_selector == "#login-btn"
    assert [h.id for h in store.heals(status="pending")] == [heal_id]


def test_approve_updates_selector_and_fingerprint(store):
    store.put_baseline("login.submit", "#login-btn", {"tag": "button"}, b"crop")
    heal_id = heal(store, "pending")
    store.approve(heal_id)
    rec = store.get("login.submit")
    assert rec.active_selector == 'role=button[name="Log in"]'
    assert rec.original_selector == "#login-btn"
    assert rec.fingerprint["text"] == "Log in"
    assert store.get_heal(heal_id).status == "approved"


def test_auto_approved_heal_applies_immediately(store):
    store.put_baseline("login.submit", "#login-btn", {"tag": "button"}, b"crop")
    heal(store, "approved")
    assert store.get("login.submit").active_selector == 'role=button[name="Log in"]'


def test_reject(store):
    store.put_baseline("login.submit", "#login-btn", {"tag": "button"}, b"crop")
    heal_id = heal(store, "pending")
    store.reject(heal_id)
    assert store.heals(status="pending") == []
    assert store.get("login.submit").active_selector == "#login-btn"


def test_copy_is_independent(store, tmp_path):
    store.put_baseline("k", "#a", {"tag": "a"}, None)
    copy = store.copy_to(tmp_path / "copy.db")
    copy.delete("k")
    assert store.get("k") is not None and copy.get("k") is None
    copy.close()
