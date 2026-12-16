"""Example contract: JSON request, image bytes or {"image": "<base64>"} response.

Only the adapter knows the provider's protocol. Adapt payload() and unpack() or
replace generate() entirely for multipart uploads, local inference or async jobs.
"""
import base64
import json
import os
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from dsh_pov.camera import MAX_FILE, Shot


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def b64(data):
    return base64.b64encode(data).decode("ascii")


def payload(shot):
    body = {
        "prompt": shot.prompt,
        "background": b64(shot.background),
        "references": [b64(pic) for pic in shot.references],
        "width": shot.width,
        "height": shot.height,
    }
    if model := os.environ.get("POV_IMAGE_MODEL"):
        body["model"] = model
    return body


def unpack(data, content_type):
    if content_type.startswith("image/"):
        return data
    value = json.loads(data)["image"]
    return base64.b64decode(value.split(",", 1)[-1], validate=True)


def generate(shot: Shot) -> bytes:
    url = os.environ["POV_IMAGE_URL"]
    parts = urlsplit(url)
    if parts.scheme != "https" and not (parts.scheme == "http" and parts.hostname in ("127.0.0.1", "localhost", "::1")):
        raise ValueError("Use HTTPS or a loopback server")
    headers = {"Content-Type": "application/json"}
    if key := os.environ.get("POV_IMAGE_KEY"):
        headers["Authorization"] = "Bearer " + key
    req = Request(url, data=json.dumps(payload(shot)).encode(), headers=headers, method="POST")
    with build_opener(NoRedirect()).open(req, timeout=120) as response:
        raw = response.read(MAX_FILE * 2 + 1)
        if len(raw) > MAX_FILE * 2:
            raise ValueError("Response too large")
        return unpack(raw, response.headers.get_content_type())
