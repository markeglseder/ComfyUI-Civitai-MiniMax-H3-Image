"""Offline tests with a fake HTTP session. Run with ComfyUI's Python: python -m unittest discover tests"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import civitai_nodes as cn  # noqa: E402
import h3_loras as hl  # noqa: E402

AIR = "urn:air:minimaxh3image:lora:civitai:1@2"


def version(base="MiniMax H3 Image", can=True, air=AIR):
    return Resp({"modelName": "m", "versionName": "v", "baseModel": base, "canGenerate": can, "air": air})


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

    def test_loras_are_sent_as_an_air_strength_map(self):
        inp = cn.build_workflow("p", "1:1", "2K", 1, 0, loras={AIR: 0.5})["steps"][0]["input"]
        self.assertEqual(inp["loras"], {AIR: 0.5})
        self.assertNotIn("loras", cn.build_workflow("p", "1:1", "2K", 1, 0)["steps"][0]["input"])

    def test_selector_chains_and_skips_disabled_rows(self):
        rows = '[{"air":"a","strength":0.7,"triggerWord":"w"},{"air":"b","on":false},{"air":""}]'
        (stack,) = hl.CivitaiH3LoraSelector().stack(rows, loras=[{"air": "z", "strength": 1.0}])
        self.assertEqual(stack, [{"air": "z", "strength": 1.0}, {"air": "a", "strength": 0.7, "triggerWord": "w"}])

    def test_resolve_uses_civitais_air_and_collects_trigger_words(self):
        # Civitai's official "Import from URL" can yield an `other` ecosystem; the lookup corrects it.
        entry = {"air": "urn:air:other:lora:civitai:1@2", "strength": 0.8, "triggerWord": "grain"}
        self.assertEqual(hl.resolve_stack([entry], session=Session(version())), ({AIR: 0.8}, ["grain"]))

    def test_wrong_base_model_or_disabled_lora_is_refused(self):
        for resp in (version(base="MiniMax H3"), version(can=False)):
            with self.assertRaises(cn.CivitaiError):
                hl.resolve_stack([{"air": AIR}], session=Session(resp))
        with self.assertRaises(cn.CivitaiError):
            hl.resolve_stack([{"air": "urn:air:sdxl:lora:huggingface:x@main"}], session=Session())

    def test_browser_requests_retry_once_and_report_bad_replies(self):
        s = Session(Resp({}, 503), Resp({"ok": 1}))
        self.assertEqual(hl._get("models", session=s, sleep=lambda _: None), {"ok": 1})

        class Html(Resp):
            def json(self):
                raise ValueError("no JSON")

        with self.assertRaisesRegex(cn.CivitaiError, "isn't JSON"):
            hl._get("models", session=Session(Html("<html>")))

    def test_mature_toggle_sets_nsfw(self):
        for mature, want in ((True, "true"), (False, "false")):
            s = Session(Resp({"items": []}))
            hl.search(mature=mature, session=s)
            self.assertEqual(s.calls[0]["params"]["nsfw"], want)

    def test_pasted_references(self):
        for ref, want in (
            (AIR, ("version", 2)),
            ("https://civitai.com/models/1/name?modelVersionId=2", ("version", 2)),
            ("https://civitai.com/api/download/models/2", ("version", 2)),
            ("https://civitai.red/models/1/name", ("model", 1)),
            ("2", ("version", 2)),
            ("nonsense", None),
        ):
            self.assertEqual(hl.parse_ref(ref), want, ref)


if __name__ == "__main__":
    unittest.main()
