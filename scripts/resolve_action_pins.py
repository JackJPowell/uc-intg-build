"""Maintainer utility: resolve reviewed action version tags to immutable commit SHAs."""

import json
import urllib.request

ACTIONS = {
    "actions/checkout": "v7.0.1",
    "actions/upload-artifact": "v7.0.2",
    "actions/download-artifact": "v8.0.2",
    "actions/setup-node": "v7.1.0",
    "actions/cache": "v5",
    "astral-sh/setup-uv": "v7",
    "docker/setup-qemu-action": "v4",
    "docker/setup-buildx-action": "v4",
    "docker/login-action": "v4",
    "docker/metadata-action": "v6",
    "docker/build-push-action": "v7",
}


def get(url):
    with urllib.request.urlopen(url, timeout=30) as response:
        return json.load(response)


if __name__ == "__main__":
    pins = {}
    for repository, tag in ACTIONS.items():
        obj = get(f"https://api.github.com/repos/{repository}/git/ref/tags/{tag}")["object"]
        while obj["type"] == "tag":
            obj = get(obj["url"])["object"]
        pins[repository] = {"version": tag, "sha": obj["sha"]}
    print(json.dumps(pins, indent=2))
