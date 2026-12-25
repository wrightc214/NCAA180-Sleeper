"""Upload a PNG and post it to a Sleeper league chat."""
import json
import subprocess
import urllib.error
import urllib.request
from urllib.parse import urlsplit
import uuid


def send(year, league_id, image, caption, *, token, intended_league=None, before_post=None, client_id=None):
    if not token:
        raise SystemExit("The SLEEPER_SESSION_TOKEN Actions secret is missing.")

    try:
        # Sleeper started rejecting anonymous uploads (401) around Dec 21, 2026: send the session token.
        # The header goes in on stdin so the token never appears in the process arguments.
        uploaded = json.loads(subprocess.check_output([
            "curl", "--fail", "--silent", "--show-error", "--max-time", "25", "--header", "@-",
            "--form", f"file=@{image};type=image/png", "https://api.sleeper.app/upload",
        ], input=f"Authorization: {token}\n".encode()))
    except (subprocess.CalledProcessError, ValueError):
        raise SystemExit("Sleeper image upload failed before the chat post.") from None
    urls = [uploaded["url"], uploaded["url_original"]]
    for url in urls:
        parsed = urlsplit(url)
        if (parsed.scheme != "https" or parsed.netloc != "sleepercdn.com"
                or not parsed.path.startswith("/uploads/") or parsed.query or parsed.fragment):
            raise SystemExit("Sleeper returned an unexpected image URL.")
    size = [str(int(uploaded[field])) for field in ("width", "height")]
    if any(int(dimension) < 1 for dimension in size):
        raise SystemExit("Sleeper returned invalid image dimensions.")

    query = """
      mutation create_message($parentId: String!, $clientId: String, $text: String,
        $keys: [String], $values: [String]) {
        create_message(parent_type: "league", parent_id: $parentId, client_id: $clientId,
          text: $text, attachment_type: "photo", k_attachment_data: $keys, v_attachment_data: $values) {
          message_id parent_id attachment
        }
      }
    """
    body = {
        "operationName": "create_message",
        "query": query,
        "variables": {
            "parentId": league_id,
            "clientId": client_id or str(uuid.uuid5(
                uuid.NAMESPACE_URL, f"ncaa180.ccg/{year}/{league_id}/{intended_league or league_id}",
            )),
            "text": caption,
            "keys": ["url", "url_original", "width", "height", "pre_optimized"],
            "values": [*urls, *size, "true"],
        },
    }
    # Keep the session credential out of process arguments and workflow logs.
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, request, fp, code, msg, headers, newurl):
            return None

    request = urllib.request.Request(
        "https://sleeper.app/graphql",
        data=json.dumps(body).encode(),
        headers={
            "Authorization": token,
            "Content-Type": "application/json",
            "X-Sleeper-GraphQL-Op": "create_message",
        },
    )
    if before_post:
        before_post()
    try:
        with urllib.request.build_opener(NoRedirect()).open(request, timeout=20) as response:
            payload = json.load(response)
    except urllib.error.HTTPError as error:
        raise SystemExit(f"Sleeper returned HTTP {error.code}. Check chat before rerunning.") from None
    except (OSError, ValueError):
        raise SystemExit("Delivery could not be confirmed. Check chat before rerunning.") from None
    posted = (payload.get("data") or {}).get("create_message") or {}
    if (not posted.get("message_id") or str(posted.get("parent_id")) != league_id
            or not posted.get("attachment")):
        raise SystemExit("Sleeper did not confirm the trophy post. Check chat before rerunning.")
    print(f"Sleeper confirmed photo message {posted['message_id']} in league {league_id}.")
    return str(posted['message_id'])
