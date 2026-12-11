"""Rule-based advice about in-game settings (FPS limit, anti-aliasing, upscaler mode and more).

The advice is built from general, published guidance plus simple rules based on the GPU's performance tier and
VRAM, the screen resolution, the user's preference and their monitor. It does NOT come from per-game benchmarks, so every
setting says how confident the rule is:

    documented     backed by a published vendor or reputable source, listed in the setting's "sources"
    rule_of_thumb  a general heuristic of this project

This module has no Django imports, so it can be tested quickly and reused anywhere.
"""

VALID_REFRESH_RATES = (60, 75, 90, 100, 120, 144, 165, 180, 240, 360)
TIER_ORDER = ("entry", "mid", "high", "enthusiast")
DEFAULT_TIER = "mid"
MODES = ("Quality", "Balanced", "Performance")
RENDER_SCALE = {"Quality": "about 67%", "Balanced": "about 58%", "Performance": "50%"}

SOURCES = {
    "dlss_modes": {
        "title": "What is NVIDIA DLSS and how does it work? (Engadget)",
        "url": "https://www.engadget.com/2281734/what-is-nvidia-dlss-how-works/",
    },
    "dlss_wiki": {
        "title": "Deep learning super sampling (Wikipedia)",
        "url": "https://en.wikipedia.org/wiki/Deep_learning_super_sampling",
    },
    "amd_frame_generation": {
        "title": "AMD FSR Frame Generation (AMD GPUOpen)",
        "url": "https://gpuopen.com/amd-fsr-framegeneration/",
    },
    "gsync101": {
        "title": "G-SYNC 101: Optimal G-SYNC Settings (Blur Busters)",
        "url": "https://www.blurbusters.com/gsync/gsync101-input-lag-tests-and-settings/14",
    },
}

# (minimum VRAM in GB, texture quality), checked from the top. Rule of thumb, not a guarantee.
TEXTURE_RULES = {
    "1080p": ((12, "Ultra"), (8, "High"), (6, "Medium"), (0, "Low")),
    "1440p": ((16, "Ultra"), (12, "High"), (8, "Medium"), (0, "Low")),
    "2160p": ((20, "Ultra"), (16, "High"), (12, "Medium"), (0, "Low")),
}

METHOD = ("General guidance built from published vendor and community recommendations plus simple rules on GPU tier, "
          "VRAM, resolution, preference and monitor. It is not based on per-game benchmarks.")
DISCLAIMER = "Results vary by game, driver and the rest of your PC. Treat these as a starting point and adjust to taste."


def _setting(key, name, value, reason, confidence, sources=(), tip=""):
    return {
        "key": key,
        "name": name,
        "value": value,
        "reason": reason,
        "confidence": confidence,
        "tip": tip,
        "sources": [dict(SOURCES[source]) for source in sources],
    }


def choose_upscaler_mode(preference, resolution, tier):
    """Pick Quality, Balanced or Performance from the preference, adjusted for resolution and GPU tier."""
    index = {"image_quality": 0, "balanced": 1, "performance": 2}[preference]
    if tier == "entry" and resolution != "1080p":
        index += 1          # a weaker GPU needs more help at higher resolutions
    if tier == "enthusiast":
        index -= 1          # a very strong GPU can afford more image quality
    if resolution == "1080p":
        index = min(index, 1)  # at 1080p the internal image is already small, so avoid Performance
    return MODES[max(0, min(len(MODES) - 1, index))]


def choose_texture_quality(vram_gb, resolution):
    for minimum, quality in TEXTURE_RULES[resolution]:
        if vram_gb >= minimum:
            return quality
    return "Low"


def choose_ray_tracing(tier, preference):
    if preference == "performance" or tier == "entry":
        return "Off"
    if tier == "mid":
        return "Low, with upscaling on" if preference == "image_quality" else "Off"
    if tier == "high":
        return "Medium, with upscaling on"
    return "High, with upscaling on"


def build_settings_advice(*, gpu, resolution, preference, refresh_rate, adaptive_sync, recommendation):
    """Return {"settings": [...], "limitations": [...], "method": ..., "disclaimer": ...}.

    gpu            any object with .performance_tier and .vram_gb
    recommendation the dict returned by recommendations.recommend() (its "recommendation" key may be None)
    """
    limitations = []
    tier = getattr(gpu, "performance_tier", "") or ""
    if tier not in TIER_ORDER:
        limitations.append("This GPU has no performance tier set, so a mid-range GPU was assumed.")
        tier = DEFAULT_TIER
    vram_gb = getattr(gpu, "vram_gb", None)
    if not vram_gb:
        limitations.append("This GPU has no VRAM size set, so the texture advice is a general default.")

    tech_key = recommendation.get("recommendation")
    tech_name = recommendation.get("recommendation_name")
    settings = []

    # 1. Upscaler mode (only when the server can recommend an upscaler)
    if tech_key:
        mode = choose_upscaler_mode(preference, resolution, tier)
        tip = "At 1080p start with Quality: lower modes give the upscaler little detail to work with." if resolution == "1080p" else ""
        settings.append(_setting(
            "upscaler_mode", "Upscaler mode", f"{tech_name} {mode}",
            f"{mode} renders the game at {RENDER_SCALE[mode]} of your screen resolution on each axis and upscales it. "
            f"Chosen for your {preference.replace('_', ' ')} preference, {resolution} and a {tier} GPU tier. "
            "The percentages are DLSS figures; FSR and XeSS use similar ratios.",
            "rule_of_thumb", ("dlss_modes",), tip))
    else:
        limitations.append("No upscaler could be recommended for this setup, so no upscaler mode is suggested.")

    # 2. Anti-aliasing
    if tech_key:
        tip = ""
        if tech_key == "dlss" and preference == "image_quality" and tier in ("high", "enthusiast"):
            tip = "If the game offers DLAA, it gives the sharpest image at native resolution, at a higher performance cost."
        settings.append(_setting(
            "anti_aliasing", "Anti-aliasing", "Use the upscaler's built-in anti-aliasing",
            "DLSS, FSR and XeSS apply their own anti-aliasing, so extra TAA or FXAA on top is unnecessary and can blur the image.",
            "documented", ("dlss_wiki",), tip))
    else:
        value = {"entry": "FXAA (cheapest)", "mid": "TAA"}.get(tier, "TAA (or MSAA if the game offers it)")
        settings.append(_setting(
            "anti_aliasing", "Anti-aliasing", value,
            "Without an upscaler, pick the anti-aliasing method that fits your GPU: cheaper for weaker cards, smoother for stronger ones.",
            "rule_of_thumb"))

    # 3. Frame generation
    if tier == "entry":
        settings.append(_setting(
            "frame_generation", "Frame generation", "Off",
            "Frame generation works best when the game already runs at about 60 FPS without it. Below that it adds noticeable "
            "latency and visual artefacts.",
            "documented", ("amd_frame_generation",)))
    else:
        settings.append(_setting(
            "frame_generation", "Frame generation", "Optional: only if you already reach about 60 FPS without it",
            "AMD recommends a base of at least 60 FPS before frame generation, and frame generation makes motion look smoother "
            "but does not make the game more responsive.",
            "documented", ("amd_frame_generation",),
            "Leave it off for competitive games, where responsiveness matters most."))

    # 4. FPS limit
    if adaptive_sync:
        cap = refresh_rate - 3
        settings.append(_setting(
            "fps_limit", "FPS limit", f"{cap} FPS",
            f"With G-SYNC or FreeSync, limiting the frame rate a few FPS below your {refresh_rate} Hz refresh rate keeps the game "
            "inside the variable refresh range, so it stays tear-free without extra input lag.",
            "documented", ("gsync101",)))
    else:
        settings.append(_setting(
            "fps_limit", "FPS limit", f"{refresh_rate} FPS",
            f"Without adaptive sync, matching your {refresh_rate} Hz refresh rate avoids wasting power and heat on frames the "
            "monitor cannot show.",
            "rule_of_thumb"))

    # 5. V-Sync
    if adaptive_sync:
        settings.append(_setting(
            "vsync", "V-Sync", "On in the graphics driver, together with the FPS limit",
            "With G-SYNC or FreeSync, V-Sync on plus an FPS limit just below the refresh rate gives a tear-free image with "
            "very little added latency.",
            "documented", ("gsync101",)))
    elif preference == "performance":
        settings.append(_setting(
            "vsync", "V-Sync", "Off",
            "Off gives the lowest input lag, at the cost of possible screen tearing.", "rule_of_thumb"))
    else:
        settings.append(_setting(
            "vsync", "V-Sync", "On",
            "On prevents screen tearing, at the cost of a little extra input lag.", "rule_of_thumb"))

    # 6. Texture quality
    if vram_gb:
        quality = choose_texture_quality(vram_gb, resolution)
        settings.append(_setting(
            "texture_quality", "Texture quality", quality,
            f"Textures are limited by video memory. With {vram_gb} GB of VRAM at {resolution}, {quality} is a safe level.",
            "rule_of_thumb", (), "If you see stutter or textures loading late, lower it one step."))
    else:
        settings.append(_setting(
            "texture_quality", "Texture quality", "High",
            "The GPU's VRAM size is not recorded, so High is used as a safe default.", "rule_of_thumb",
            (), "If you see stutter or textures loading late, lower it one step."))

    # 7. Ray tracing
    settings.append(_setting(
        "ray_tracing", "Ray tracing", choose_ray_tracing(tier, preference),
        "Ray tracing is very demanding, so it is only suggested for stronger GPUs and when you are not prioritising frame rate.",
        "rule_of_thumb", (), "Only applies if the game supports ray tracing."))

    return {"settings": settings, "limitations": limitations, "method": METHOD, "disclaimer": DISCLAIMER}
