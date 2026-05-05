import os, json, sqlite3, re
from flask import Flask, render_template, request, redirect, session, jsonify
from dotenv import load_dotenv
from openai import OpenAI
import spotipy
from spotipy.oauth2 import SpotifyOAuth

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY")

client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

SPOTIFY_CLIENT_ID = os.getenv("SPOTIFY_CLIENT_ID")
SPOTIFY_CLIENT_SECRET = os.getenv("SPOTIFY_CLIENT_SECRET")
SPOTIFY_REDIRECT_URI = os.getenv("SPOTIFY_REDIRECT_URI")

# ---------- DB ----------
def db():
    return sqlite3.connect("database.db")

def init_db():
    conn = db()
    c = conn.cursor()

    c.execute("""CREATE TABLE IF NOT EXISTS history(
        id INTEGER PRIMARY KEY,
        mood TEXT,
        genre TEXT,
        result TEXT
    )""")

    c.execute("""CREATE TABLE IF NOT EXISTS favorites(
        id INTEGER PRIMARY KEY,
        name TEXT,
        artist TEXT,
        image TEXT,
        preview TEXT,
        url TEXT
    )""")

    conn.commit()
    conn.close()

init_db()

# ---------- AI ----------
def generate(mood, genre, platform):
    prompt = f"""
Return STRICT JSON:
{{
 "playlist": ["Artist - Song"],
 "transitions": "",
 "caption": "",
 "hashtags": ["#"],
 "tip": ""
}}
Mood:{mood}, Genre:{genre}
"""

    res = client.chat.completions.create(
        model="gpt-4o-mini",
        messages=[{"role":"user","content":prompt}]
    )

    return json.loads(res.choices[0].message.content)

# ---------- CLEAN ----------
def clean(song):
    return re.sub(r"\(.*?\)", "", song).strip()

def find_track(sp, song):
    result = sp.search(q=clean(song), type="track", limit=1)
    items = result["tracks"]["items"]

    if items:
        t = items[0]
        return {
            "name": t["name"],
            "artist": t["artists"][0]["name"],
            "image": t["album"]["images"][0]["url"] if t["album"]["images"] else "",
            "url": t["external_urls"]["spotify"],
            "preview": t["preview_url"],
            "uri": t["uri"]
        }

# ---------- ROUTES ----------
@app.route("/", methods=["GET","POST"])
def home():
    if request.method == "POST":
        mood = request.form["mood"]
        genre = request.form["genre"]
        platform = request.form["platform"]

        data = generate(mood, genre, platform)

        conn = db()
        conn.execute("INSERT INTO history (mood,genre,result) VALUES (?,?,?)",
                     (mood, genre, json.dumps(data)))
        conn.commit()
        conn.close()

        tracks = []
        playlist_url = None

        if "spotify_token" in session:
            sp = spotipy.Spotify(auth=session["spotify_token"]["access_token"])
            uris = []

            for s in data["playlist"]:
                t = find_track(sp, s)
                if t:
                    tracks.append(t)
                    uris.append(t["uri"])

            if uris:
                user = sp.current_user()["id"]
                pl = sp.user_playlist_create(user, "AI DJ Mix", public=True)
                sp.playlist_add_items(pl["id"], uris)
                playlist_url = pl["external_urls"]["spotify"]

        return render_template("result.html", data=data, tracks=tracks, playlist_url=playlist_url)

    return render_template("index.html")

# ---------- SPOTIFY ----------
@app.route("/spotify-login")
def spotify_login():
    sp_oauth = SpotifyOAuth(
        client_id=SPOTIFY_CLIENT_ID,
        client_secret=SPOTIFY_CLIENT_SECRET,
        redirect_uri=SPOTIFY_REDIRECT_URI,
        scope="playlist-modify-public"
    )
    return redirect(sp_oauth.get_authorize_url())

@app.route("/callback")
def callback():
    sp_oauth = SpotifyOAuth(
        client_id=SPOTIFY_CLIENT_ID,
        client_secret=SPOTIFY_CLIENT_SECRET,
        redirect_uri=SPOTIFY_REDIRECT_URI
    )
    code = request.args.get("code")
    token = sp_oauth.get_access_token(code)
    session["spotify_token"] = token
    return redirect("/")

# ---------- FAVORITES ----------
@app.route("/favorite", methods=["POST"])
def favorite():
    data = request.json
    conn = db()
    conn.execute("""INSERT INTO favorites(name,artist,image,preview,url)
                    VALUES (?,?,?,?,?)""",
                 (data["name"], data["artist"], data["image"], data["preview"], data["url"]))
    conn.commit()
    conn.close()
    return jsonify({"status":"saved"})

@app.route("/favorites")
def favorites():
    conn = db()
    favs = conn.execute("SELECT name,artist,image,preview,url FROM favorites").fetchall()
    conn.close()
    return render_template("favorites.html", favs=favs)

# ---------- HISTORY ----------
@app.route("/history")
def history():
    conn = db()
    h = conn.execute("SELECT * FROM history ORDER BY id DESC").fetchall()
    conn.close()
    return render_template("history.html", data=h)

# ---------- RUN ----------
if __name__ == "__main__":
    app.run(debug=True)
