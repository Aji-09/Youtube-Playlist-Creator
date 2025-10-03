from flask import Flask, redirect, url_for, session, request, render_template
import pickle
from google_auth_oauthlib.flow import Flow
from googleapiclient.discovery import build
import time  # for delay

app = Flask(__name__)
app.secret_key = "YOUR_SECRET_KEY"

SCOPES = ["https://www.googleapis.com/auth/youtube"]
CLIENT_SECRETS_FILE = "client_secret.json"

@app.route("/")
def index():
    return render_template("index.html")

@app.route("/authorize")
def authorize():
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

@app.route("/oauth2callback")
def oauth2callback():
    state = session["state"]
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

        # Create playlist
        try:
            playlist_req = youtube.playlists().insert(
                part="snippet,status",
                body={
                    "snippet": {"title": playlist_name, "description": "Created via Flask App"},
                    "status": {"privacyStatus": "public"}
                }
            ).execute()
        except Exception as e:
            return f"Failed to create playlist: {e}"

        playlist_id = playlist_req["id"]
        added = []

        for song in songs:
            try:
                # Search for the song
                search_resp = youtube.search().list(q=song, part="id", type="video", maxResults=1).execute()
                items = search_resp.get("items")
                if items:
                    video_id = items[0]["id"]["videoId"]
                    # Add video to playlist
                    try:
                        youtube.playlistItems().insert(
                            part="snippet",
                            body={
                                "snippet": {
                                    "playlistId": playlist_id,
                                    "resourceId": {"kind": "youtube#video", "videoId": video_id}
                                }
                            }
                        ).execute()
                        added.append((song, video_id))
                    except Exception as e2:
                        print(f"Failed to add video '{song}': {e2}")
                        added.append((song, None))
                else:
                    added.append((song, None))
            except Exception as e:
                print(f"Search failed for '{song}': {e}")
                added.append((song, None))

            time.sleep(1)  # small delay to prevent API overload

        return render_template("result.html", playlist_id=playlist_id, added=added)

    return render_template("playlist_form.html")


if __name__ == "__main__":
    app.run(debug=True)
