import unittest
from unittest.mock import Mock

from midjourney_api import MidjourneyAPI


def response_with(payload):
    response = Mock()
    response.json.return_value = payload
    return response


class MidjourneyAPITest(unittest.TestCase):
    def test_v8_posts_current_contract(self):
        session = Mock()
        session.post.return_value = response_with({"request_id": "req_v8", "status": "processing"})
        api = MidjourneyAPI(api_key="test-key", session=session)

        result = api.v8(
            "A cinematic astronaut",
            aspect_ratio="16:9",
            stylize=500,
            chaos=12,
            weird=40,
            image_url="https://example.com/reference.jpg",
            webhook_url="https://example.com/webhook",
        )

        self.assertEqual(result["request_id"], "req_v8")
        session.post.assert_called_once_with(
            "https://api.muapi.ai/api/v1/midjourney-v8",
            json={
                "prompt": "A cinematic astronaut",
                "image_url": "https://example.com/reference.jpg",
                "aspect_ratio": "16:9",
                "stylize": 500,
                "chaos": 12,
                "weird": 40,
                "webhook_url": "https://example.com/webhook",
            },
            headers=api.headers,
            timeout=120,
        )

    def test_v7_and_niji_select_their_endpoints(self):
        session = Mock()
        session.post.return_value = response_with({"request_id": "req", "status": "processing"})
        api = MidjourneyAPI(api_key="test-key", session=session)

        api.v7("A photorealistic portrait")
        api.niji("A manga character")

        self.assertEqual(session.post.call_args_list[0].args[0], "https://api.muapi.ai/api/v1/midjourney-v7")
        self.assertEqual(session.post.call_args_list[1].args[0], "https://api.muapi.ai/api/v1/midjourney-niji")

    def test_generation_rejects_invalid_inputs(self):
        api = MidjourneyAPI(api_key="test-key", session=Mock())

        with self.assertRaises(ValueError):
            api.generate("", model="midjourney-v8")
        with self.assertRaises(ValueError):
            api.generate("A scene", aspect_ratio="4:5")
        with self.assertRaises(ValueError):
            api.generate("A scene", model="midjourney-v6")
        with self.assertRaises(ValueError):
            api.generate("A scene", weird=3001)

    def test_wait_for_completion_polls_until_done(self):
        session = Mock()
        session.get.side_effect = [
            response_with({"request_id": "req", "status": "processing"}),
            response_with(
                {
                    "request_id": "req",
                    "status": "completed",
                    "outputs": ["https://example.com/one.png", "https://example.com/two.png"],
                }
            ),
        ]
        api = MidjourneyAPI(api_key="test-key", session=session)

        result = api.wait_for_completion("req", poll_interval=0, timeout=1)

        self.assertEqual(result["status"], "completed")
        self.assertEqual(api.extract_image_urls(result), ["https://example.com/one.png", "https://example.com/two.png"])
        self.assertEqual(session.get.call_count, 2)

    def test_generate_and_wait_requires_submission_id(self):
        session = Mock()
        session.post.return_value = response_with({"status": "processing"})
        api = MidjourneyAPI(api_key="test-key", session=session)

        with self.assertRaisesRegex(RuntimeError, "No request_id"):
            api.generate_and_wait("A scene", poll_interval=0, timeout=1)

class MidjourneyExtendedEndpointsTest(unittest.TestCase):
    def _api(self):
        session = Mock()
        session.post.return_value = response_with({"request_id": "req", "status": "processing"})
        return MidjourneyAPI(api_key="test-key", session=session), session

    def _last(self, session):
        call = session.post.call_args
        return call.args[0], call.kwargs["json"]

    def test_niji_v8_sends_raw_style(self):
        api, session = self._api()
        api.v8_niji("A manga heroine", aspect_ratio="2:3", style="raw")
        url, body = self._last(session)
        self.assertTrue(url.endswith("/midjourney-v8-niji"))
        self.assertEqual(body["style"], "raw")

    def test_imagine_posts_version_and_options(self):
        api, session = self._api()
        api.imagine("A conservatory", version="8.2", hd=True, speed="relaxed", aspect_ratio="3:2")
        url, body = self._last(session)
        self.assertTrue(url.endswith("/midjourney-imagine"))
        self.assertEqual((body["version"], body["hd"], body["speed"]), ("8.2", True, "relaxed"))
        with self.assertRaises(ValueError):
            api.imagine("x", version="9")

    def test_followups_use_request_id_and_index(self):
        api, session = self._api()
        api.upscale("req_1", index=2, mode="creative")
        self.assertEqual(self._last(session), (
            "https://api.muapi.ai/api/v1/midjourney-upscale",
            {"request_id": "req_1", "index": 2, "mode": "creative"}))
        api.reroll("req_1")
        self.assertEqual(self._last(session)[1], {"request_id": "req_1"})
        api.pan("req_1", "left")
        self.assertEqual(self._last(session)[1]["direction"], "left")
        with self.assertRaises(ValueError):
            api.pan("req_1", "diagonal")
        with self.assertRaises(ValueError):
            api.variation("req_1", index=5)

    def test_video_requires_exactly_one_source(self):
        api, session = self._api()
        api.video(image_url="https://example.com/a.png", resolution="720p")
        self.assertNotIn("request_id", self._last(session)[1])
        api.video(request_id="req_1", index=3)
        self.assertEqual(self._last(session)[1]["index"], 3)
        with self.assertRaises(ValueError):
            api.video()
        with self.assertRaises(ValueError):
            api.video(request_id="r", image_url="https://example.com/a.png")

    def test_edit_and_blend_validate_image_counts(self):
        api, session = self._api()
        api.edit("restyle", ["https://example.com/a.png"])
        api.blend(["https://example.com/a.png", "https://example.com/b.png"], aspect_ratio="3:2")
        with self.assertRaises(ValueError):
            api.blend(["https://example.com/a.png"])


if __name__ == "__main__":
    unittest.main()
