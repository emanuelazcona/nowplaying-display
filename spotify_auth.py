#!/usr/bin/env python3
"""One-time Spotify login. Run this on the Pi over SSH:

    python3 spotify_auth.py

It prints a link. Open the link in a browser on your Mac, approve access,
then copy the full address the browser lands on (it starts with
http://127.0.0.1:8888/callback and the page itself will fail to load,
which is expected) and paste it back here.

Writes config.json next to this script. Uses only the standard library.
"""

import base64
import json
import os
import secrets
import sys
import urllib.error
import urllib.parse
import urllib.request

REDIRECT_URI = "http://127.0.0.1:8888/callback"
SCOPE = "user-read-currently-playing"
CONFIG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")


def main():
    print("Paste the values from your app at developer.spotify.com/dashboard")
    client_id = input("Client ID: ").strip()
    client_secret = input("Client secret: ").strip()
    if not client_id or not client_secret:
        sys.exit("Both values are required.")

    state = secrets.token_urlsafe(16)
    query = urllib.parse.urlencode({
        "client_id": client_id,
        "response_type": "code",
        "redirect_uri": REDIRECT_URI,
        "scope": SCOPE,
        "state": state,
    })
    print("\n1. Open this link in a browser on your Mac and click Agree:\n")
    print("https://accounts.spotify.com/authorize?" + query)
    print("\n2. The browser will land on a page that fails to load. That is fine.")
    print("   Copy the whole address from the address bar and paste it below.\n")
    landed = input("Pasted address: ").strip()

    params = urllib.parse.parse_qs(urllib.parse.urlparse(landed).query)
    if "error" in params:
        sys.exit("Spotify returned an error: " + params["error"][0])
    if params.get("state", [""])[0] != state:
        sys.exit("State mismatch. Run the script again and use the fresh link.")
    code = params.get("code", [""])[0]
    if not code:
        sys.exit("No code found in that address. Copy the full address and try again.")

    body = urllib.parse.urlencode({
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": REDIRECT_URI,
    }).encode()
    basic = base64.b64encode(f"{client_id}:{client_secret}".encode()).decode()
    request = urllib.request.Request(
        "https://accounts.spotify.com/api/token",
        data=body,
        headers={
            "Authorization": "Basic " + basic,
            "Content-Type": "application/x-www-form-urlencoded",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            tokens = json.load(response)
    except urllib.error.HTTPError as err:
        sys.exit(f"Token exchange failed ({err.code}): {err.read().decode()}")

    config = {
        "client_id": client_id,
        "client_secret": client_secret,
        "refresh_token": tokens["refresh_token"],
    }
    with open(CONFIG_PATH, "w") as f:
        json.dump(config, f, indent=2)
    os.chmod(CONFIG_PATH, 0o600)
    print("\nSaved " + CONFIG_PATH + ". You are logged in.")


if __name__ == "__main__":
    main()
