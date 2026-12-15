"""Offline tests with a fake HTTP session. Run with ComfyUI's Python: python -m unittest discover tests"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import civitai_nodes as cn  # noqa: E402


class Resp:
    def __init__(self, data, status_code=200):
        self.data, self.status_code, self.text = data, status_code, str(data)

    def json(self):
        return self.data


class Session:
    def __init__(self, *responses):
        self.responses, self.calls = list(responses), []

    def post(self, url, **kw):
        self.calls.append(kw)
        return self.responses.pop(0)

    get = post


class NodeTests(unittest.TestCase):
    def test_request_body(self):
        inp = cn.build_workflow("p", "16:9", "4K", 2, 0xFFFFFFFF)["steps"][0]["input"]
        self.assertEqual((inp["width"], inp["height"]), (5568, 3136))
        self.assertEqual(inp["seed"], cn.MAX_SEED)
        self.assertEqual(inp["outputFormat"], "png")

    def test_mature_flag_is_in_body_and_pays_yellow(self):
        s = Session(Resp({"status": "succeeded"}))
        cn.submit({"steps": []}, "t", allow_mature=True, session=s)
        self.assertIs(s.calls[0]["json"]["allowMatureContent"], True)
        self.assertEqual(s.calls[0]["json"]["currencies"], ["yellow"])
        self.assertNotIn("allowMatureContent", s.calls[0]["params"])

    def test_poll_survives_transient_errors(self):
        s = Session(Resp({}, 503), Resp({}, 429), Resp({"id": "w", "status": "succeeded"}))
        wf = cn.wait_for({"id": "w", "status": "processing"}, "t", session=s, sleep=lambda _: None)
        self.assertEqual(wf["status"], "succeeded")

    def test_blocked_images_are_reported(self):
        urls, problems = cn._images_of({"steps": [{"output": {"images": [
            {"url": "u1"}, {"url": "u2", "blockedReason": "nsfw"}]}}]})
        self.assertEqual(urls, ["u1"])
        self.assertEqual(problems, ["blocked: nsfw"])


if __name__ == "__main__":
    unittest.main()
