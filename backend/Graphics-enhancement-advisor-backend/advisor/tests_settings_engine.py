"""Fast tests for the settings advice rules. They need no database."""
import unittest
from types import SimpleNamespace

from .settings_advice import (
    build_settings_advice,
    choose_ray_tracing,
    choose_texture_quality,
    choose_upscaler_mode,
)


def gpu(tier="high", vram=12):
    return SimpleNamespace(performance_tier=tier, vram_gb=vram)


def recommendation(key="dlss", name="NVIDIA DLSS"):
    return {"recommendation": key, "recommendation_name": name if key else None}


def advice(**overrides):
    values = dict(gpu=gpu(), resolution="1440p", preference="balanced", refresh_rate=144,
                  adaptive_sync=True, recommendation=recommendation())
    values.update(overrides)
    result = build_settings_advice(**values)
    return {item["key"]: item for item in result["settings"]}, result


class UpscalerModeTests(unittest.TestCase):
    def test_preference_sets_the_starting_mode(self):
        self.assertEqual(choose_upscaler_mode("image_quality", "1440p", "mid"), "Quality")
        self.assertEqual(choose_upscaler_mode("balanced", "1440p", "mid"), "Balanced")
        self.assertEqual(choose_upscaler_mode("performance", "2160p", "high"), "Performance")

    def test_performance_is_avoided_at_1080p(self):
        self.assertEqual(choose_upscaler_mode("performance", "1080p", "mid"), "Balanced")

    def test_weak_gpu_moves_towards_performance_above_1080p(self):
        self.assertEqual(choose_upscaler_mode("balanced", "1440p", "entry"), "Performance")
        self.assertEqual(choose_upscaler_mode("balanced", "1080p", "entry"), "Balanced")

    def test_enthusiast_gpu_moves_towards_quality(self):
        self.assertEqual(choose_upscaler_mode("image_quality", "1440p", "enthusiast"), "Quality")
        self.assertEqual(choose_upscaler_mode("balanced", "2160p", "enthusiast"), "Quality")


class TextureAndRayTracingTests(unittest.TestCase):
    def test_texture_quality_follows_vram_and_resolution(self):
        self.assertEqual(choose_texture_quality(12, "1080p"), "Ultra")
        self.assertEqual(choose_texture_quality(12, "1440p"), "High")
        self.assertEqual(choose_texture_quality(8, "2160p"), "Low")
        self.assertEqual(choose_texture_quality(16, "2160p"), "High")

    def test_ray_tracing_is_off_when_chasing_frame_rate_or_on_weak_gpus(self):
        self.assertEqual(choose_ray_tracing("high", "performance"), "Off")
        self.assertEqual(choose_ray_tracing("entry", "image_quality"), "Off")

    def test_ray_tracing_scales_with_tier(self):
        self.assertEqual(choose_ray_tracing("mid", "balanced"), "Off")
        self.assertTrue(choose_ray_tracing("high", "balanced").startswith("Medium"))
        self.assertTrue(choose_ray_tracing("enthusiast", "balanced").startswith("High"))


class BuildAdviceTests(unittest.TestCase):
    def test_fps_limit_sits_three_below_refresh_rate_with_adaptive_sync(self):
        settings, _ = advice(refresh_rate=144, adaptive_sync=True)
        self.assertEqual(settings["fps_limit"]["value"], "141 FPS")
        self.assertEqual(settings["fps_limit"]["confidence"], "documented")
        self.assertTrue(settings["fps_limit"]["sources"])

    def test_fps_limit_matches_refresh_rate_without_adaptive_sync(self):
        settings, _ = advice(refresh_rate=60, adaptive_sync=False)
        self.assertEqual(settings["fps_limit"]["value"], "60 FPS")
        self.assertEqual(settings["fps_limit"]["confidence"], "rule_of_thumb")

    def test_vsync_follows_adaptive_sync_and_preference(self):
        self.assertIn("driver", advice(adaptive_sync=True)[0]["vsync"]["value"])
        self.assertEqual(advice(adaptive_sync=False, preference="performance")[0]["vsync"]["value"], "Off")
        self.assertEqual(advice(adaptive_sync=False, preference="balanced")[0]["vsync"]["value"], "On")

    def test_upscaler_mode_names_the_recommended_technology(self):
        settings, _ = advice(preference="image_quality", recommendation=recommendation("fsr", "AMD FSR"))
        self.assertEqual(settings["upscaler_mode"]["value"], "AMD FSR Quality")

    def test_no_upscaler_means_no_upscaler_mode_and_a_limitation(self):
        settings, result = advice(recommendation=recommendation(None))
        self.assertNotIn("upscaler_mode", settings)
        self.assertTrue(any("No upscaler" in text for text in result["limitations"]))
        self.assertIn(settings["anti_aliasing"]["value"], {"TAA", "TAA (or MSAA if the game offers it)", "FXAA (cheapest)"})

    def test_upscaler_replaces_separate_anti_aliasing(self):
        settings, _ = advice()
        self.assertIn("built-in", settings["anti_aliasing"]["value"])

    def test_dlaa_tip_only_for_dlss_with_image_quality_on_strong_gpus(self):
        self.assertIn("DLAA", advice(preference="image_quality")[0]["anti_aliasing"]["tip"])
        self.assertEqual(advice(preference="balanced")[0]["anti_aliasing"]["tip"], "")

    def test_frame_generation_is_off_on_entry_gpus(self):
        self.assertEqual(advice(gpu=gpu("entry", 8))[0]["frame_generation"]["value"], "Off")
        self.assertTrue(advice()[0]["frame_generation"]["value"].startswith("Optional"))

    def test_missing_tier_and_vram_are_reported_and_defaults_used(self):
        settings, result = advice(gpu=gpu("", None))
        self.assertEqual(len(result["limitations"]), 2)
        self.assertEqual(settings["texture_quality"]["value"], "High")

    def test_every_setting_has_the_fields_the_app_reads(self):
        settings, result = advice()
        self.assertEqual(
            set(settings),
            {"upscaler_mode", "anti_aliasing", "frame_generation", "fps_limit", "vsync", "texture_quality", "ray_tracing"},
        )
        for item in settings.values():
            self.assertTrue({"key", "name", "value", "reason", "confidence", "tip", "sources"} <= set(item))
            self.assertIn(item["confidence"], {"documented", "rule_of_thumb"})
        self.assertTrue(result["disclaimer"])


if __name__ == "__main__":
    unittest.main()
