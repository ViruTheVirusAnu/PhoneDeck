"""Per-app volume mixer: pw-dump parsing, id/level validation and the narrow wpctl surface."""
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from phonedeck import mixer  # noqa: E402
from phonedeck.errors import ActionError  # noqa: E402


def node(node_id, **props):
    return {"id": node_id, "type": "PipeWire:Interface:Node",
            "info": {"props": {"media.class": "Stream/Output/Audio", **props}}}


class ParseTests(unittest.TestCase):
    def test_only_output_streams_are_listed_and_sorted(self):
        doc = [
            {"id": 71, "type": "PipeWire:Interface:Node", "info": {
                "props": {"media.class": "Stream/Output/Audio", "node.description": "Music",
                          "application.process.binary": "mpv"},
                "params": {"Props": [{"channelVolumes": [0.2, 0.4], "mute": True}]}}},
            {"id": 68, "type": "PipeWire:Interface:Node", "info": {
                "props": {"media.class": "Stream/Output/Audio", "application.name": "Firefox",
                          "application.process.binary": "firefox", "media.name": "Playback"},
                "params": {"Props": [{"volume": 0.73, "mute": False}]}}},
            {"id": 12, "type": "PipeWire:Interface:Node", "info": {"props": {"media.class": "Audio/Sink"}}},
            {"id": "bad", "type": "PipeWire:Interface:Node",
             "info": {"props": {"media.class": "Stream/Output/Audio"}}},
            "junk",
        ]
        streams = mixer.parse_pw_dump(json.dumps(doc))
        self.assertEqual([s["id"] for s in streams], ["68", "71"])
        self.assertEqual(streams[0], {"id": "68", "name": "Firefox", "app": "firefox",
                                      "media": "Playback", "volume": 73, "muted": False})
        self.assertEqual(streams[1]["volume"], 30)          # mean of both channels
        self.assertTrue(streams[1]["muted"])

    def test_missing_props_means_unknown_level(self):
        [stream] = mixer.parse_pw_dump(json.dumps([node(5, **{"application.name": "Player"})]))
        self.assertIsNone(stream["volume"])
        self.assertFalse(stream["muted"])

    def test_bad_documents_are_rejected(self):
        self.assertIsNone(mixer.parse_pw_dump("not json"))
        self.assertIsNone(mixer.parse_pw_dump("{}"))

    def test_stream_count_is_capped(self):
        doc = [node(i, **{"application.name": f"App {i:02d}"}) for i in range(1, 60)]
        self.assertEqual(len(mixer.parse_pw_dump(json.dumps(doc))), mixer.MAX_STREAMS)


class AdapterTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        mixer.reset_cache()

    async def test_list_streams_without_pw_dump(self):
        with mock.patch.object(mixer.shutil, "which", return_value=None):
            self.assertEqual(await mixer.list_streams(), [])

    async def test_list_streams_reads_pw_dump(self):
        async def fake_run(args, timeout=3.0):
            return 0, json.dumps([node(9, **{"application.name": "VLC"})]), ""

        with mock.patch.object(mixer.shutil, "which", return_value="/usr/bin/pw-dump"), \
             mock.patch.object(mixer, "run", fake_run):
            [stream] = await mixer.list_streams()
        self.assertEqual(stream["name"], "VLC")

    async def test_missing_levels_are_filled_with_wpctl(self):
        async def fake_run(args, timeout=3.0):
            if args[0] == "pw-dump":
                return 0, json.dumps([node(9, **{"application.name": "VLC"})]), ""
            return 0, "Volume: 0.42 [MUTED]", ""

        with mock.patch.object(mixer.shutil, "which", return_value="/usr/bin/tool"), \
             mock.patch.object(mixer, "run", fake_run):
            [stream] = await mixer.list_streams()
        self.assertEqual(stream["volume"], 42)
        self.assertTrue(stream["muted"])

    async def test_unknown_stream_id_is_rejected(self):
        for bad in ("1; rm -rf /", "abc", "", "-1", "1" * 12, None, 68):
            with self.assertRaises(ActionError):
                mixer._stream_id(bad)

    async def test_volume_requires_a_whole_number_in_range(self):
        for bad in (500, -1, 12.5, True, "50", None):
            with self.assertRaises(ActionError):
                await mixer.set_stream_volume("68", bad)

    async def test_volume_is_refused_for_a_stream_that_is_gone(self):
        with mock.patch.object(mixer, "list_streams", mock.AsyncMock(return_value=[])):
            with self.assertRaises(ActionError):
                await mixer.set_stream_volume("68", 50)

    async def test_volume_and_mute_use_the_validated_id(self):
        calls = []

        async def fake_run(args, timeout=3.0):
            calls.append(args)
            return 0, "", ""

        with mock.patch.object(mixer, "list_streams", mock.AsyncMock(return_value=[{"id": "68"}])), \
             mock.patch.object(mixer, "run", fake_run):
            self.assertEqual(await mixer.set_stream_volume("68", 50), 50)
            self.assertFalse(await mixer.set_stream_mute("68", False))
        self.assertEqual(calls, [["wpctl", "set-volume", "68", "0.50"],
                                 ["wpctl", "set-mute", "68", "0"]])

    async def test_available_needs_both_tools(self):
        with mock.patch.object(mixer.shutil, "which",
                               side_effect=lambda n: "/x" if n == "pw-dump" else None):
            self.assertFalse(mixer.available())
            self.assertIn("wpctl", mixer.availability_reason())

    def test_app_key_prefers_the_binary_name(self):
        self.assertEqual(mixer.app_key({"app": "Firefox", "name": "Mozilla"}), "firefox")
        self.assertEqual(mixer.app_key({"app": "", "name": "Music"}), "music")
        self.assertEqual(mixer.app_key(None), "")

    async def test_stream_list_is_cached_between_calls(self):
        calls = []

        async def fake_run(args, timeout=3.0):
            calls.append(args)
            return 0, json.dumps([node(9, **{"application.name": "VLC"})]), ""

        with mock.patch.object(mixer.shutil, "which", return_value="/usr/bin/tool"), \
             mock.patch.object(mixer, "run", fake_run):
            await mixer.list_streams()
            await mixer.list_streams()
            await mixer.list_streams(force=True)
        self.assertEqual(len([c for c in calls if c[0] == "pw-dump"]), 2)

    async def test_mute_all_sets_every_stream(self):
        calls = []

        async def fake_run(args, timeout=3.0):
            calls.append(args)
            return 0, "", ""

        streams = [{"id": "1", "name": "A", "app": "a", "volume": 50, "muted": False},
                   {"id": "2", "name": "B", "app": "b", "volume": 50, "muted": True}]
        with mock.patch.object(mixer, "list_streams", mock.AsyncMock(return_value=streams)), \
             mock.patch.object(mixer, "run", fake_run):
            self.assertEqual(await mixer.set_all_muted(True), 2)
        self.assertEqual(calls, [["wpctl", "set-mute", "1", "1"],
                                 ["wpctl", "set-mute", "2", "1"]])

    async def test_mute_all_requires_a_boolean(self):
        with self.assertRaises(ActionError):
            await mixer.set_all_muted("yes")

    async def test_solo_unmutes_the_target_and_mutes_the_rest(self):
        calls = []

        async def fake_run(args, timeout=3.0):
            calls.append(args)
            return 0, "", ""

        streams = [{"id": "1", "name": "A", "app": "a"}, {"id": "2", "name": "B", "app": "b"}]
        with mock.patch.object(mixer, "list_streams", mock.AsyncMock(return_value=streams)), \
             mock.patch.object(mixer, "run", fake_run):
            self.assertEqual(await mixer.solo_stream("2"), "2")
        self.assertEqual(calls, [["wpctl", "set-mute", "1", "1"],
                                 ["wpctl", "set-mute", "2", "0"]])

    async def test_preset_is_applied_by_app_key(self):
        calls = []

        async def fake_run(args, timeout=3.0):
            calls.append(args)
            return 0, "", ""

        streams = [{"id": "1", "name": "Firefox", "app": "firefox", "volume": 70, "muted": False},
                   {"id": "2", "name": "Music", "app": "mpv", "volume": 30, "muted": False}]
        preset = {"volumes": {"firefox": {"volume": 40, "muted": True}}}
        with mock.patch.object(mixer, "list_streams", mock.AsyncMock(return_value=streams)), \
             mock.patch.object(mixer, "run", fake_run):
            self.assertEqual(await mixer.apply_preset(preset), 1)
        self.assertEqual(calls, [["wpctl", "set-volume", "1", "0.40"],
                                 ["wpctl", "set-mute", "1", "1"]])


if __name__ == "__main__":
    unittest.main()
