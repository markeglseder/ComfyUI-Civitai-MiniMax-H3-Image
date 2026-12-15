# ComfyUI-Civitai-MiniMax-H3-Image

A ComfyUI custom node that generates **MiniMax H3 Image** pictures on **Civitai's GPUs** through the
[Civitai Orchestration API](https://developer.civitai.com/orchestration). No local model download or GPU needed.
You pay in Buzz, and the result comes back as a normal `IMAGE`.

Civitai's official [civitai-comfy-nodes](https://github.com/civitai/civitai-comfy-nodes) pack covers many recipes,
but had no H3 **Image** node when this was written. This fills that gap and can be installed alongside it.

## Install

```bash
cd ComfyUI/custom_nodes
git clone https://github.com/markeglseder/ComfyUI-Civitai-MiniMax-H3-Image
```

Restart ComfyUI and reload the browser tab. It only needs packages ComfyUI already ships (`requests`, `numpy`, `Pillow`, `torch`).

## API key

Create a key in your Civitai account settings, then either:

- set `CIVITAI_API_TOKEN` in the environment that launches ComfyUI (preferred), or
- paste it into the node's `api_token` field. **The key is then saved in your workflow files and image metadata**,
  so don't share those.

A ComfyUI app started from the Dock or Start menu may not see variables set in your shell profile.

## Node: `Civitai MiniMax H3 Image ☁️` (category `Civitai`)

| Input | Notes |
| --- | --- |
| `prompt` | Up to 20,000 characters. |
| `aspect_ratio`, `resolution` | 13 ratios, 2K or 4K. |
| `quantity`, `seed` | 1 to 4 images. An unchanged node is cached by ComfyUI and isn't billed again. |
| `dry_run_cost_only` | Returns the price (`whatif=true`) and a blank image. Nothing is generated or billed. |
| `allow_mature_content` | Off by default. When on, the job pays in yellow Buzz unless you set `buzz_currencies`. |
| `buzz_currencies` | For example `blue,green`. Empty uses Civitai's default. |
| `output_format` | `png` (default), `jpeg` or `webP`. |
| `timeout_seconds` | How long to wait. A job that times out may still finish and be billed. |
| `diffusion_model_air` | Optional compatible checkpoint AIR. |
| `loras` | Optional. Connect either LoRA selector (below). |
| `add_trigger_words` | Off by default. Appends the selected LoRAs' trigger words to the prompt. |

Outputs: `image`, `info` (workflow id and cost) and `raw_json` (the full workflow response).

## LoRAs

Both selectors output the same `CIVITAI_LORAS` socket, and you can chain them.

**`Civitai H3 LoRA Selector ☁️`** (included). Click **＋ Add H3 LoRA** to search Civitai's `MiniMax H3 Image` LoRAs
with previews, sort them, or paste a model URL, AIR or version id. Each row has an on/off box, a version menu when
there is more than one, and a strength. Mature results are hidden unless you tick **Mature** in the browser; this is
separate from the node's `allow_mature_content`.

**`Civitai LoRA Selector`** from [civitai-comfy-nodes](https://github.com/civitai/civitai-comfy-nodes) also connects.
Its **Browse** button did not list H3 Image versions when this was written, so use its **Import from URL** with the
H3 Image version's URL (the one with `?modelVersionId=`). A bare model URL can pick a version for another model.

Before anything is submitted, the node looks each LoRA up on Civitai and stops with a message if it is not a
`MiniMax H3 Image` LoRA or is not enabled for on-site generation. This matters because a price quote accepts LoRAs
for other models, H3 **video** LoRAs included, and Civitai's generator does not support those on H3 Image.

## Cost

Quoted by the live API in December 2026 for one 16:9 image: **23 Buzz at 2K, 86 at 4K**. LoRAs can add to that,
including a fee set by the LoRA's creator (a 2K quote with three LoRAs was 27). Prices change, so use
`dry_run_cost_only` to check.

## Status

- The request format was checked against Civitai's published API schema and accepted by live `whatif` quotes,
  LoRAs included. Both selectors were tried in ComfyUI 0.49.1 with `dry_run_cost_only`.
- **A real generation has not been run through this node yet.** Waiting, downloading and error handling are only
  tested against a fake session. No real generation has confirmed a LoRA's effect on the picture.
- **Mature content is unconfirmed.** The API accepts the request and quotes it in yellow Buzz, but nobody has checked
  that a civitai.com key gets mature images back.

## Model license

MiniMax H3 is released under the
[MiniMax H3 Community License](https://huggingface.co/MiniMaxAI/MiniMax-H3/blob/main/LICENSE). Among other things it
**forbids using H3 or its outputs to improve any other AI model**, and its grant **excludes some territories,
including the US, EU, UK and South Korea**, for both use of the model and of its outputs. Check how that and Civitai's
terms apply to you. This repository contains no model weights; its MIT license covers only the node code.

## Tests

```bash
python -m unittest discover tests
```

Use the Python that runs ComfyUI.
