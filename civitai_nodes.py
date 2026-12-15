"""
Civitai on-site generator nodes for ComfyUI.

CivitaiMiniMaxH3Image submits a text-to-image job to Civitai's orchestration API
(https://developer.civitai.com/orchestration), waits for it, downloads the result and
returns it as a normal IMAGE tensor. Generation runs on Civitai's GPUs and is paid in Buzz.

Auth: Civitai API key, either in the node's `api_token` field or in the CIVITAI_API_TOKEN
environment variable (preferred; keeps the key out of saved workflows).

Wire format mirrors Civitai's own handler (minimax-h3-image.handler.ts): one `imageGen`
step, engine=comfy, ecosystem=h3-image, operation=createImage. Field names and limits follow
https://orchestration.civitai.com/openapi/v2-consumers.json. The node has no negative prompt or
CFG input: H3 Image is a six-step distilled model and Civitai's own generator exposes neither.
"""

import io
import json
import os
import time
import uuid

import numpy as np
import requests
import torch
from PIL import Image

try:
    from . import h3_loras
except ImportError:  # imported as a plain module by the tests
    import h3_loras

API_BASE = "https://orchestration.civitai.com"

# Civitai's 2K table (width, height). 4K doubles both sides. Multiples of 32, 4 to 20 MP.
ASPECT_RATIOS = {
    "3:1": (3552, 1184),
    "21:9": (3136, 1344),
    "16:9": (2784, 1568),
    "3:2": (2560, 1696),
    "4:3": (2400, 1792),
    "5:4": (2304, 1856),
    "1:1": (2048, 2048),
    "4:5": (1856, 2304),
    "3:4": (1792, 2400),
    "2:3": (1696, 2560),
    "9:16": (1568, 2784),
    "9:21": (1344, 3136),
    "1:3": (1184, 3552),
}
RESOLUTION_SCALE = {"2K": 1, "4K": 2}
OUTPUT_FORMATS = ["png", "jpeg", "webP"]
MAX_SEED = 0x7FFFFFFF  # the API field is a signed 32-bit integer
POLL_RETRIES = 4  # consecutive transient errors tolerated while polling a paid job
POLL_SCHEDULE = [2, 5, 10, 15, 30]  # seconds, then every 30 s (Civitai's suggested cadence)
TERMINAL_OK = {"succeeded"}
TERMINAL_BAD = {"failed", "expired", "canceled"}


CivitaiError = h3_loras.CivitaiError


def _headers(token):
    return {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}


def _resolve_token(token):
    token = (token or "").strip() or os.environ.get("CIVITAI_API_TOKEN", "").strip()
    if not token:
        raise CivitaiError(
            "No Civitai API key. Set CIVITAI_API_TOKEN in the environment that launches "
            "ComfyUI, or paste a key into the node's api_token field."
        )
    return token


def build_workflow(prompt, aspect_ratio, resolution, quantity, seed, diffusion_model="",
                   output_format="png", loras=None):
    """Request body for POST /v2/consumer/workflows (one imageGen step)."""
    w, h = ASPECT_RATIOS[aspect_ratio]
    s = RESOLUTION_SCALE[resolution]
    inp = {
        "engine": "comfy",
        "ecosystem": "h3-image",
        "operation": "createImage",
        "prompt": prompt,
        "width": w * s,
        "height": h * s,
        "quantity": int(quantity),
        "seed": int(seed) & MAX_SEED,
        "outputFormat": output_format,  # the API's default is jpeg
    }
    if diffusion_model.strip():
        inp["diffusionModel"] = diffusion_model.strip()
    if loras:
        inp["loras"] = dict(loras)  # {air: strength}, as Civitai's own handler sends it
    return {"steps": [{"$type": "imageGen", "input": inp}]}


def _check(resp):
    if resp.status_code in (401, 403):
        raise CivitaiError(f"Civitai rejected the API key ({resp.status_code}): {resp.text[:300]}")
    if resp.status_code == 402:
        raise CivitaiError(f"Not enough Buzz of an allowed currency (402): {resp.text[:300]}")
    if resp.status_code >= 400:
        raise CivitaiError(f"Civitai API error {resp.status_code}: {resp.text[:500]}")


def _images_of(workflow):
    """Pull blob URLs from a finished workflow (imageGen -> output.images, comfy -> output.blobs)."""
    urls = []
    for step in workflow.get("steps", []):
        out = step.get("output") or {}
        for key in ("images", "blobs"):
            for blob in out.get(key) or []:
                if blob.get("url"):
                    urls.append(blob["url"])
    return urls


def submit(body, token, whatif=False, allow_mature=False, currencies=None, wait=60, session=requests):
    body = dict(body)
    # allowMatureContent belongs in the body. As a query parameter the API ignores it.
    body["allowMatureContent"] = bool(allow_mature)
    if allow_mature and not currencies:
        currencies = ["yellow"]  # blue and green Buzz can't pay for mature content
    if currencies:
        body["currencies"] = list(currencies)
    body["externalId"] = uuid.uuid4().hex
    params = {"whatif": str(bool(whatif)).lower(), "wait": int(wait)}
    r = session.post(f"{API_BASE}/v2/consumer/workflows", params=params, json=body,
                     headers=_headers(token), timeout=wait + 30)
    _check(r)
    return r.json()


def _check_interrupted():
    """Let ComfyUI's Cancel button stop the wait. No-op outside ComfyUI."""
    try:
        from comfy import model_management
    except ImportError:
        return
    model_management.throw_exception_if_processing_interrupted()


def wait_for(workflow, token, timeout_s=600, session=requests, sleep=time.sleep):
    deadline = time.time() + timeout_s
    i = errors = 0
    wid = workflow.get("id")
    while workflow.get("status") not in TERMINAL_OK | TERMINAL_BAD:
        if time.time() > deadline:
            raise CivitaiError(f"Timed out after {timeout_s}s; workflow {wid} may still be running (and billed).")
        _check_interrupted()
        sleep(POLL_SCHEDULE[min(i, len(POLL_SCHEDULE) - 1)])
        i += 1
        try:
            r = session.get(f"{API_BASE}/v2/consumer/workflows/{wid}",
                            headers=_headers(token), timeout=60)
            if r.status_code == 429 or r.status_code >= 500:
                raise requests.ConnectionError(f"HTTP {r.status_code}")
        except (requests.ConnectionError, requests.Timeout) as e:
            errors += 1
            if errors > POLL_RETRIES:
                raise CivitaiError(f"Lost contact with workflow {wid} (may still be billed): {e}") from e
            continue
        errors = 0
        _check(r)
        workflow = r.json()
    if workflow["status"] in TERMINAL_BAD:
        raise CivitaiError(f"Workflow {wid} ended {workflow['status']}: {str(workflow)[:600]}")
    return workflow


def _images_of(workflow):
    """(urls, problems) for the image blobs of a finished workflow."""
    urls, problems = [], []
    for step in workflow.get("steps", []):
        out = step.get("output") or {}
        problems += out.get("errors") or []
        for blob in out.get("images") or []:
            if blob.get("blockedReason"):
                problems.append(f"blocked: {blob['blockedReason']}")
            elif blob.get("url"):
                urls.append(blob["url"])
    return urls, problems


def _to_tensor(pil):
    arr = np.asarray(pil.convert("RGB"), dtype=np.float32) / 255.0
    return torch.from_numpy(arr)[None, ...]


class CivitaiMiniMaxH3Image:
    CATEGORY = "Civitai"
    FUNCTION = "generate"
    RETURN_TYPES = ("IMAGE", "STRING", "STRING")
    RETURN_NAMES = ("image", "info", "raw_json")

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "prompt": ("STRING", {"multiline": True, "default": ""}),
                "aspect_ratio": (list(ASPECT_RATIOS), {"default": "16:9"}),
                "resolution": (list(RESOLUTION_SCALE), {"default": "2K"}),
                "quantity": ("INT", {"default": 1, "min": 1, "max": 4}),
                "seed": ("INT", {"default": 0, "min": 0, "max": MAX_SEED}),
                "dry_run_cost_only": ("BOOLEAN", {"default": False}),
            },
            "optional": {
                "api_token": ("STRING", {"default": ""}),
                "allow_mature_content": ("BOOLEAN", {"default": False}),
                "buzz_currencies": ("STRING", {"default": "", "tooltip": "comma list of blue,green,yellow; empty = Civitai default, or yellow when mature content is allowed"}),
                "timeout_seconds": ("INT", {"default": 600, "min": 30, "max": 3600}),
                "diffusion_model_air": ("STRING", {"default": "", "tooltip": "advanced: override model AIR; leave empty for Civitai's default H3 Image"}),
                "output_format": (OUTPUT_FORMATS, {"default": "png"}),
                "loras": ("CIVITAI_LORAS", {"tooltip": "H3 Image LoRAs from Civitai H3 LoRA Selector or Civitai LoRA Selector"}),
                "add_trigger_words": ("BOOLEAN", {"default": False, "tooltip": "append the selected LoRAs' trigger words to the prompt"}),
            },
        }

    def generate(self, prompt, aspect_ratio, resolution, quantity, seed, dry_run_cost_only,
                 api_token="", allow_mature_content=False, buzz_currencies="",
                 timeout_seconds=600, diffusion_model_air="", output_format="png",
                 loras=None, add_trigger_words=False):
        token = _resolve_token(api_token)
        if not prompt.strip():
            raise CivitaiError("Empty prompt.")
        currencies = [c.strip() for c in buzz_currencies.split(",") if c.strip()]
        lora_map, words = h3_loras.resolve_stack(loras, token)
        if add_trigger_words and words:
            prompt = f"{prompt.rstrip()}\n{', '.join(words)}"
        body = build_workflow(prompt, aspect_ratio, resolution, quantity, seed,
                              diffusion_model_air, output_format, lora_map)
        used = f" loras={lora_map}" if lora_map else ""

        if dry_run_cost_only:
            wf = submit(body, token, whatif=True, allow_mature=allow_mature_content, currencies=currencies, wait=0)
            info = f"whatif: {wf.get('cost') or wf}{used}"
            print(f"[CivitaiH3] {info}")
            blank = torch.zeros((1, 64, 64, 3), dtype=torch.float32)
            return (blank, info, json.dumps(wf))

        wf = submit(body, token, allow_mature=allow_mature_content, currencies=currencies,
                    wait=min(60, timeout_seconds))
        wf = wait_for(wf, token, timeout_s=timeout_seconds)
        urls, problems = _images_of(wf)
        if not urls:
            raise CivitaiError(
                f"Workflow {wf.get('id')} succeeded but returned no image: "
                f"{'; '.join(problems) or str(wf)[:600]}"
            )
        tensors = []
        for u in urls:
            r = requests.get(u, timeout=120)
            r.raise_for_status()
            tensors.append(_to_tensor(Image.open(io.BytesIO(r.content))))
        batch = torch.cat(tensors, dim=0) if len({t.shape for t in tensors}) == 1 else tensors[0]
        info = f"workflow={wf.get('id')} images={len(urls)} cost={wf.get('cost')}{used}"
        print(f"[CivitaiH3] {info}")
        return (batch, info, json.dumps(wf))


NODE_CLASS_MAPPINGS = {
    "CivitaiMiniMaxH3Image": CivitaiMiniMaxH3Image,
    "CivitaiH3LoraSelector": h3_loras.CivitaiH3LoraSelector,
}
NODE_DISPLAY_NAME_MAPPINGS = {
    "CivitaiMiniMaxH3Image": "Civitai MiniMax H3 Image ☁️",
    "CivitaiH3LoraSelector": "Civitai H3 LoRA Selector ☁️",
}
