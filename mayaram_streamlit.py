import streamlit as st
import sqlite3, re, time, io, os, base64
import datetime as dt
import bcrypt
import pdfplumber
from io import BytesIO
from PIL import Image

# OCR fallback
from pdf2image import convert_from_bytes
import pytesseract
from dateutil import parser as dateparse

try:
    TESSERACT_EXE = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
    POPPLER_BIN   = r"C:\Program Files\poppler-24.08.0\Library\bin"
    pytesseract.pytesseract.tesseract_cmd = TESSERACT_EXE
    os.environ["PATH"] = POPPLER_BIN + os.pathsep + os.environ.get("PATH", "")
except Exception:
    # Fallback for environments where Tesseract/Poppler paths are not set
    pass 

DB = "mayaram.db"
LOGO_PATH = "assets/mayaram_logo.png"   # keep your logo file here

# --------------------- Branding helpers ---------------------
def _img_bytes(path: str) -> bytes:
    with open(path, "rb") as f:
        return f.read()

def _img_b64(path: str) -> str:
    return base64.b64encode(_img_bytes(path)).decode("utf-8")

def _pil_to_bytes(img: Image.Image, fmt="PNG") -> bytes:
    buf = BytesIO()
    img.save(buf, format=fmt)
    return buf.getvalue()

def load_logo_for_page_icon(path: str) -> bytes:
    img = Image.open(path).convert("RGBA")
    img.thumbnail((256, 256))
    return _pil_to_bytes(img, fmt="PNG")

# --------------------- DB bootstrap ---------------------
con = sqlite3.connect(DB, check_same_thread=False)
cur = con.cursor()
cur.executescript("""
CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  username TEXT UNIQUE,
  aadhar TEXT UNIQUE,
  dob TEXT,
  pwd_hash BLOB,
  warns INTEGER DEFAULT 0,
  suspended INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS usage_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER,
  day TEXT,
  minutes INTEGER DEFAULT 0,
  UNIQUE(user_id, day)
);
CREATE TABLE IF NOT EXISTS messages (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  sender_id INTEGER,
  receiver_id INTEGER,
  body TEXT,
  created_at TEXT
);
/* --- NEW TABLES FOR SOCIAL FEATURES --- */
CREATE TABLE IF NOT EXISTS posts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER,
  image BLOB,                -- Store the image as a BLOB
  caption TEXT,
  created_at TEXT,
  FOREIGN KEY (user_id) REFERENCES users(id)
);
CREATE TABLE IF NOT EXISTS likes (
  post_id INTEGER,
  user_id INTEGER,
  PRIMARY KEY (post_id, user_id), -- Only one like per user per post
  FOREIGN KEY (post_id) REFERENCES posts(id),
  FOREIGN KEY (user_id) REFERENCES users(id)
);
CREATE TABLE IF NOT EXISTS comments (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  post_id INTEGER,
  user_id INTEGER,
  body TEXT,
  created_at TEXT,
  FOREIGN KEY (post_id) REFERENCES posts(id),
  FOREIGN KEY (user_id) REFERENCES users(id)
);
CREATE TABLE IF NOT EXISTS follows (
  follower_id INTEGER,
  followee_id INTEGER,
  PRIMARY KEY (follower_id, followee_id), -- Follower follows followee
  FOREIGN KEY (follower_id) REFERENCES users(id),
  FOREIGN KEY (followee_id) REFERENCES users(id)
);
/* ------------------------------------- */
""")
con.commit()

# --------------------- Config ---------------------------
DAILY_CAP_MIN = 360  # 6 hours
SEXUAL_REGEX = re.compile(
    r"\b(kiss|nude|sex|boobs?|dick|rape|send\s+pics|nangi|chud|lund|breast|chaddi|bra)\b",
    re.I
)

# --------------------- Toast ----------------------------
# (Toast function remains unchanged)
def show_center_toast(message: str, seconds: int = 20, icon: str = "⛔", key: str = "center_toast"):
    """
    Fancy, center-screen modal that dims the background and auto-closes after `seconds`.
    More vertical layout — taller, narrower card.
    Fade now happens only in the last second.
    """
    import time
    import streamlit as st
    now = time.time()

    # Debounce
    if "toasts" not in st.session_state:
        st.session_state.toasts = {}
    last = st.session_state.toasts.get(key, 0.0)
    if now - last < seconds:
        return
    st.session_state.toasts[key] = now

    uid = str(int(now * 1000))

    html = f"""
    <style>
      /* Backdrop */
      #modal-backdrop-{uid} {{
        position: fixed; inset: 0; z-index: 9998;
        background: rgba(0,0,0,0.65);
        backdrop-filter: blur(3px);
        -webkit-backdrop-filter: blur(3px);
        animation: fadein-{uid} 160ms ease-out forwards;
      }}

      /* Card */
      #modal-card-{uid} {{
        position: fixed; top: 50%; left: 50%; z-index: 9999;
        transform: translate(-50%, -50%) scale(0.96);
        width: min(420px, 90vw);              
        height: min(640px, 90vh);             
        background: rgba(20, 20, 22, 0.88);
        color: #fff;
        border-radius: 24px;
        padding: 40px 28px;                   
        text-align: center;
        box-shadow: 0 36px 120px rgba(0,0,0,.55);
        animation: pop-{uid} 180ms cubic-bezier(.2,.8,.2,1) forwards;
        overflow: hidden;
        display: flex;
        flex-direction: column;
        justify-content: center;
        align-items: center;
      }}

      /* Glow ring */
      #modal-card-{uid}::before {{
        content: "";
        position: absolute; inset: -2px;
        border-radius: 26px;
        background: conic-gradient(from 0deg, #ff4d4f, #ff7a45, #faad14, #73d13d, #40a9ff, #9254de, #ff4d4f);
        filter: blur(14px) opacity(.45);
        z-index: -1;
        animation: spin-{uid} 10s linear infinite;
      }}

      #modal-card-{uid} .icon {{
        font-size: 64px; line-height: 1;
        margin-bottom: 18px;
        animation: pulse-{uid} 1.4s ease-in-out infinite;
      }}

      #modal-card-{uid} .msg {{
        font-size: 22px; line-height: 1.6;
        margin-bottom: 16px;
        max-width: 340px;
      }}

      #modal-card-{uid} .sub {{
        font-size: 14px;
        opacity: .78;
        margin-top: 14px;
      }}

      #modal-card-{uid} .close-btn {{
        margin-top: 24px;
        display: inline-block;
        padding: 10px 20px;
        border-radius: 999px;
        background: #1f1f22;
        color: #fff;
        border: 1px solid rgba(255,255,255,.08);
        cursor: pointer;
        user-select: none;
      }}
      #modal-card-{uid} .close-btn:hover {{ background:#26262a; }}

      @keyframes pop-{uid} {{
        to {{ transform: translate(-50%, -50%) scale(1); }}
      }}
      @keyframes fadein-{uid} {{
        from {{ opacity: 0; }} to {{ opacity: 1; }}
      }}
      @keyframes spin-{uid} {{
        to {{ transform: rotate(360deg); }}
      }}
      @keyframes pulse-{uid} {{
        0%,100% {{ transform: scale(1); opacity: 1; }}
        50%     {{ transform: scale(1.06); opacity: .95; }}
      }}

      /* Fixed fade timing */
      @keyframes vanish-{uid} {{
        0%, 95% {{ opacity: 1; visibility: visible; pointer-events: auto; }}
        100%    {{ opacity: 0; visibility: hidden; pointer-events: none; }}
      }}

      #modal-card-{uid} {{
        animation: pop-{uid} 180ms ease-out forwards,
                   vanish-{uid} 1s ease-in forwards;
        animation-delay: 0s, {seconds - 1}s;
      }}

      #modal-backdrop-{uid} {{
        animation: fadein-{uid} 160ms ease-out forwards,
                   vanish-{uid} 1s ease-in forwards;
        animation-delay: 0s, {seconds - 1}s;
      }}
    </style>

    <div id="modal-backdrop-{uid}"></div>
    <div id="modal-card-{uid}">
      <div class="icon">{icon}</div>
      <div class="msg">
        {message}<br>
        <span style="opacity:.85;">🚷 Access blocked <br> You must be 16+ to use MAYARAM 🔐</span>
      </div>
      <div class="sub">Auto closing in <span id="cd-{uid}">{seconds}</span>s • Stay disciplined, legend 💪</div>
    </div>

    <script>
      (function() {{
        const id = "{uid}";
        const back = document.getElementById("modal-backdrop-" + id);
        const card = document.getElementById("modal-card-" + id);
        const btn  = document.getElementById("close-" + id);
        const cd   = document.getElementById("cd-" + id);

        function remove() {{
          try {{
            card && card.remove();
            back && back.remove();
          }} catch(e) {{}}
        }}

        btn && btn.addEventListener("click", remove);

        let left = {seconds};
        const tick = setInterval(() => {{
          left -= 1;
          if (cd) cd.textContent = Math.max(0, left);
          if (left <= 0) {{
            clearInterval(tick);
            remove();
          }}
        }}, 1000);

        setTimeout(remove, {int(seconds*1000)+500});
      }})();
    </script>
    """
    st.markdown(html, unsafe_allow_html=True)


# --------------------- Extraction helpers ----------------
# (All existing helper functions like normalize_date, extract_dob_from_text, etc. remain here)
def normalize_date(s: str) -> str | None:
    if not s: return None
    s = s.strip()
    m = re.match(r"^([0-3]?\d)[-/]([01]?\d)[-/]([12]\d{3})$", s)
    if m:
        d, mth, y = map(int, m.groups())
        try: return dt.date(y, mth, d).isoformat()
        except Exception: return None
    m = re.match(r"^([12]\d{3})[-/]([01]?\d)[-/]([0-3]?\d)$", s)
    if m:
        y, mth, d = map(int, m.groups())
        try: return dt.date(y, mth, d).isoformat()
        except Exception: return None
    try:
        parsed = dateparse.parse(s, dayfirst=True, fuzzy=True)
        return parsed.date().isoformat()
    except Exception:
        return None

DOB_MARKER_RE = re.compile(
    r"(?:D\.?O\.?B|DOB|DoB|Date\s*of\s*Birth)\s*[:\-]?\s*"
    r"([0-3]?\d[-/][01]?\d[-/][12]\d{3}|[12]\d{3}[-/][01]?\d[-/][0-3]?\d)",
    re.I,
)
ANY_DATE_RE = re.compile(r"([0-3]?\d[-/][01]?\d[-/][12]\d{3}|[12]\d{3}[-/][01]?\d[-/][0-3]?\d)")

def extract_dob_from_text(text: str) -> str | None:
    if not text: return None
    for raw in DOB_MARKER_RE.findall(text):
        norm = normalize_date(raw)
        if norm: return norm
    for raw in ANY_DATE_RE.findall(text):
        norm = normalize_date(raw)
        if norm: return norm
    return None

def try_pdf_text(pdf_bytes: bytes) -> str:
    try:
        with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
            chunks = []
            for page in pdf.pages:
                t = page.extract_text() or ""
                if t: chunks.append(t)
            return "\n".join(chunks)
    except Exception:
        return ""

def try_ocr_text(pdf_bytes: bytes) -> str:
    try:
        pytesseract.get_tesseract_version()
    except Exception:
        return ""
    try:
        images = convert_from_bytes(pdf_bytes, dpi=300)
    except Exception:
        return ""
    all_txt = []
    for img in images[:3]:
        try:
            txt = pytesseract.image_to_string(img, lang="eng")
            if txt: all_txt.append(txt)
        except Exception:
            pass
    return "\n".join(all_txt)

def extract_dob_from_pdf(file_bytes: bytes) -> str | None:
    with st.spinner("Reading DOB from Aadhaar…"):
        text = try_pdf_text(file_bytes)
        dob = extract_dob_from_text(text)
        if dob: return dob
        ocr_txt = try_ocr_text(file_bytes)
        if not ocr_txt:
            st.warning("Could not auto-read DOB from PDF. Upload a text-based Aadhaar PDF or enable OCR (Tesseract + Poppler).")
            return None
        dob = extract_dob_from_text(ocr_txt)
        if not dob:
            st.warning("OCR ran, but a DOB pattern was not found. Try a clearer scan or a text-based PDF.")
        return dob

def age_from_dob(dob: str) -> int:
    try:
        y, m, d = map(int, dob.split("-"))
        b = dt.date(y, m, d); t = dt.date.today()
        return t.year - b.year - ((t.month, t.day) < (b.month, b.day))
    except Exception:
        return 0

def get_user_by_username(u: str):
    row = cur.execute(
        "SELECT id,username,aadhar,dob,pwd_hash,warns,suspended FROM users WHERE username=?",
        (u,)
    ).fetchone()
    return row

def get_user_by_id(uid: int):
    row = cur.execute(
        "SELECT id,username,aadhar,dob,pwd_hash,warns,suspended FROM users WHERE id=?",
        (uid,)
    ).fetchone()
    return row

def ensure_usage_row(uid: int):
    day = dt.date.today().isoformat()
    row = cur.execute("SELECT minutes FROM usage_log WHERE user_id=? AND day=?", (uid, day)).fetchone()
    if not row:
        cur.execute("INSERT OR IGNORE INTO usage_log(user_id, day, minutes) VALUES(?,?,0)", (uid, day))
        con.commit()

def get_minutes_today(uid: int) -> int:
    ensure_usage_row(uid)
    day = dt.date.today().isoformat()
    row = cur.execute("SELECT minutes FROM usage_log WHERE user_id=? AND day=?", (uid, day)).fetchone()
    return row[0] if row else 0

def add_usage_minute(uid: int, mins: int = 1):
    ensure_usage_row(uid)
    day = dt.date.today().isoformat()
    cur.execute("UPDATE usage_log SET minutes = minutes + ? WHERE user_id=? AND day=?", (mins, uid, day))
    con.commit()

def send_message(sender_id: int, receiver_id: int, body: str):
    cur.execute(
        "INSERT INTO messages(sender_id, receiver_id, body, created_at) VALUES(?,?,?,?)",
        (sender_id, receiver_id, body, dt.datetime.utcnow().isoformat())
    )
    con.commit()

def load_thread(a: int, b: int):
    rows = cur.execute("""
        SELECT sender_id, receiver_id, body, created_at
        FROM messages
        WHERE (sender_id=? AND receiver_id=?) OR (sender_id=? AND receiver_id=?)
        ORDER BY id ASC
    """, (a, b, b, a)).fetchall()
    return rows

def inc_warn_and_maybe_suspend(uid: int) -> int:
    cur.execute("UPDATE users SET warns = warns + 1 WHERE id=?", (uid,))
    con.commit()
    warns = cur.execute("SELECT warns FROM users WHERE id=?", (uid,)).fetchone()[0]
    if warns >= 3:
        cur.execute("UPDATE users SET suspended = 1 WHERE id=?", (uid,))
        con.commit()
    return warns


# --------------------- Social helpers (NEW) --------------------

def upload_post(user_id: int, image_bytes: bytes, caption: str):
    cur.execute(
        "INSERT INTO posts(user_id, image, caption, created_at) VALUES(?,?,?,?)",
        (user_id, image_bytes, caption, dt.datetime.utcnow().isoformat())
    )
    con.commit()

def get_posts(viewer_id: int):
    # Fetch posts along with the username, like count, and whether the viewer has liked it
    rows = cur.execute("""
        SELECT 
            p.id, p.user_id, u.username, p.image, p.caption, p.created_at,
            (SELECT COUNT(*) FROM likes WHERE post_id = p.id) AS like_count,
            EXISTS(SELECT 1 FROM likes WHERE post_id = p.id AND user_id = ?) AS is_liked
        FROM posts p
        JOIN users u ON u.id = p.user_id
        ORDER BY p.created_at DESC
    """, (viewer_id,)).fetchall()
    
    # Fetch comments for all posts efficiently (optional for simple demo, but better practice)
    post_ids = [r[0] for r in rows]
    comments_map = {pid: [] for pid in post_ids}
    if post_ids:
        # Note: Using IN with question marks is safer than f-strings for SQL
        comment_rows = cur.execute(f"""
            SELECT c.post_id, u.username, c.body, c.created_at
            FROM comments c
            JOIN users u ON u.id = c.user_id
            WHERE c.post_id IN ({','.join(['?']*len(post_ids))})
            ORDER BY c.created_at ASC
        """, post_ids).fetchall()
        for pid, uname, body, ts in comment_rows:
            comments_map[pid].append((uname, body, ts))
            
    # Combine posts and comments
    full_posts = []
    for row in rows:
        post_id = row[0]
        # Tuple: (id, user_id, username, image_blob, caption, created_at, like_count, is_liked, comments_list)
        full_posts.append(row + (comments_map[post_id],))

    return full_posts

def toggle_like(post_id: int, user_id: int):
    row = cur.execute("SELECT 1 FROM likes WHERE post_id=? AND user_id=?", (post_id, user_id)).fetchone()
    if row:
        cur.execute("DELETE FROM likes WHERE post_id=? AND user_id=?", (post_id, user_id))
    else:
        cur.execute("INSERT INTO likes(post_id, user_id) VALUES(?,?)", (post_id, user_id))
    con.commit()

def add_comment(post_id: int, user_id: int, body: str):
    cur.execute(
        "INSERT INTO comments(post_id, user_id, body, created_at) VALUES(?,?,?,?)",
        (post_id, user_id, body, dt.datetime.utcnow().isoformat())
    )
    con.commit()

def search_users(query: str, my_id: int):
    # Search for usernames that start with the query, excluding self
    # Also join with 'follows' table to check if I am following them
    rows = cur.execute("""
        SELECT 
            u.id, u.username,
            EXISTS(SELECT 1 FROM follows WHERE follower_id = ? AND followee_id = u.id) AS is_following
        FROM users u
        WHERE u.username LIKE ? AND u.id != ?
        LIMIT 10
    """, (my_id, query + '%', my_id)).fetchall()
    # returns: [(id, username, is_following_bool), ...]
    return rows

def toggle_follow(follower_id: int, followee_id: int):
    row = cur.execute("SELECT 1 FROM follows WHERE follower_id=? AND followee_id=?", (follower_id, followee_id)).fetchone()
    if row:
        cur.execute("DELETE FROM follows WHERE follower_id=? AND followee_id=?", (follower_id, followee_id))
        return False # Now unfollowed
    else:
        cur.execute("INSERT OR IGNORE INTO follows(follower_id, followee_id) VALUES(?,?)", (follower_id, followee_id))
        return True # Now followed

# --------------------- Session --------------------------
if "uid" not in st.session_state:
    st.session_state.uid = None
if "last_tick" not in st.session_state:
    st.session_state.last_tick = 0

# --------------------- Page config ----------------------
st.set_page_config(
    page_title="MAYARAM (Python MVP)",
    page_icon=load_logo_for_page_icon(LOGO_PATH),
    layout="centered"
)

logo_b64 = _img_b64(LOGO_PATH)

# --------------------- Global styles + animated BG ------
st.markdown(f"""
<style>
  :root {{
    --glowA: rgba(81,64,255,0.12);
    --glowB: rgba(255,165,0,0.10);
  }}

  html, body, [data-testid="stAppViewContainer"] {{
    background: #0b0c10;
  }}

  /* Animated glow fields */
  [data-testid="stAppViewContainer"]::before,
  [data-testid="stAppViewContainer"]::after {{
    content:"";
    position: fixed; inset: -20%;
    pointer-events: none; z-index: -1;
    background:
      radial-gradient(1200px 800px at 18% -8%, var(--glowA), transparent 55%),
      radial-gradient(1000px 700px at 110% 12%, var(--glowB), transparent 55%);
    animation: bg-pan 16s linear infinite;
    opacity: 1;
  }}
  @keyframes bg-pan {{
    0%   {{ transform: translate3d(0, 0, 0); }}
    50%  {{ transform: translate3d(-2%, 1.2%, 0); }}
    100% {{ transform: translate3d(0, 0, 0); }}
  }}

  [data-testid="stHeader"] {{ background: transparent; }}

  .main .block-container {{
      max-width: 1080px;
      margin-left: auto !important;
      margin-right: auto !important;
      padding-left: 1.25rem; padding-right: 1.25rem;
      padding-top: .25rem;
  }}

  /* Sidebar */
  section[data-testid="stSidebar"] {{
      width: 170px !important; min-width: 170px !important;
      background: linear-gradient(180deg, rgba(255,255,255,0.02), rgba(255,255,255,0.00));
      border-right: 1px solid rgba(255,255,255,0.06);
  }}
  .sidebar-badge {{ display:flex; align-items:center; gap:8px; padding:8px 6px 14px 6px;
                    border-bottom:1px solid rgba(255,255,255,0.06); margin-bottom:8px; }}
  .sidebar-badge img {{ width:22px; height:22px; border-radius:6px; }}
  .sidebar-badge span {{ font-weight:700; letter-spacing:.3px; font-size:12.5px; color:#f0f0f0; }}

  /* Hero (no box) */
  .hero-plain {{ text-align:center; margin-top:-8px; }}
  .hero-logo {{ width: clamp(280px, 34vw, 360px); height:auto; border-radius:22px;
                box-shadow: 0 12px 48px rgba(255,180,50,0.18); }}
  .brand-title {{
      margin: 14px 0 6px 0; font-weight: 900; font-size: clamp(34px, 5.5vw, 50px); line-height:1.02;
      letter-spacing: .5px;
      background: linear-gradient(90deg, #90a4ff 0%, #b388ff 30%, #ffca7a 60%, #ffd166 100%);
      -webkit-background-clip: text; background-clip: text; color: transparent;
      text-shadow: 0 0 20px rgba(255, 213, 120, 0.10);
  }}
  .brand-sub {{ color:#d9dde6; opacity:.88; font-size:15px; margin-bottom:6px; }}
  .om-glyph {{
      display:inline-block; font-size:18px; padding:6px 12px;
      border-radius:999px; background:rgba(255,255,255,0.06);
      border:1px solid rgba(255,255,255,0.10); color:#ffda7a; letter-spacing:.4px;
  }}

  /* STYLE THE RIGHT COLUMN'S FIRST VERTICAL BLOCK AS THE CARD */
  /* This avoids inserting an empty wrapper div */
  [data-testid="column"]:nth-of-type(2) > div:first-child .stVerticalBlock:first-child {{
      border: 1px solid rgba(255,255,255,0.08);
      background: rgba(20,20,22,0.55);
      backdrop-filter: blur(8px);
      border-radius: 18px;
      padding: 18px 20px 18px 20px;
      box-shadow: 0 18px 60px rgba(0,0,0,0.35);
  }}

  /* Tighten header spacing inside the card */
  [data-testid="column"]:nth-of-type(2) h2 {{
      margin-top: 4px !important;
  }}

  /* Just in case some unlabeled widget appears, nuke it */
  [data-testid="column"]:nth-of-type(2) input[aria-label=""],
  [data-testid="column"]:nth-of-type(2) [role="textbox"][aria-label=""] {{
      display: none !important;
  }}
                        
</style>
            
<div class="sidebar-badge">
  <img src="data:image/png;base64,{logo_b64}" />
  <span>MAYARAM</span>
</div>
""", unsafe_allow_html=True)

# --------------------- Auth UI --------------------------
def signup_ui():
    st.subheader("Create account")
    username = st.text_input("Username   (public)", placeholder="eg. XYZ")
    pdf_file = st.file_uploader("Upload Aadhaar Card PDF", type=["pdf"])
    pwd1     = st.text_input("Password", type="password")
    pwd2     = st.text_input("Confirm password", type="password")

    if st.button("Sign up"):
        if not username or not pdf_file or not pwd1:
            st.error("All fields required (username, Aadhaar PDF, password).")
            return
        if pwd1 != pwd2:
            st.error("Passwords do not match.")
            return

        file_bytes = pdf_file.read()
        dob = extract_dob_from_pdf(file_bytes)
        if not dob:
            return

        user_age = age_from_dob(dob)
        if user_age < 16:
            show_center_toast("You are UNDERAGE!", icon="⛔")
            return

        if get_user_by_username(username.strip()):
            st.error("Username already taken.")
            return

        salt = bcrypt.gensalt()
        h = bcrypt.hashpw(pwd1.encode(), salt)
        try:
            cur.execute(
                "INSERT INTO users(username, aadhar, dob, pwd_hash) VALUES(?,?,?,?)",
                (username.strip(), None, dob, h)
            )
            con.commit()
            st.success(f"Account created. DOB={dob} | Age={user_age}. Please login.")
        except sqlite3.IntegrityError:
            st.error("Username already exists.")

def login_ui():
    st.subheader("Login")
    username = st.text_input("Username")
    pwd      = st.text_input("Password", type="password")
    if st.button("Login"):
        row = get_user_by_username(username.strip())
        if not row:
            st.error("Invalid username or password")
            return
        uid, uname, _, dob, pwd_hash, warns, suspended = row
        if suspended:
            st.error("Account suspended due to repeated sexual content violations.")
            return
        if not bcrypt.checkpw(pwd.encode(), pwd_hash):
            st.error("Invalid username or password")
            return
        st.session_state.uid = uid
        st.rerun()

# --------------------- Usage cap tick -------------------
def tick_usage():
    uid = st.session_state.uid
    if not uid: return
    minutes = get_minutes_today(uid)
    if minutes >= DAILY_CAP_MIN: return
    now = int(time.time() // 60)
    if st.session_state.last_tick != now:
        add_usage_minute(uid, 1)
        st.session_state.last_tick = now

# --------------------- App UI (after login) -------------
def app_ui():
    uid = st.session_state.uid
    me = get_user_by_id(uid)
    _, uname, _, dob, _, warns, suspended = me

    if suspended:
        st.error("Your account is suspended. Logout to exit.")
        if st.button("Logout"):
            st.session_state.uid = None
            st.rerun()
        st.stop()

    minutes = get_minutes_today(uid)
    st.info(f"⏱️ Usage today: **{minutes} / {DAILY_CAP_MIN} min**")
    if minutes >= DAILY_CAP_MIN:
        show_center_toast("You've reached your 6-hour daily limit. Come back tomorrow 🙏", icon="⏳")
        st.error("Daily limit reached.")
        if st.button("Logout"):
            st.session_state.uid = None
            st.rerun()
        st.stop()

    try:
        st.autorefresh(interval=60_000, key="usage_pulse")
    except Exception:
        pass
    tick_usage()

    # --- UPDATED TABS ---
    tabs = st.tabs(["👤 Profile", "📸 Feed", "🔍 Search Users", "💬 Chat (2-user demo)", "⚠️ Policy"])
    
    with tabs[0]:
        st.subheader(f"Welcome, {uname}")
        st.write(f"**DOB:** {dob}  |  **Age:** {age_from_dob(dob)}")
        st.write(f"**Warnings:** {warns} / 3")
        if warns >= 1:
            st.warning("Avoid sexual/grooming content in chat/captions/comments. 3 strikes ⇒ auto-suspend.")
        if st.button("Logout"):
            st.session_state.uid = None
            st.rerun()

    with tabs[1]:
        st.subheader("Image Feed 🖼️")
        
        # --- Image Upload Form ---
        with st.expander("Share a Post"):
            img_file = st.file_uploader("Upload Image (JPG/PNG)", type=["jpg", "jpeg", "png"])
            caption = st.text_input("Caption (sexual content blocked)", key="post_caption_input")
            if st.button("Post"):
                if not img_file:
                    st.error("Please upload an image.")
                elif SEXUAL_REGEX.search(caption or ""):
                    new_warns = inc_warn_and_maybe_suspend(uid)
                    if new_warns >= 3:
                        st.error("Sexual content detected. **Account suspended (3 strikes).**")
                    st.toast(f"Sexual content blocked. Warning {new_warns}/3.", icon="⚠️")
                else:
                    img_bytes = img_file.read()
                    upload_post(uid, img_bytes, caption.strip())
                    st.success("Image posted! Refreshing feed...")
                    time.sleep(1) # Give DB time to commit
                    st.rerun()

        st.markdown("---")
        
        # --- Feed Display ---
        posts = get_posts(uid)
        if not posts:
             st.info("No posts yet. Be the first to share!")
             
        for post_id, p_uid, p_uname, img_blob, caption, ts, likes, is_liked, comments in posts:
            st.markdown(f"**{p_uname}**")
            
            # Display Image
            try:
                img = Image.open(BytesIO(img_blob))
                st.image(img, caption=caption, use_column_width="always")
            except Exception:
                st.error("Could not display image.")
            
            ts_readable = dt.datetime.fromisoformat(ts).strftime("%Y-%m-%d %H:%M")
            
            col_l, col_c = st.columns([1, 6])
            with col_l:
                like_key = f"like_{post_id}"
                like_icon = "❤️" if is_liked else "🤍"
                # Like button handler
                if st.button(f"{like_icon} {likes}", key=like_key):
                    toggle_like(post_id, uid)
                    st.rerun()
            with col_c:
                st.caption(ts_readable)
            
            st.markdown("##### Comments")
            for c_uname, c_body, c_ts in comments:
                st.markdown(f"**{c_uname}**: {c_body}")
                
            comment_key = f"comment_input_{post_id}"
            new_comment = st.text_input("Add a comment:", key=comment_key)
            if st.button("Submit Comment", key=f"submit_{post_id}"):
                if new_comment and not SEXUAL_REGEX.search(new_comment or ""):
                    add_comment(post_id, uid, new_comment.strip())
                    st.rerun()
                elif SEXUAL_REGEX.search(new_comment or ""):
                    new_warns = inc_warn_and_maybe_suspend(uid)
                    st.toast(f"Sexual content blocked. Warning {new_warns}/3.", icon="⚠️")
            
            st.markdown("---")

    with tabs[2]:
        st.subheader("Search Users 🔍")
        search_query = st.text_input("Enter username (starts with):", key="user_search")
        
        if search_query:
            # --- Searching Users ---
            results = search_users(search_query.strip(), uid)
            
            if not results:
                st.info(f"No users found matching '{search_query}'.")
            else:
                st.markdown("##### Results")
                for target_id, target_uname, is_following in results:
                    col1, col2 = st.columns([3, 1])
                    with col1:
                        st.markdown(f"**{target_uname}**")
                    with col2:
                        follow_label = "Unfollow" if is_following else "Follow"
                        # --- Following Other Users ---
                        if st.button(follow_label, key=f"follow_{target_id}"):
                            toggle_follow(uid, target_id)
                            st.rerun()
        else:
            st.info("Start typing a username to search (e.g., 'a' shows all users starting with 'a').")

    with tabs[3]:
        st.caption("Demo scope: pick exactly one other registered user to chat with.")
        rows = cur.execute("SELECT id,username FROM users WHERE id != ?", (uid,)).fetchall()
        if not rows:
            st.info("No other users yet. Create one more account from the sign-up page (open another tab).")
        else:
            target_label = st.selectbox("Chat with user:", [f"{r[1]} (#{r[0]})" for r in rows])
            target_id = int(target_label.split("#")[-1][:-1]) if target_label else None

            if target_id:
                thread = load_thread(uid, target_id)
                st.write("---")
                for s, rcv, body, ts in thread:
                    who = "You" if s == uid else "Them"
                    st.write(f"**{who}**: {body}")
                    st.caption(dt.datetime.fromisoformat(ts).strftime("%Y-%m-%d %H:%M:%S"))
                st.write("---")

                msg = st.text_input("Type message (sexual content blocked):", key="compose")
                if st.button("Send"):
                    if SEXUAL_REGEX.search(msg or ""):
                        new_warns = inc_warn_and_maybe_suspend(uid)
                        if new_warns >= 3:
                            show_center_toast("Account suspended (3 strikes).", icon="🛑")
                            st.error("Sexual content detected. **Account suspended (3 strikes).**")
                            st.rerun()
                        else:
                            st.toast(f"Sexual content blocked. Warning {new_warns}/3.", icon="⚠️")
                    else:
                        send_message(uid, target_id, (msg or "").strip())
                        st.success("Sent.")
                        st.rerun()

    with tabs[4]:
        st.markdown("""
- **Age gate**: Upload **Aadhaar PDF** → we parse **DOB**. If **age < 16**, centered popup blocks usage.
- **Sexual/grooming content**: Regex filter in chat, posts, and comments; **3 warnings ⇒ auto-suspend**.
- **Wellbeing cap**: **6 hours/day**. After that, app is locked until the next day.
- **Image Sharing**: Full feed with like and comment options.
- **User Search & Follow**: Allows searching for and following other logged-in users.
- **Storage**: Local SQLite for demo only.
        """)


# --------------------- Router ---------------------------

st.sidebar.markdown(f"""
<div class="sidebar-badge">
  <img src="data:image/png;base64,{logo_b64}" />
  <span>MAYARAM</span>
</div>
""", unsafe_allow_html=True)

if "uid" not in st.session_state:
    st.session_state.uid = None

if st.session_state.uid:
    st.sidebar.success("Logged in")
    app_ui()
else:
    choice = st.sidebar.radio("Select", ["Login", "Sign up"])

    # 2-column layout: Logo left, Auth right
    col_left, col_right = st.columns([1, 1])

    with col_left:
        st.markdown(f"""
        <div class="hero-plain">
          <img class="hero-logo" src="data:image/png;base64,{logo_b64}" alt="MAYARAM Logo"/>
          <div class="brand-title">MAYARAM</div>
          <div class="brand-sub">FROM ILLUSION TO REALITY</div>
        </div>
        """, unsafe_allow_html=True)

    with col_right:
        # No wrapper div here. The CSS styles the column's first block as the card.
        if choice == "Sign up":
            signup_ui()
        else:
            login_ui()