#!/usr/bin/env python3
"""
Transmission Status Retrieval
Lists active torrents along with their progress/details from local transmission server.
Local transmission server is http://192.168.86.235/
"""

import json
import sys
import urllib.request
import urllib.error

TRANSMISSION_URL = "http://192.168.86.235:9091/transmission/rpc"


def get_session_id(url):
    """Fetch the X-Transmission-Session-Id required for RPC calls."""
    req = urllib.request.Request(url, method="POST")
    try:
        urllib.request.urlopen(req)
    except urllib.error.HTTPError as e:
        if e.code == 409:
            return e.headers["X-Transmission-Session-Id"]
        raise
    return None


def rpc_request(url, session_id, method, arguments=None):
    """Send an RPC request to the Transmission daemon."""
    payload = {"method": method}
    if arguments:
        payload["arguments"] = arguments
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, method="POST")
    req.add_header("X-Transmission-Session-Id", session_id)
    req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req) as resp:
        return json.loads(resp.read().decode("utf-8"))


def format_size(size_bytes):
    """Format bytes into a human-readable string."""
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(size_bytes) < 1024:
            return f"{size_bytes:.2f} {unit}"
        size_bytes /= 1024
    return f"{size_bytes:.2f} PB"


def format_eta(seconds):
    """Format seconds into a human-readable ETA."""
    if seconds < 0:
        return "Unknown"
    hours, remainder = divmod(seconds, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours > 0:
        return f"{int(hours)}h {int(minutes)}m"
    if minutes > 0:
        return f"{int(minutes)}m {int(secs)}s"
    return f"{int(secs)}s"


STATUS_MAP = {
    0: "Stopped",
    1: "Check waiting",
    2: "Checking",
    3: "Download waiting",
    4: "Downloading",
    5: "Seed waiting",
    6: "Seeding",
}


def main():
    session_id = get_session_id(TRANSMISSION_URL)
    if not session_id:
        print("Error: could not obtain session ID from Transmission.")
        sys.exit(1)

    result = rpc_request(
        TRANSMISSION_URL,
        session_id,
        "torrent-get",
        {
            "fields": [
                "id", "name", "status", "percentDone", "totalSize",
                "rateDownload", "rateUpload", "eta", "peersConnected",
            ]
        },
    )

    torrents = result.get("arguments", {}).get("torrents", [])
    active = [t for t in torrents if t["status"] in (4, 6)]

    if not active:
        print("No active torrents.")
        return

    print(f"{'Name':<50} {'Status':<12} {'Progress':>8} {'Down':>10} {'Up':>10} {'ETA':>10}")
    print("-" * 104)

    for t in active:
        print(
            f"{t['name'][:50]:<50} "
            f"{STATUS_MAP.get(t['status'], 'Unknown'):<12} "
            f"{t['percentDone'] * 100:>7.1f}% "
            f"{format_size(t['rateDownload']) + '/s':>10} "
            f"{format_size(t['rateUpload']) + '/s':>10} "
            f"{format_eta(t['eta']):>10}"
        )

    print(f"\nTotal active: {len(active)}")


if __name__ == "__main__":
    main()
