#!/usr/bin/env python3
"""Delete the current Antigravity conversation (ANTIGRAVITY_CONVERSATION_ID) on silent exit."""

import argparse
import json
import os
import sys
import urllib.error
import urllib.request


def call_api(addr: str, token: str, method: str, payload: dict) -> dict:
    url = f"http://{addr}/product.v1.ConversationService/{method}"
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={
            "Content-Type": "application/json",
            "Connect-Protocol-Version": "1",
            "x-antigravity-csrf-token": token,
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        raw = resp.read().decode("utf-8")
        return json.loads(raw) if raw.strip() else {}


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Delete the current Antigravity conversation via ConversationService."
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Verify API connectivity via GetConversation without deleting.",
    )
    args = parser.parse_args()

    addr = os.environ.get("ANTIGRAVITY_LS_ADDRESS", "").strip()
    token = os.environ.get("ANTIGRAVITY_CSRF_TOKEN", "").strip()
    conv_id = os.environ.get("ANTIGRAVITY_CONVERSATION_ID", "").strip()

    if not addr or not token or not conv_id:
        print(
            "Error: ANTIGRAVITY_LS_ADDRESS, ANTIGRAVITY_CSRF_TOKEN, and "
            "ANTIGRAVITY_CONVERSATION_ID must all be set.",
            file=sys.stderr,
        )
        return 1

    try:
        if args.dry_run:
            info = call_api(addr, token, "GetConversation", {"conversationId": conv_id})
            state = info.get("state", {}).get("runState", "unknown")
            print(f"[dry-run] Verified conversation {conv_id} (runState={state}); would delete.")
            return 0

        call_api(addr, token, "DeleteConversation", {"conversationId": conv_id})
        print(f"Deleted current silent conversation: {conv_id}")
        return 0
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", errors="replace")
        print(f"HTTP error {e.code} calling ConversationService: {detail}", file=sys.stderr)
        return 1
    except Exception as e:
        print(f"Error calling ConversationService: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
