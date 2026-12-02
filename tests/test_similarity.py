from vrpa.similarity import context_sim, score, text_sim


def fp(**kw):
    base = {
        "tag": "button", "role": "button", "kind": "click", "id": "login-btn", "classes": ["btn", "btn-primary"],
        "testid": "", "name": "", "type": "submit", "text": "Sign in", "label": "", "acc_name": "Sign in",
        "aria_label": "", "placeholder": "", "title": "", "href": "", "context": "Sign in Forgot password?",
        "ancestry": ["div", "form", "div"], "bbox": {"x": 100, "y": 300, "w": 80, "h": 36},
    }
    base.update(kw)
    return base


def test_identical_scores_one():
    s, _ = score(fp(), fp())
    assert s == 1.0


def test_renamed_id_still_scores_high():
    s, parts = score(fp(), fp(id=":r1a2:"))
    assert parts["id"] == 0.0
    assert s > 0.85


def test_unrelated_button_scores_low():
    other = fp(id="", classes=["btn"], type="button", text="Cancel", acc_name="Cancel",
               context="Settings Cancel Save", bbox={"x": 700, "y": 40, "w": 60, "h": 30})
    s, _ = score(fp(), other)
    assert s < 0.45


def test_kind_mismatch_is_penalised():
    as_input = fp(tag="input", role="textbox", kind="text")
    s, parts = score(fp(), as_input)
    assert parts["kind_mismatch"] == 0.25
    assert s < 0.3


def test_features_missing_from_recording_are_ignored():
    # The recording had no test id, so a new one neither helps nor hurts.
    s1, _ = score(fp(), fp(testid="signin"))
    assert s1 == 1.0


def test_context_prefers_identifier_tokens():
    row = "TCK-1042 Printer on 3F jammed High Open View Archive"
    same_row_relabelled = "TCK-1042 Printer on 3F jammed High Open Open Move to archive"
    other_row = "TCK-1043 New laptop for onboarding Low Open View Archive"
    assert context_sim(row, same_row_relabelled) > context_sim(row, other_row)


def test_text_sim():
    assert text_sim("Sign in", "sign in") == 1.0
    assert text_sim("Sign in", "") == 0.0
    assert text_sim("Create ticket", "Create request") > text_sim("Create ticket", "Cancel")


def test_rare_classes_count_more():
    from vrpa.similarity import class_rarity, set_sim
    page = [{"classes": ["menu-item"]}, {"classes": ["menu-item"]}, {"classes": ["menu-item", "signout"]}]
    w = class_rarity(page)
    recorded = ["menu-item", "signout"]
    assert set_sim(recorded, ["menu-item"]) == 0.5           # plain Jaccard
    assert set_sim(recorded, ["menu-item"], w) < 0.5         # the shared class says little
    assert set_sim(recorded, ["menu-item", "signout"], w) == 1.0
