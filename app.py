import os
import time
import logging
import pickle
from flask import Flask, redirect, url_for, session, request, render_template
from google_auth_oauthlib.flow import Flow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

# -----------------------------
# Setup
# -----------------------------
app = Flask(__name__)

# Load secrets from environment variables
app.secret_key = os.environ.get("FLASK_SECRET_KEY")
if not app.secret_key:
    raise RuntimeError("FLASK_SECRET_KEY is not set!")

# Path to client_secret.json (set as secret file in Render)
CLIENT_SECRETS_FILE = os.environ.get("CLIENT_SECRETS_FILE")
if not CLIENT_SECRETS_FILE or not os.path.exists(CLIENT_SECRETS_FILE):
    raise RuntimeError("CLIENT_SECRETS_FILE environment variable is not set or file not found!")

SCOPES = ["https://www.googleapis.com/auth/youtube"]

# Logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# -----------------------------
# Routes
# -----------------------------
@app.route("/")
def index():
    return render_template("index.html")

@app.route("/logout")
def logout():
    session.pop("credentials", None)
    return redirect(url_for("index"))

@app.route("/privacy")
def privacy():
    return render_template("privacy.html")

@app.route("/terms")
def terms():
    return render_template("terms.html")

@app.route("/authorize")
def authorize():
    try:
        flow = Flow.from_client_secrets_file(
            CLIENT_SECRETS_FILE,
            scopes=SCOPES,
            redirect_uri=url_for("oauth2callback", _external=True)
        )
        auth_url, state = flow.authorization_url(
            access_type="offline",
            include_granted_scopes="true"
        )
        session["state"] = state
        return redirect(auth_url)
    except Exception as e:
        logger.error(f"Authorization failed: {e}")
        return f"Authorization failed: {e}"


@app.route("/oauth2callback")
def oauth2callback():
    try:
        state = session.get("state")
        if not state:
            return "Session state missing. Start authorization again."

        flow = Flow.from_client_secrets_file(
            CLIENT_SECRETS_FILE,
            scopes=SCOPES,
            state=state,
            redirect_uri=url_for("oauth2callback", _external=True)
        )
        flow.fetch_token(authorization_response=request.url)
        creds = flow.credentials
        session["credentials"] = pickle.dumps(creds)
        return redirect(url_for("playlist_form"))
    except Exception as e:
        logger.error(f"OAuth callback failed: {e}")
        return f"OAuth callback failed: {e}"


@app.route("/playlist", methods=["GET", "POST"])
def playlist_form():
    if "credentials" not in session:
        return redirect(url_for("index"))

    creds = pickle.loads(session["credentials"])
    youtube = build("youtube", "v3", credentials=creds)

    if request.method == "POST":
        playlist_name = request.form.get("playlist_name")
        songs_text = request.form.get("songs")
        songs = [s.strip() for s in songs_text.split("\n") if s.strip()]

        # -----------------------------
        # Create playlist with retries
        # -----------------------------
        playlist_id = None
        for attempt in range(3):
            try:
                playlist_req = youtube.playlists().insert(
                    part="snippet,status",
                    body={
                        "snippet": {"title": playlist_name, "description": "Created via Flask App"},
                        "status": {"privacyStatus": "public"}
                    }
                ).execute()
                playlist_id = playlist_req["id"]
                break
            except HttpError as e:
                logger.warning(f"Attempt {attempt+1} failed to create playlist: {e}")
                time.sleep(2)
        if not playlist_id:
            return "Failed to create playlist after 3 attempts."

        # -----------------------------
        # Add songs to playlist
        # -----------------------------
        added = []
        for song in songs:
            video_id = None
            for attempt in range(3):
                try:
                    search_resp = youtube.search().list(q=song, part="id", type="video", maxResults=1).execute()
                    items = search_resp.get("items")
                    if items:
                        video_id = items[0]["id"]["videoId"]
                        youtube.playlistItems().insert(
                            part="snippet",
                            body={
                                "snippet": {
                                    "playlistId": playlist_id,
                                    "resourceId": {"kind": "youtube#video", "videoId": video_id}
                                }
                            }
                        ).execute()
                    break
                except HttpError as e:
                    logger.warning(f"Attempt {attempt+1} failed for song '{song}': {e}")
                    time.sleep(2)
            added.append((song, video_id))
            time.sleep(1)  # avoid hitting API limits

        return render_template("result.html", playlist_id=playlist_id, added=added)

    return render_template("playlist_form.html")


# -----------------------------
# Run App (Production Ready)
# -----------------------------
if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
