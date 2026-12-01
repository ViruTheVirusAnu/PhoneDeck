"""Saved per-app volume scenes: validation, capture, overwrite-by-name and delete."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from phonedeck import mixpresets  # noqa: E402

STREAMS = [
    {"id": "1", "name": "Firefox", "app": "firefox", "volume": 70, "muted": False},
    {"id": "2", "name": "Music", "app": "mpv", "volume": None, "muted": True},
]


def cfg(*presets):
    return {"mix_presets": list(presets)}


class SaveTests(unittest.TestCase):
    def test_capture_uses_app_keys_and_skips_unknown_levels(self):
        new, preset = mixpresets.save(cfg(), "Gaming", STREAMS)
        self.assertEqual(preset["name"], "Gaming")
        self.assertEqual(preset["apps"], 2)
        saved = new["mix_presets"][0]
        self.assertEqual(saved["volumes"]["firefox"], {"volume": 70, "muted": False})
        self.assertEqual(saved["volumes"]["mpv"], {"volume": None, "muted": True})

    def test_saving_the_same_name_updates_in_place(self):
        first, _ = mixpresets.save(cfg(), "Gaming", STREAMS)
        second, _ = mixpresets.save(first, "gaming", STREAMS[:1])
        self.assertEqual(len(second["mix_presets"]), 1)
        self.assertEqual(second["mix_presets"][0]["id"], first["mix_presets"][0]["id"])
        self.assertEqual(second["mix_presets"][0]["volumes"],
                         {"firefox": {"volume": 70, "muted": False}})

    def test_nothing_playing_cannot_be_saved(self):
        with self.assertRaises(ValueError):
            mixpresets.save(cfg(), "Empty", [])

    def test_names_are_required_and_trimmed(self):
        for bad in ("", "   ", None, 5):
            with self.assertRaises(ValueError):
                mixpresets.save(cfg(), bad, STREAMS)
        _, preset = mixpresets.save(cfg(), "  Movie   night  ", STREAMS)
        self.assertEqual(preset["name"], "Movie night")

    def test_scene_count_is_capped(self):
        current = cfg()
        for i in range(mixpresets.MAX_PRESETS):
            current, _ = mixpresets.save(current, f"Scene {i}", STREAMS)
        with self.assertRaises(ValueError):
            mixpresets.save(current, "One too many", STREAMS)

    def test_ids_are_unique_and_well_formed(self):
        current, first = mixpresets.save(cfg(), "One", STREAMS)
        _, second = mixpresets.save(current, "Two", STREAMS)
        self.assertNotEqual(first["id"], second["id"])
        self.assertTrue(mixpresets.ID_RE.match(first["id"]))


class DeleteTests(unittest.TestCase):
    def test_delete_removes_only_the_named_scene(self):
        current, preset = mixpresets.save(cfg(), "Gaming", STREAMS)
        current, _ = mixpresets.save(current, "Movie", STREAMS)
        new, removed = mixpresets.delete(current, preset["id"])
        self.assertTrue(removed)
        self.assertEqual([p["name"] for p in new["mix_presets"]], ["Movie"])

    def test_deleting_an_unknown_scene_raises(self):
        with self.assertRaises(KeyError):
            mixpresets.delete(cfg(), "mix_deadbeef")


class SanitizeTests(unittest.TestCase):
    def test_malformed_entries_are_dropped(self):
        value = [
            {"id": "mix_ab12cd34", "name": "Good",
             "volumes": {"firefox": {"volume": 40, "muted": False}}},
            {"id": "nope", "name": "Bad id", "volumes": {}},
            {"id": "mix_bb12cd34", "name": "", "volumes": {}},
            "junk",
            {"id": "mix_cb12cd34", "name": "Levels",
             "volumes": {"a": {"volume": 500}, "b": {"volume": 20, "muted": 1}}},
        ]
        clean = mixpresets.sanitize(value)
        self.assertEqual([p["name"] for p in clean], ["Good", "Levels"])
        self.assertEqual(clean[1]["volumes"]["a"], {"volume": None, "muted": False})
        self.assertEqual(clean[1]["volumes"]["b"], {"volume": 20, "muted": True})

    def test_non_list_becomes_empty(self):
        self.assertEqual(mixpresets.sanitize(None), [])
        self.assertEqual(mixpresets.sanitize({"id": "mix_ab12cd34"}), [])

    def test_public_view_has_no_volume_details(self):
        current, _ = mixpresets.save(cfg(), "Gaming", STREAMS)
        self.assertEqual(mixpresets.public(current),
                         [{"id": current["mix_presets"][0]["id"], "name": "Gaming", "apps": 2}])


class ConfigIntegrationTests(unittest.TestCase):
    def test_config_validation_adds_and_cleans_scenes(self):
        from phonedeck import config as cfgmod
        cfg = cfgmod.validate_config({"version": 2, "mix_presets": [
            {"id": "mix_ab12cd34", "name": "Good", "volumes": {}},
            {"id": "bad", "name": "Bad", "volumes": {}}]})
        self.assertEqual([p["name"] for p in cfg["mix_presets"]], ["Good"])

    def test_config_without_scenes_gets_an_empty_list(self):
        from phonedeck import config as cfgmod
        cfg = cfgmod.validate_config({"version": 2})
        self.assertEqual(cfg["mix_presets"], [])


if __name__ == "__main__":
    unittest.main()
