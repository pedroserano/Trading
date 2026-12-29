import pytest

from app import allocator as A


def s(margin="pm", **over):
    return {**A.merged(None, margin), **over}


def test_the_plans_illustration_sleeves_and_targets():
    # NLV 200,000; reserve 5%; options room 15% = 30,000; a measured box needing nothing; 1.4x.
    st = s(
        "pm",
        min_options_reserve_pct=0.15,
        box_enabled=True,
        box_requirement=0.0,
        leverage_target=1.4,
        pm_floor=100000.0,
    )
    out = A.allocate(200000, 0.0, None, st, "pm")
    assert out["sleeves"]["reserve"] == 10000 and out["sleeves"]["options"] == 30000
    assert out["sleeves"]["core_equity"] == 160000
    assert out["gross_target"] == pytest.approx(224000)
    assert out["financing"] == pytest.approx(64000) and out["financing_by"] == "box"
    assert out["per_name"]["low"] == pytest.approx(224000 / 20)
    assert out["per_name"]["high"] == pytest.approx(224000 / 15)
    assert out["name_limits"] == {"no_buy": 20000, "trim": 30000}


def test_options_headroom_is_the_larger_of_the_minimum_and_the_room_under_the_vix_ceiling():
    st = s("reg_t", min_options_reserve_pct=0.10)
    calm = A.allocate(100000, 5000.0, 12.0, st, "reg_t")  # ceiling 25%: room 20,000
    assert calm["sleeves"]["options_headroom"] == pytest.approx(20000)
    full = A.allocate(100000, 24000.0, 12.0, st, "reg_t")  # room 1,000: the 10% minimum wins
    assert full["sleeves"]["options_headroom"] == pytest.approx(10000)
    assert full["sleeves"]["options"] == pytest.approx(34000)


def test_more_options_buying_power_means_a_smaller_core_target_and_never_a_sale():
    st = s("reg_t")
    small = A.allocate(100000, 5000.0, 12.0, st, "reg_t", core_value=50000)
    big = A.allocate(100000, 25000.0, 12.0, st, "reg_t", core_value=50000)
    assert big["gross_target"] < small["gross_target"]
    if big["core_value"] > big["gross_target"]:
        assert any("never causes a sale" in w for w in big["warnings"])
    assert big["buy_room"] >= 0


def test_reg_t_cannot_use_boxes_and_caps_leverage_with_a_reason():
    out = A.allocate(100000, 0.0, None, s("reg_t", leverage_target=1.5), "reg_t")
    assert out["leverage"] == 1.25 and out["financing_by"] == "LEAPS"
    assert any("deep in-the-money LEAPS" in w for w in out["warnings"])
    with pytest.raises(ValueError, match="portfolio margin"):
        A.validate({"box_enabled": True}, "reg_t")


def test_a_box_without_a_measured_requirement_is_not_used():
    st = s("pm", box_enabled=True, box_requirement=None, leverage_target=1.4)
    out = A.allocate(300000, 0.0, None, st, "pm")
    assert out["sleeves"]["box"] == 0 and out["leverage"] == 1.25
    assert any("not been measured" in w for w in out["warnings"])


def test_the_pm_floor_cuts_the_target_and_warns_near_it():
    st = s(
        "pm",
        box_enabled=True,
        box_requirement=0.0,
        leverage_target=1.5,
        min_options_reserve_pct=0.0,
    )
    out = A.allocate(200000, 0.0, None, st, "pm")
    assert out["stress"]["cut_to_floor"] is True
    assert out["stress"]["equity"] >= 150000 - 1
    near = A.allocate(160000, 0.0, None, s("pm"), "pm")
    assert any("within 10%" in w for w in near["warnings"])


def test_nothing_left_for_core_says_so():
    out = A.allocate(100000, 95000.0, 12.0, s("reg_t"), "reg_t")
    assert out["sleeves"]["core_equity"] == 0 and out["gross_target"] == 0
    assert any("nothing for Core" in w for w in out["warnings"])
    assert A.allocate(None, 0.0, None, s(), "pm")["ok"] is False


def test_settings_validate_merge_and_name_the_bad_field():
    assert A.merged({"reserve_pct": 0.2}, "pm")["reserve_pct"] == 0.2
    assert (
        A.merged(None, "pm")["reserve_pct"] == 0.05
        and A.merged(None, "reg_t")["reserve_pct"] == 0.15
    )
    assert A.validate({"leverage_target": "1.2", "enabled": True}, "pm") == {
        "leverage_target": 1.2,
        "enabled": True,
    }
    with pytest.raises(ValueError, match="Leverage target"):
        A.validate({"leverage_target": 3}, "pm")
    with pytest.raises(ValueError, match="least cannot be over"):
        A.validate({"names_min": 30, "names_max": 10}, "pm")
    with pytest.raises(ValueError, match="no-buying"):
        A.validate({"name_no_buy_pct": 0.3, "name_hard_pct": 0.2}, "pm")


def test_options_bp_counts_trades_with_options_only():
    snap = {
        "underlyings": [
            {
                "price": 100.0,
                "strategies": [
                    {
                        "legs": [{"kind": "OPTION"}],
                        "numbers": {"max_loss": 500.0},
                        "defined_risk": True,
                    },
                    {"legs": [{"kind": "EQUITY"}], "numbers": {}, "defined_risk": False},
                ],
            }
        ]
    }
    assert A.options_bp(snap) == 500.0


def test_leaps_held_are_repriced_in_the_stress_not_charged_at_linear_delta():
    st = A.merged(None, "reg_t")
    lpd = st["stress_drop"] * st["stress_beta"]
    plain = A.allocate(100_000, 10_000, 15, st, "reg_t", 20_000)
    gross = plain["gross_target"]
    leaps = A.allocate(100_000, 10_000, 15, st, "reg_t", 20_000, 0, None, 0, 8_500.0, 3_300.0)
    expect = 100_000 - lpd * max(gross - 8_500.0, 20_000) - 3_300.0
    assert leaps["stress"]["equity"] == pytest.approx(expect, abs=1.0)
    assert leaps["stress"]["equity"] != plain["stress"]["equity"]
