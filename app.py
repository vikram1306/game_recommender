from flask import Flask, render_template, request, redirect, url_for, session, jsonify
import sqlite3, random
from pathlib import Path
import pandas as pd
import numpy as np
import joblib
import scipy.sparse as sp

from werkzeug.security import generate_password_hash, check_password_hash
from plotly.offline import plot
import plotly.graph_objects as go

BASE = Path(__file__).resolve().parent
ART  = BASE / "artifacts"

# ── Dataset ──────────────────────────────────────────────────────────────────
csv = BASE / "games_meta.csv" if (BASE / "games_meta.csv").exists() else BASE / "merged_data.csv"
META = pd.read_csv(csv) if csv.exists() else pd.DataFrame()

for col in ["id","Title","Developer","Publisher","Release Date","Popular Tags",
            "Supported Languages","Game Description","Link"]:
    if col not in META.columns:
        META[col] = ""

META["id"] = pd.to_numeric(META["id"], errors="coerce").fillna(0).astype(int)
META["clean_title"] = (
    META["Title"].astype(str).str.lower()
    .str.replace("™","",regex=False).str.replace("®","",regex=False)
    .str.replace(r"[^a-z0-9 ]"," ",regex=True)
    .str.replace(r"\s+"," ",regex=True).str.strip()
)


SEARCH_ALIASES = {
    "gta": "grand theft auto",
    "gta 4": "grand theft auto iv",
    "gta iv": "grand theft auto iv",
    "gta 5": "grand theft auto v",
    "gta v": "grand theft auto v",
    "rdr2": "red dead redemption 2",
    "cod": "call of duty"
}

def normalize_query(q:str):
    q = " ".join(q.lower().strip().split())
    return SEARCH_ALIASES.get(q, q)

# ── ML Artifacts ─────────────────────────────────────────────────────────────
_ML_READY = False
tfidf = nn_model = tfidf_matrix = None

try:
    tfidf        = joblib.load(ART / "tfidf_vectorizer.joblib")
    nn_model     = joblib.load(ART / "nn_model.joblib")
    tfidf_matrix = sp.load_npz(ART / "tfidf_matrix.npz")
    _ML_READY    = True
    print("[ML] Artifacts loaded OK")
except Exception as e:
    print(f"[ML] Artifacts not found, falling back to tag-filter. ({e})")

def ml_recommend(gid: int, n: int = 10):
    """Return top-n similar game IDs using TF-IDF + KNN."""
    if not _ML_READY:
        return tag_recommend(gid, n)

    row = META[META["id"] == gid]
    if row.empty:
        return []

    idx = row.index[0]
    vec = tfidf_matrix[idx]
    dists, indices = nn_model.kneighbors(vec, n_neighbors=n + 1)
    sim_indices = [i for i in indices[0] if META.iloc[i]["id"] != gid][:n]

    results = []
    for i in sim_indices:
        r = META.iloc[i]
        results.append({
            "id": int(r["id"]), "Title": r["Title"],
            "Developer": r["Developer"], "Publisher": r["Publisher"],
            "Release Date": r["Release Date"], "Link": r["Link"],
            "Popular Tags": r["Popular Tags"],
            "similarity": round(float(1 - dists[0][list(indices[0]).index(i)]), 3)
        })
    return results

def tag_recommend(gid: int, n: int = 10):
    """Fallback: tag-overlap recommendation."""
    row = META[META["id"] == gid]
    if row.empty:
        return []
    tags = set(str(row.iloc[0]["Popular Tags"]).lower().replace(";",",").split(","))
    recs = []
    for _, r in META.iterrows():
        if int(r["id"]) == gid:
            continue
        rt   = set(str(r["Popular Tags"]).lower().replace(";",",").split(","))
        score = len(tags & rt)
        if score > 0:
            recs.append((score, r))
    recs.sort(key=lambda x: -x[0])
    return [{
        "id": int(r["id"]), "Title": r["Title"], "Developer": r["Developer"],
        "Publisher": r["Publisher"], "Release Date": r["Release Date"],
        "Link": r["Link"], "Popular Tags": r["Popular Tags"], "similarity": 0
    } for _, r in recs[:n]]

# ── Flask app ─────────────────────────────────────────────────────────────────
app = Flask(__name__, static_folder="static", template_folder="templates")
app.secret_key = "gr-secret-2025"
DB_PATH = BASE / "users.db"

def init_db():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE, email TEXT UNIQUE, password TEXT)""")
    conn.commit(); conn.close()

init_db()

# ── Auth routes ───────────────────────────────────────────────────────────────
@app.route("/")
def index():
    return redirect(url_for("discover") if "user" in session else url_for("login"))

@app.route("/login", methods=["GET","POST"])
def login():
    if request.method == "POST":
        ident = request.form.get("identifier","")
        pwd   = request.form.get("password","")
        conn  = sqlite3.connect(DB_PATH)
        row   = conn.execute(
            "SELECT username,password FROM users WHERE username=? OR email=?",
            (ident,ident)).fetchone()
        conn.close()
        if row and check_password_hash(row[1], pwd):
            session["user"] = row[0]
            return redirect(url_for("discover"))
        return render_template("login.html", error="Invalid credentials")
    return render_template("login.html")

@app.route("/register", methods=["GET","POST"])
def register():
    if request.method == "POST":
        u = request.form.get("username","")
        e = request.form.get("email","")
        p = request.form.get("password","")
        if len(p) < 6:
            return render_template("register.html", error="Password must be at least 6 characters")
        try:
            conn = sqlite3.connect(DB_PATH)
            conn.execute("INSERT INTO users (username,email,password) VALUES (?,?,?)",
                         (u, e, generate_password_hash(p)))
            conn.commit(); conn.close()
        except:
            return render_template("register.html", error="Username or email already taken")
        return redirect(url_for("login"))
    return render_template("register.html")

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))

@app.route("/discover")
def discover():
    if "user" not in session:
        return redirect(url_for("login"))
    return render_template("discover.html", ml_ready=_ML_READY)

# ── API: autocomplete ─────────────────────────────────────────────────────────
@app.route("/api/suggest")
def suggest():
    q = normalize_query(request.args.get("q",""))
    if not q:
        return jsonify([])
    qc   = " ".join(q.split())
    df   = META.copy()
    hits = pd.concat([
        df[df["clean_title"] == qc],
        df[df["clean_title"].str.startswith(qc)],
        df[df["clean_title"].str.contains(qc, regex=False)],
    ]).drop_duplicates().head(12)
    return jsonify([{"id": int(r["id"]), "Title": r["Title"]} for _, r in hits.iterrows()])

# ── API: search ───────────────────────────────────────────────────────────────
@app.route("/api/search")
def api_search():
    q = normalize_query(request.args.get("q",""))
    if not q:
        return jsonify({"error":"empty"}), 400
    qc = " ".join(q.split())
    df = META.copy()
    for mask in [df["clean_title"] == qc,
                 df["clean_title"].str.contains(qc, regex=False),
                 df["clean_title"].str.contains(qc.replace("grand theft auto v","grand theft auto"), regex=False)]:
        hit = df[mask]
        if not hit.empty:
            return jsonify({"id": int(hit.iloc[0]["id"])})
    for part in qc.split():
        hit = df[df["clean_title"].str.contains(part, regex=False)]
        if not hit.empty:
            return jsonify({"id": int(hit.iloc[0]["id"])})
    return jsonify({"error":"not found"}), 404

# ── API: game detail + ML recommendations ────────────────────────────────────
@app.route("/api/game/<int:gid>")
def api_game(gid):
    row = META[META["id"] == gid]
    if row.empty:
        return jsonify({"error":"not found"}), 404
    info = row.iloc[0].to_dict()
    info["recommendations"] = ml_recommend(gid)
    info["ml_powered"] = _ML_READY
    return jsonify(info)

# ── Insights page ─────────────────────────────────────────────────────────────
def neon_fig(fig, title):
    fig.update_layout(
        template="plotly_dark", height=380,
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font=dict(color="#eaf6ff", size=13),
        title=dict(text=title, x=0.5, font=dict(size=20, color="#00eaff")),
        margin=dict(l=40,r=40,t=80,b=40),
    )
    return fig

@app.route("/insights/<int:gid>")
def insights(gid):
    if "user" not in session:
        return redirect(url_for("login"))

    row = META[META["id"] == gid]
    if row.empty:
        return "Game not found", 404

    game = row.iloc[0].to_dict()
    recommendations = ml_recommend(gid, 6)

    tags = [t.strip() for t in str(game.get("Popular Tags", "")).replace(";", ",").split(",") if t.strip()]

    stats = {
        "total_games": len(META),
        "ml_enabled": _ML_READY,
        "recommendation_count": len(recommendations),
        "developer_games": int((META["Developer"] == game.get("Developer", "")).sum())
    }

    return render_template(
        "insights.html",
        game=game,
        recommendations=recommendations,
        tags=tags[:10],
        stats=stats
    )

if __name__ == "__main__":
    port = random.randint(3000, 8999)
    print(f"Running at http://127.0.0.1:{port}")
    app.run(debug=True, host="0.0.0.0", port=port)

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)