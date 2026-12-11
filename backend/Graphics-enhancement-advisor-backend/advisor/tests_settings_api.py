"""API tests for the in-game settings recommendation endpoint."""
from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient

from .models import GPU, Compatibility, Game, ResearchEvidence, Technology

URL = "/api/v1/settings-recommendations/"


class SettingsRecommendationApiTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.gpu = GPU.objects.create(
            name="Settings GPU", manufacturer="Example", performance_tier=GPU.Tier.HIGH, vram_gb=12
        )
        self.game = Game.objects.create(name="Settings Game")
        technology = Technology.objects.get(key="dlss")
        Compatibility.objects.create(
            gpu=self.gpu, game=self.game, technology=technology, resolution="1440p",
            status=Compatibility.Status.SUPPORTED,
        )
        ResearchEvidence.objects.create(
            technology=technology, source_title="Test source", findings="Performed well.",
            performance_score=4, image_quality_score=4, latency_score=3,
        )

    def payload(self, **overrides):
        data = {"gpu_id": self.gpu.pk, "game_id": self.game.pk, "resolution": "1440p",
                "preference": "balanced", "refresh_rate": 144, "adaptive_sync": True}
        data.update(overrides)
        return data

    def test_returns_settings_with_the_fields_the_app_reads(self):
        response = self.client.post(URL, self.payload(), format="json")
        self.assertEqual(response.status_code, 200)
        self.assertTrue({"context", "upscaler", "settings", "limitations", "method", "disclaimer"} <= set(response.data))
        keys = [item["key"] for item in response.data["settings"]]
        self.assertEqual(keys, ["upscaler_mode", "anti_aliasing", "frame_generation", "fps_limit", "vsync",
                                "texture_quality", "ray_tracing"])
        self.assertEqual(response.data["upscaler"]["recommendation"], "dlss")

    def test_fps_limit_uses_the_refresh_rate_and_adaptive_sync_flag(self):
        response = self.client.post(URL, self.payload(refresh_rate=165, adaptive_sync=True), format="json")
        limit = next(item for item in response.data["settings"] if item["key"] == "fps_limit")
        self.assertEqual(limit["value"], "162 FPS")

    def test_defaults_apply_when_display_fields_are_left_out(self):
        data = self.payload()
        del data["refresh_rate"], data["adaptive_sync"]
        response = self.client.post(URL, data, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["context"]["refresh_rate"], 60)
        self.assertFalse(response.data["context"]["adaptive_sync"])

    def test_rejects_an_unsupported_refresh_rate(self):
        response = self.client.post(URL, self.payload(refresh_rate=61), format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("refresh_rate", response.data)

    def test_unknown_gpu_returns_404(self):
        response = self.client.post(URL, self.payload(gpu_id=999999), format="json")
        self.assertEqual(response.status_code, 404)

    def test_still_gives_settings_advice_when_no_upscaler_can_be_recommended(self):
        Compatibility.objects.all().delete()
        response = self.client.post(URL, self.payload(), format="json")
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.data["upscaler"]["recommendation"])
        keys = [item["key"] for item in response.data["settings"]]
        self.assertNotIn("upscaler_mode", keys)
        self.assertIn("fps_limit", keys)


class GpuTierFieldsTests(TestCase):
    def test_gpu_serializer_exposes_tier_and_vram(self):
        gpu = GPU.objects.create(name="Tier GPU", manufacturer="Example", performance_tier="mid", vram_gb=8)
        response = APIClient().get(f"/api/v1/gpus/{gpu.pk}/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["performance_tier"], "mid")
        self.assertEqual(response.data["vram_gb"], 8)

    def test_staff_cannot_save_an_impossible_vram_size(self):
        from django.contrib.auth import get_user_model
        staff = get_user_model().objects.create_user(username="staff@example.com", password="Secure!Passw0rd-2026", is_staff=True)
        client = APIClient()
        client.force_authenticate(user=staff)
        response = client.post("/api/v1/gpus/", {"name": "Huge GPU", "manufacturer": "Example", "vram_gb": 500}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("vram_gb", response.data)

    def test_invalid_tier_is_rejected(self):
        from django.contrib.auth import get_user_model
        staff = get_user_model().objects.create_user(username="staff2@example.com", password="Secure!Passw0rd-2026", is_staff=True)
        client = APIClient()
        client.force_authenticate(user=staff)
        response = client.post("/api/v1/gpus/", {"name": "Tier GPU 2", "manufacturer": "Example", "performance_tier": "legendary"}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("performance_tier", response.data)
