"""Shared code for the image stages: FLUX.2 klein on Cloudflare Workers AI (standard library only)."""

import base64
import hashlib
import json
import math
import os
import shutil
import sys
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone

from narration import RUNS_PATH, digest, log_run
from validate import ROOT

SHEET_DIR = ROOT / "outputs" / "reference"
KEYFRAME_DIR = ROOT / "outputs" / "keyframes"
CALL_TIMEOUT_S = 180
API_URL = "https://api.cloudflare.com/client/v4/accounts/{account}/ai/run/{model}"
# FLUX.2 klein 4B rates from Cloudflare's pricing page, read 2026-11-25.
NEURONS_PER_OUTPUT_TILE = 26.05
NEURONS_PER_INPUT_TILE = 5.37
FREE_NEURONS_PER_DAY = 10_000
MIME_BY_SUFFIX = {".png": "image/png", ".jpg": "image/jpeg"}


def env_value(name):
    """Read a setting from the environment, else from the .env file."""
    value = os.environ.get(name, "").strip()
    env_file = ROOT / ".env"
    if not value and env_file.is_file():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            key, _, found = line.partition("=")
            if key.strip() == name:
                value = found.strip().strip("\"'")
    return value


def suffix_for(data):
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if data.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    raise ValueError("the model did not return a PNG or JPEG image")


def find_image(folder, name):
    for suffix in MIME_BY_SUFFIX:
        path = folder / f"{name}{suffix}"
        if path.is_file():
            return path
    return None


def request_for(board, prompt, size, seed, references=()):
    """References are image paths, sent in order as input_image_0 to input_image_3."""
    return {"model": board["image"]["model"],
            "fields": {"prompt": prompt, "width": size["width"], "height": size["height"], "seed": seed},
            "references": list(references)}


def cache_key(request):
    return digest({"model": request["model"], "fields": request["fields"],
                   "references": [hashlib.sha256(p.read_bytes()).hexdigest() for p in request["references"]]})


def neuron_estimate(request):
    """Upper estimate: counts every started 512x512 tile; reference images are one tile each."""
    fields = request["fields"]
    tiles = math.ceil(fields["width"] / 512) * math.ceil(fields["height"] / 512)
    return tiles * NEURONS_PER_OUTPUT_TILE + len(request["references"]) * NEURONS_PER_INPUT_TILE


def cost_note(requests):
    neurons = sum(neuron_estimate(r) for r in requests)
    return (f"{len(requests)} image call(s), about {neurons:.0f} neurons "
            f"(free allowance: {FREE_NEURONS_PER_DAY} a day)")


def multipart(fields, references):
    boundary = uuid.uuid4().hex
    body = bytearray()
    for name, value in fields.items():
        body += (f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n'
                 f"{value}\r\n").encode()
    for number, path in enumerate(references):
        body += (f'--{boundary}\r\nContent-Disposition: form-data; name="input_image_{number}"; '
                 f'filename="{path.name}"\r\nContent-Type: {MIME_BY_SUFFIX[path.suffix]}\r\n\r\n').encode()
        body += path.read_bytes() + b"\r\n"
    body += f"--{boundary}--\r\n".encode()
    return bytes(body), f"multipart/form-data; boundary={boundary}"


def make_client():
    """Return a function that makes one call and returns the image bytes. No automatic retries."""
    account, token = env_value("CLOUDFLARE_ACCOUNT_ID"), env_value("CLOUDFLARE_API_TOKEN")
    if not account or not token:
        sys.exit("Add CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_API_TOKEN to the .env file.")

    def call(request):
        body, content_type = multipart(request["fields"], request["references"])
        http = urllib.request.Request(
            API_URL.format(account=account, model=request["model"]), data=body,
            headers={"Authorization": f"Bearer {token}", "Content-Type": content_type})
        try:
            with urllib.request.urlopen(http, timeout=CALL_TIMEOUT_S) as response:
                payload = json.load(response)
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode(errors="replace")[:400]
            raise RuntimeError(f"Cloudflare error {exc.code}: {detail}") from None
        # Accept the image at the top level or inside the usual "result" wrapper.
        result = payload.get("result") or payload
        if not result.get("image"):
            raise RuntimeError(f"no image in the response: {json.dumps(payload)[:400]}")
        return base64.b64decode(result["image"])

    return call


def is_current(folder, name, key):
    key_path = folder / f"{name}.sha256"
    return find_image(folder, name) is not None and key_path.is_file() and key_path.read_text() == key


def archive(folder, name):
    """Move an earlier take into history/ so iterations can be compared."""
    old = find_image(folder, name)
    if old is not None:
        history = folder / "history"
        history.mkdir(exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f")
        shutil.move(old, history / f"{name}.{stamp}{old.suffix}")


def generate_image(client, request, folder, name, entry, runs_path=RUNS_PATH):
    """Make one model call, save the image and add one line to runs.jsonl."""
    folder.mkdir(parents=True, exist_ok=True)
    key = cache_key(request)
    fields = request["fields"]
    entry = {"time": datetime.now(timezone.utc).isoformat(timespec="seconds"), **entry,
             "model": request["model"], "request_sha256": key, "seed": fields["seed"],
             "size": f"{fields['width']}x{fields['height']}",
             "references": [p.name for p in request["references"]]}
    start = time.monotonic()
    try:
        data = client(request)
        suffix = suffix_for(data)
        archive(folder, name)
        path = folder / f"{name}{suffix}"
        path.write_bytes(data)
        (folder / f"{name}.sha256").write_text(key)
    except Exception as exc:
        log_run(runs_path, {**entry, "status": "error", "latency_s": round(time.monotonic() - start, 2),
                            "error": f"{type(exc).__name__}: {exc}"[:500]})
        raise
    log_run(runs_path, {**entry, "status": "ok", "latency_s": round(time.monotonic() - start, 2),
                        "neurons_estimate": round(neuron_estimate(request), 1)})
    return path
