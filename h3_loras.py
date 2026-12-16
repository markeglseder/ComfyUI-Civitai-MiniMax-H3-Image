"""
LoRA support for the H3 Image node: the pre-flight check, the H3 LoRA selector node, and the two
routes behind its browser.

LoRA stacks use the same `CIVITAI_LORAS` socket type and entry shape as Civitai's official
civitai-comfy-nodes pack ([{air, strength, triggerWord?}]), so either selector can feed the node.
That pack is not required.

Why check before submitting: a `whatif` quote accepts LoRAs made for other models (an SDXL or an
H3 *video* LoRA is priced without complaint), and Civitai's generator does not support either on
H3 Image. So each LoRA's base model is looked up first, and a wrong one never reaches a paid job.
"""

import json
import logging
import os
import re
import time

import requests

SITE = "https://civitai.com/api/v1"
BASE_MODEL = "MiniMax H3 Image"
SORTS = ["Most Downloaded", "Highest Rated", "Newest"]
HEADERS = {"User-Agent": "ComfyUI-Civitai-MiniMax-H3-Image", "Accept": "application/json"}


class CivitaiError(RuntimeError):
    pass


def _get(path, token="", params=None, session=requests, sleep=time.sleep):
    headers = dict(HEADERS)
    token = (token or "").strip() or os.environ.get("CIVITAI_API_TOKEN", "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    for last in (False, True):  # Civitai's search has brief outages, so try twice
        try:
            r = session.get(f"{SITE}/{path}", params=params, headers=headers, timeout=30)
        except requests.RequestException as e:
            if last:
                raise CivitaiError(f"Could not reach Civitai: {e}") from e
        else:
            if last or (r.status_code != 429 and r.status_code < 500):
                break
        sleep(1)
    if r.status_code == 404:
        raise CivitaiError(f"Civitai has no such resource ({path}).")
    if r.status_code >= 400:
        raise CivitaiError(f"Civitai lookup failed ({r.status_code}): {r.text[:200]}")
    try:
        return r.json()
    except ValueError as e:
        raise CivitaiError(f"Civitai sent a reply that isn't JSON ({r.status_code}): {r.text[:200]}") from e


def version_id_of(air):
    """Model-version id of a Civitai LoRA AIR (urn:air:<eco>:lora:civitai:<model>@<version>)."""
    m = re.search(r"(?:^|:)civitai:\d+@(\d+)", air or "")
    if not m:
        raise CivitaiError(f"Not a Civitai LoRA AIR with a version: {air!r}")
    return int(m.group(1))


def check_version(version_id, token="", session=requests):
    """Civitai's record for a version, or an error if H3 Image can't generate with it."""
    v = _get(f"model-versions/mini/{int(version_id)}", token, session=session)
    name = f"{v.get('modelName')} ({v.get('versionName')})"
    if v.get("baseModel") != BASE_MODEL or not re.search(r":(lora|lycoris|locon|dora):", v.get("air") or ""):
        raise CivitaiError(f"{name} is not a {BASE_MODEL} LoRA (base model: {v.get('baseModel')}). H3 video, SDXL, Flux and other LoRAs don't work on this model.")
    if v.get("canGenerate") is False:
        raise CivitaiError(f"{name} is not enabled for on-site generation on Civitai. Remove or disable it.")
    return v


def resolve_stack(stack, token="", session=requests):
    """CIVITAI_LORAS stack -> ({air: strength} for the API, [trigger words])."""
    loras, words = {}, []
    for entry in stack or []:
        air = (entry.get("air") or "").strip()
        if not air:
            continue
        v = check_version(version_id_of(air), token, session=session)
        loras[v["air"]] = float(entry.get("strength", 1.0))
        word = (entry.get("triggerWord") or "").strip()
        if word and word not in words:
            words.append(word)
    return loras, words


# ---- browser behind the selector node --------------------------------------------------------


def _thumbnail(version, mature):
    for img in version.get("images") or []:
        url = img.get("url")
        if url and img.get("type", "image") == "image" and (mature or (img.get("nsfwLevel") or 0) <= 2):
            return re.sub(r"/(orig|original=true|width=\d+)/", "/width=450/", url)
    return ""


def _entry(model, versions, mature):
    """One picker card: a model and its usable H3 Image versions, newest first."""
    out = [
        {
            "id": v["id"],
            "name": v.get("name") or str(v["id"]),
            "air": f"urn:air:minimaxh3image:lora:civitai:{model['id']}@{v['id']}",
            "trainedWords": v.get("trainedWords") or [],
            "thumbnailUrl": _thumbnail(v, mature),
        }
        for v in versions
    ]
    return {
        "modelId": model["id"],
        "name": model.get("name") or str(model["id"]),
        "creator": (model.get("creator") or {}).get("username") or "",
        "downloads": (model.get("stats") or {}).get("downloadCount") or 0,
        "versions": out,
    }


def _h3_versions(model):
    return [v for v in model.get("modelVersions") or [] if v.get("baseModel") == BASE_MODEL and v.get("supportsGeneration") is not False]


def search(query="", sort=SORTS[0], mature=False, cursor="", session=requests):
    params = {
        "types": "LORA",
        "baseModels": BASE_MODEL,
        "limit": 24,
        "sort": sort if sort in SORTS else SORTS[0],
        "nsfw": "true" if mature else "false",
    }
    if query.strip():
        params["query"] = query.strip()
    if cursor:
        params["cursor"] = cursor
    data = _get("models", params=params, session=session)
    items = [_entry(m, _h3_versions(m), mature) for m in data.get("items") or [] if _h3_versions(m)]
    return {"items": items, "nextCursor": str((data.get("metadata") or {}).get("nextCursor") or "")}


def parse_ref(ref):
    """('version'|'model', id) from an AIR, a civitai model/version URL, or a bare version id."""
    ref = (ref or "").strip()
    for kind, pattern in (
        ("version", r"civitai:\d+@(\d+)"),
        ("version", r"[?&]modelVersionId=(\d+)"),
        ("version", r"/(?:model-versions|download/models)/(\d+)"),
        ("model", r"/models/(\d+)"),
        ("version", r"^(\d+)$"),
    ):
        m = re.search(pattern, ref)
        if m:
            return kind, int(m.group(1))
    return None


def lookup(ref, mature=True, session=requests):
    """A picker card for a pasted AIR, URL or version id, with the wanted version first."""
    parsed = parse_ref(ref)
    if not parsed:
        raise CivitaiError("Paste a Civitai model URL, an AIR or a version id.")
    kind, rid = parsed
    wanted = None
    if kind == "version":
        wanted = rid
        rid = _get(f"model-versions/{rid}", session=session)["modelId"]
    model = _get(f"models/{rid}", session=session)
    if model.get("type") not in ("LORA", "LoCon", "DoRA"):
        raise CivitaiError(f"{model.get('name')} is a {model.get('type')}, not a LoRA.")
    versions = _h3_versions(model)
    if wanted:
        check_version(wanted, session=session)  # raises with the reason if it can't be used
        versions.sort(key=lambda v: v["id"] != wanted)
    elif versions:
        check_version(versions[0]["id"], session=session)
    if not versions:
        raise CivitaiError(f"{model.get('name')} has no {BASE_MODEL} version that Civitai can generate with.")
    return _entry(model, versions, mature)


def register_routes():
    """Add the browser's routes to ComfyUI's server. No-op outside ComfyUI."""
    try:
        import asyncio

        from aiohttp import web
        from server import PromptServer

        routes = PromptServer.instance.routes
    except (ImportError, AttributeError):
        return

    async def reply(fn, *args):
        try:
            return web.json_response(await asyncio.to_thread(fn, *args))
        except CivitaiError as e:
            logging.warning("Civitai H3 LoRA browser %s%s: %s", fn.__name__, args, e)
            return web.json_response({"error": str(e)}, status=400)
        except Exception as e:  # otherwise the browser only shows "HTTP 500"
            logging.exception("Civitai H3 LoRA browser %s%s failed", fn.__name__, args)
            return web.json_response({"error": f"{type(e).__name__}: {e}"}, status=500)

    @routes.get("/civitai_h3/loras")
    async def _search(request):
        q = request.query
        return await reply(search, q.get("query", ""), q.get("sort", ""), q.get("mature") == "1", q.get("cursor", ""))

    @routes.get("/civitai_h3/lora")
    async def _lookup(request):
        q = request.query
        return await reply(lookup, q.get("ref", ""), q.get("mature") == "1")


class CivitaiH3LoraSelector:
    """Pick any number of H3 Image LoRAs. The rows UI in web/h3_lora_selector.js writes `loras_json`."""

    CATEGORY = "Civitai"
    FUNCTION = "stack"
    RETURN_TYPES = ("CIVITAI_LORAS",)
    RETURN_NAMES = ("loras",)

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {"loras_json": ("STRING", {"default": "[]"})},
            "optional": {"loras": ("CIVITAI_LORAS", {"tooltip": "Chain from another LoRA selector"})},
        }

    def stack(self, loras_json="[]", loras=None):
        try:
            rows = json.loads(loras_json or "[]")
        except ValueError as e:
            raise CivitaiError(f"loras_json is not valid JSON: {e}") from e
        stack = list(loras or [])
        for row in rows:
            air = (row.get("air") or "").strip()
            if not air or row.get("on") is False:
                continue
            entry = {"air": air, "strength": float(row.get("strength", 1.0))}
            word = (row.get("triggerWord") or "").strip()
            if word:
                entry["triggerWord"] = word
            stack.append(entry)
        return (stack,)
