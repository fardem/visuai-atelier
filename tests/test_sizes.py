from visuai_atelier.models.sizes import closest_ratio, find_size, fit_edges, smallest_tier

QWEN_21_TIERS = {"1K": 1376 * 768, "2K": 2752 * 1536}


def test_fit_edges_keeps_sizes_inside():
    assert fit_edges(2560, 1080, 2560) == (2560, 1080)
    assert fit_edges(1920, 1080, 2560) == (1920, 1080)


def test_fit_edges_shrinks_the_longer_edge_to_the_limit():
    assert fit_edges(3840, 2160, 2560) == (2560, 1440)
    assert fit_edges(1440, 2560, 2048) == (1152, 2048)


def test_closest_ratio_keeps_an_accepted_ratio():
    assert closest_ratio("16:9", ("1:1", "16:9")) == "16:9"


def test_closest_ratio_picks_the_nearest_accepted_ratio():
    accepted = ("1:1", "4:3", "3:4", "16:9", "9:16")
    assert closest_ratio("21:9", accepted) == "16:9"
    assert closest_ratio("9:16", ("1:1", "16:9")) == "1:1"


def test_smallest_tier_covers_the_target():
    assert smallest_tier(find_size("16:9", "HD"), QWEN_21_TIERS) == "1K"
    assert smallest_tier(find_size("16:9", "Full HD"), QWEN_21_TIERS) == "2K"


def test_smallest_tier_falls_back_to_the_last_tier():
    assert smallest_tier(find_size("16:9", "4K UHD"), QWEN_21_TIERS) == "2K"
