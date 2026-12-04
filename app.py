from flask import Flask, render_template, request, redirect, send_from_directory, session, url_for
from urllib.parse import quote
import cloudinary
import cloudinary.uploader
import pymysql
import pymysql.cursors
import os
import time
import random
import string
import json
from functools import wraps
from dotenv import load_dotenv
from datetime import datetime, timedelta
import calendar

load_dotenv()

app = Flask(__name__)



# --- sitemap.xml route (imhotep-auto) ---
@app.route("/sitemap.xml")
def _imhotep_sitemap_xml():
    from flask import Response
    base = "https://caseyscleaning.net"
    pages = [
        ("/", "1.0", "weekly"),
        ("/quote", "0.8", "monthly"),
        ("/jobs", "0.5", "monthly"),
    ]
    items = ""
    for path, priority, changefreq in pages:
        items += (
            "  <url>\n"
            f"    <loc>{base}{path}</loc>\n"
            f"    <changefreq>{changefreq}</changefreq>\n"
            f"    <priority>{priority}</priority>\n"
            "  </url>\n"
        )
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + items +
        "</urlset>\n"
    )
    return Response(xml, mimetype="application/xml")
# --- end sitemap.xml route ---

# --- GSC verification route (googlee3774b91017e73e8) ---
@app.route("/googlee3774b91017e73e8.html")
def _gsc_verify_googlee3774b91017e73e8():
    return "google-site-verification: googlee3774b91017e73e8.html"
# --- end GSC verification route ---

# Secret key for sessions
app.secret_key = os.environ.get('SECRET_KEY', 'dev-secret-change-me')
app.config['SESSION_COOKIE_SECURE'] = True
app.config['SESSION_COOKIE_HTTPONLY'] = True
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
app.config['PERMANENT_SESSION_LIFETIME'] = 28800  # 8 hours  SESSION_HARDENING_V1

# Cloudinary config
cloudinary.config(
    cloud_name=os.environ.get('CLOUDINARY_CLOUD_NAME'),
    api_key=os.environ.get('CLOUDINARY_API_KEY'),
    api_secret=os.environ.get('CLOUDINARY_API_SECRET')
)

# Admin password
ADMIN_PASSWORD = os.environ.get('ADMIN_PASSWORD', 'changeme')

# Upload folder
UPLOAD_FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'uploads')
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

# MySQL connection string from Railway
MYSQL_URL = os.environ.get('MYSQL_URL', '')


def get_db():
    """Connect to MySQL using the Railway URL."""
    # Parse mysql://user:password@host:port/dbname
    url = MYSQL_URL
    url = url.replace('mysql://', '')
    user_pass, rest = url.split('@')
    user, password = user_pass.split(':', 1)
    host_port, dbname = rest.split('/', 1)
    if ':' in host_port:
        host, port = host_port.split(':')
        port = int(port)
    else:
        host = host_port
        port = 3306

    conn = pymysql.connect(
        host=host,
        port=port,
        user=user,
        password=password,
        database=dbname,
        cursorclass=pymysql.cursors.DictCursor,
        charset='utf8mb4',
        autocommit=False
    )
    return conn


def init_db():
    """Create tables if they don't exist."""
    conn = get_db()
    cursor = conn.cursor()

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS jobs (
            id INT AUTO_INCREMENT PRIMARY KEY,
            title VARCHAR(255) NOT NULL,
            description TEXT,
            pay VARCHAR(100),
            location VARCHAR(255),
            posted_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS candidates (
            id INT AUTO_INCREMENT PRIMARY KEY,
            first_name VARCHAR(100) NOT NULL,
            last_name VARCHAR(100) NOT NULL,
            email VARCHAR(255) NOT NULL,
            phone VARCHAR(50),
            resume_filename VARCHAR(255),
            applied_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            job_id INT,
            license_filename VARCHAR(255),
            ok_toilets VARCHAR(10),
            ok_kneel VARCHAR(10),
            ok_adult VARCHAR(10),
            ok_background VARCHAR(10),
            ok_teamwork VARCHAR(10),
            ok_parttime VARCHAR(10),
            tech_level INT,
            has_transportation VARCHAR(10),
            has_supplies VARCHAR(10),
            score INT,
            flagged INT DEFAULT 0,
            hired INT DEFAULT 0,
            FOREIGN KEY (job_id) REFERENCES jobs(id)
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS training_modules (
            id INT AUTO_INCREMENT PRIMARY KEY,
            title VARCHAR(255) NOT NULL,
            description TEXT,
            video_url VARCHAR(500),
            content TEXT,
            required INT DEFAULT 1,
            created_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS quiz_questions (
            id INT AUTO_INCREMENT PRIMARY KEY,
            module_id INT NOT NULL,
            question TEXT NOT NULL,
            option_a TEXT NOT NULL,
            option_b TEXT NOT NULL,
            option_c TEXT,
            option_d TEXT,
            correct_answer VARCHAR(1) NOT NULL,
            FOREIGN KEY (module_id) REFERENCES training_modules(id)
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS trainees (
            id INT AUTO_INCREMENT PRIMARY KEY,
            candidate_id INT NOT NULL,
            email VARCHAR(255) NOT NULL,
            access_code VARCHAR(20) NOT NULL UNIQUE,
            hired_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (candidate_id) REFERENCES candidates(id)
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS module_progress (
            id INT AUTO_INCREMENT PRIMARY KEY,
            trainee_id INT NOT NULL,
            module_id INT NOT NULL,
            passed INT DEFAULT 0,
            attempts INT DEFAULT 0,
            completed_date DATETIME,
            FOREIGN KEY (trainee_id) REFERENCES trainees(id),
            FOREIGN KEY (module_id) REFERENCES training_modules(id),
            UNIQUE KEY unique_progress (trainee_id, module_id)
        )
    ''')

    # Insert default job if table is empty
    cursor.execute('SELECT COUNT(*) as cnt FROM jobs')
    row = cursor.fetchone()
    if row['cnt'] == 0:
        cursor.execute('''INSERT INTO jobs (title, description, pay, location)
                          VALUES (%s, %s, %s, %s)''',
                       ('Part-Time Cleaner',
                        "Join Casey's Cleaning Company! We are hiring reliable, detail-oriented part-time cleaners for residential and commercial cleaning in Las Vegas.",
                        '$15-17/hr DOE',
                        'Las Vegas, NV'))

    # --- grade columns (safe if they already exist) ---
    try:
        cursor.execute('SELECT score FROM module_progress LIMIT 1')
    except Exception:
        try:
            cursor.execute('ALTER TABLE module_progress ADD COLUMN score INT')
        except Exception:
            pass
    try:
        cursor.execute('SELECT pass_percent FROM training_modules LIMIT 1')
    except Exception:
        try:
            cursor.execute('ALTER TABLE training_modules ADD COLUMN pass_percent INT DEFAULT 100')
        except Exception:
            pass

    # --- background check columns (safe if they already exist) ---
    try:
        cursor.execute('SELECT background_check_status FROM trainees LIMIT 1')
    except Exception:
        try:
            cursor.execute("ALTER TABLE trainees ADD COLUMN background_check_status VARCHAR(20) DEFAULT 'pending'")
        except Exception:
            pass
    try:
        cursor.execute('SELECT background_check_date FROM trainees LIMIT 1')
    except Exception:
        try:
            cursor.execute('ALTER TABLE trainees ADD COLUMN background_check_date DATETIME')
        except Exception:
            pass

    # --- document category column (safe if it already exists) ---
    try:
        cursor.execute('SELECT category FROM documents LIMIT 1')
    except Exception:
        try:
            cursor.execute("ALTER TABLE documents ADD COLUMN category VARCHAR(20) DEFAULT 'onboarding'")
        except Exception:
            pass

    # --- seed the Cleaning Procedures Test once ---
    try:
        cursor.execute('SELECT id FROM training_modules WHERE title = %s', ('Cleaning Procedures Test',))
        _existing_mod = cursor.fetchone()
        if not _existing_mod:
            import json as _qjson
            _questions = _qjson.loads(r'''[["In the three-person plan, what are the three roles?", "Cleaner, floor person, and bathroom person", "Manager, cleaner, and driver", "Duster, mopper, and windexer", "Two cleaners and a supervisor", "a"], ["In the two-person method, where does the \"cleaner\" begin?", "The kitchen", "The master bathroom (sink, toilet, mirrors) but NOT the shower", "The living room", "The laundry room", "b"], ["In the two-person method, who takes the master shower and washes the bathroom floors?", "The \"cleaner\"", "The \"floor\" person", "The client", "Nobody", "b"], ["Why should you avoid jumping in to \"help\" someone else's assigned job?", "It's against company policy", "It slows everything down, and jobs get repeated or forgotten", "It wastes cleaning solution", "It doesn't matter", "b"], ["Whoever is first into the kitchen should start with...", "Mopping the floor", "Counters, stove top, microwave, toaster - anything that makes crumbs", "Windexing the windows", "Emptying the fridge", "b"], ["When you clean a bedroom or living area, where do you start?", "In the middle of the room", "At one end, and work your way around", "At the ceiling", "Wherever looks dirtiest", "b"], ["What do you dust with?", "A dry rag", "Clean towels and a bucket of water with cleaner and bleach", "A feather duster only", "Window cleaner", "b"], ["In the bathroom, what comes right after gathering supplies?", "Clean the toilet first", "Clear everything out (toiletries, rugs, towels), then dust vents and cabinets", "Wash the floor", "Start the kitchen", "b"], ["At the end of the kitchen, instead of a second person coming in to windex, that person should...", "Wait outside", "Put down mats, turn off lights, put away supplies, take out garbage, load the car", "Re-dust the counters", "Start another bathroom", "b"], ["What is the very last thing you do when finishing a house?", "Dust the ceiling fans", "Sweep, mop, and vacuum your way out the door", "Wipe the windows again", "Take a break", "b"]]''')
            _content = _qjson.loads(r'''"This test checks that you understand our cleaning routine after completing your training. Review the Routine, the room-by-room cleaning steps, and the training video, then answer all questions. You need 80% (8 of 10) to pass. You can retake it as many times as you need."''')
            cursor.execute("SELECT video_url FROM training_modules WHERE video_url IS NOT NULL AND video_url != '' ORDER BY id LIMIT 1")
            _vrow = cursor.fetchone()
            _video = _vrow['video_url'] if _vrow else ''
            cursor.execute('INSERT INTO training_modules (title, description, video_url, content, required, pass_percent) VALUES (%s,%s,%s,%s,%s,%s)',
                           ('Cleaning Procedures Test', "Final test on Casey's cleaning procedures and team routine.", _video, _content, 1, 80))
            _mod_id = cursor.lastrowid
            for _q in _questions:
                cursor.execute('INSERT INTO quiz_questions (module_id, question, option_a, option_b, option_c, option_d, correct_answer) VALUES (%s,%s,%s,%s,%s,%s,%s)',
                               (_mod_id, _q[0], _q[1], _q[2], _q[3], _q[4], _q[5]))
    except Exception as _seed_err:
        print('seed warning:', _seed_err)

    conn.commit()
    conn.close()


# Initialize database on startup
try:
    init_db()
except Exception as e:
    print(f"DB init warning: {e}")


def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not session.get('logged_in'):
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated_function


def trainee_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not session.get('trainee_id'):
            return redirect(url_for('trainee_login'))
        return f(*args, **kwargs)
    return decorated_function


def generate_access_code(length=8):
    chars = string.ascii_uppercase + string.digits
    chars = chars.replace('0', '').replace('O', '').replace('1', '').replace('I', '').replace('L', '')
    return ''.join(random.choices(chars, k=length))


def calculate_score_and_flag(answers):
    score = 0
    flagged = 0
    knockouts = ['ok_toilets', 'ok_kneel', 'ok_adult', 'ok_background']
    for q in knockouts:
        if answers.get(q) == 'yes':
            score += 15
        else:
            flagged = 1
    if answers.get('ok_teamwork') == 'yes':
        score += 10
    if answers.get('ok_parttime') == 'yes':
        score += 10
    try:
        tech = int(answers.get('tech_level') or 0)
        tech = max(0, min(5, tech))
        score += tech * 2
    except (ValueError, TypeError):
        pass
    if answers.get('has_transportation') == 'yes':
        score += 5
    if answers.get('has_supplies') == 'yes':
        score += 5
    return min(score, 100), flagged


STYLE = '''
<style>
    body { font-family: Arial, sans-serif; max-width: 800px; margin: 40px auto; padding: 20px; background: #faf7f2; }
    h1 { color: #2c3e50; border-bottom: 3px solid #3498db; padding-bottom: 10px; }
    h2 { color: #34495e; }
    .job { background: white; padding: 20px; margin: 15px 0; border-radius: 8px; box-shadow: 0 2px 4px rgba(0,0,0,0.1); }
    .btn { background: #3498db; color: white; padding: 10px 20px; text-decoration: none; border-radius: 5px; display: inline-block; margin-top: 10px; border: none; cursor: pointer; font-size: 16px; }
    .btn:hover { background: #2980b9; }
    .btn-danger { background: #e74c3c; }
    .btn-danger:hover { background: #c0392b; }
    .btn-success { background: #27ae60; }
    .btn-success:hover { background: #229954; }
    form { background: white; padding: 20px; border-radius: 8px; box-shadow: 0 2px 4px rgba(0,0,0,0.1); }
    input, textarea, select { width: 100%; padding: 10px; margin: 8px 0; border: 1px solid #ddd; border-radius: 5px; box-sizing: border-box; font-size: 16px; }
    label { display: block; margin-top: 10px; font-weight: bold; color: #34495e; }
    .application { background: white; padding: 15px; margin: 10px 0; border-radius: 8px; box-shadow: 0 2px 4px rgba(0,0,0,0.1); }
    .application.flagged { border-left: 5px solid #e74c3c; }
    .nav { margin-bottom: 20px; }
    .nav a { margin-right: 15px; color: #3498db; text-decoration: none; font-weight: bold; }
    .error { background: #ffe6e6; color: #c0392b; padding: 10px; border-radius: 5px; margin: 10px 0; }
    .success { background: #d4edda; color: #155724; padding: 10px; border-radius: 5px; margin: 10px 0; }
    .info { background: #d1ecf1; color: #0c5460; padding: 15px; border-radius: 5px; margin: 10px 0; }
    .admin-badge { background: #2ecc71; color: white; padding: 4px 10px; border-radius: 4px; font-size: 12px; margin-left: 10px; }
    .trainee-badge { background: #9b59b6; color: white; padding: 4px 10px; border-radius: 4px; font-size: 12px; margin-left: 10px; }
    .flag-badge { background: #e74c3c; color: white; padding: 4px 10px; border-radius: 4px; font-size: 12px; margin-left: 10px; font-weight: bold; }
    .hired-badge { background: #27ae60; color: white; padding: 4px 10px; border-radius: 4px; font-size: 12px; margin-left: 10px; font-weight: bold; }
    .cert-badge { background: #f39c12; color: white; padding: 6px 14px; border-radius: 4px; font-size: 14px; margin-left: 10px; font-weight: bold; }
    .score-badge { background: #2c3e50; color: white; padding: 4px 10px; border-radius: 4px; font-size: 14px; margin-left: 10px; font-weight: bold; }
    .score-high { background: #27ae60; }
    .score-mid { background: #f39c12; }
    .score-low { background: #95a5a6; }
    .screening-section { background: #ecf0f1; padding: 15px; border-radius: 5px; margin-top: 15px; }
    .screening-section h3 { margin-top: 0; color: #2c3e50; }
    .answer-row { padding: 4px 0; }
    .answer-yes { color: #27ae60; font-weight: bold; }
    .answer-no { color: #e74c3c; font-weight: bold; }
    .radio-group { background: #f9f9f9; padding: 10px; border-radius: 5px; margin: 5px 0; }
    .radio-group label { display: inline-block; margin-right: 15px; font-weight: normal; }
    .radio-group input[type="radio"] { width: auto; margin-right: 5px; }
    .form-note { font-size: 13px; color: #7f8c8d; font-style: italic; }
    .module-card { background: white; padding: 20px; margin: 15px 0; border-radius: 8px; box-shadow: 0 2px 4px rgba(0,0,0,0.1); border-left: 5px solid #95a5a6; }
    .module-card.passed { border-left-color: #27ae60; }
    .module-card.failed { border-left-color: #e74c3c; }
    .status-label { display: inline-block; padding: 4px 12px; border-radius: 4px; font-size: 13px; font-weight: bold; }
    .status-not-started { background: #ecf0f1; color: #7f8c8d; }
    .status-passed { background: #d4edda; color: #155724; }
    .status-failed { background: #f8d7da; color: #721c24; }
    .access-code-display { font-family: monospace; font-size: 24px; background: #2c3e50; color: white; padding: 15px; border-radius: 5px; text-align: center; letter-spacing: 4px; margin: 10px 0; }
    iframe { width: 100%; max-width: 700px; height: 400px; border: 0; border-radius: 5px; margin: 10px 0; }
    .quiz-question { background: #f9f9f9; padding: 15px; margin: 15px 0; border-radius: 5px; border-left: 4px solid #3498db; }
    .quiz-question p { font-weight: bold; margin-top: 0; }
</style>
'''


def public_nav():
    return '''
    <div class="nav">
        <a href="/jobs">View Jobs</a>
        <a href="/quote">Request a Quote</a>
        <a href="/login">Admin Login</a>
        <a href="/trainee-login">Trainee Login</a>
    </div>
    '''


def admin_nav():
    return '''
<style>
nav{background:#5C3D2E;padding:0 20px;height:56px;display:flex;align-items:center;justify-content:space-between;position:sticky;top:0;z-index:100;}
.navbar-brand{font-family:'Lora',serif;font-size:20px;color:#FFF9F0;font-weight:600;letter-spacing:0.5px;text-decoration:none;flex-shrink:0;}
.navbar-brand span{color:#D4A843;}
.navbar-links{display:flex;align-items:center;gap:2px;flex:1 1 auto;min-width:0;overflow-x:auto;justify-content:flex-start;scrollbar-width:thin;}
.navbar-links a{font-size:13px;font-weight:700;color:rgba(255,249,240,0.72);text-decoration:none;padding:6px 9px;border-radius:6px;white-space:nowrap;flex-shrink:0;}
.navbar-links a:hover{background:rgba(255,249,240,0.12);color:#FFF9F0;}
</style>
<nav>
  <a href="/" class="navbar-brand">Casey's<span>Cleaning</span></a>
  <div class="navbar-links">
    <a href="/dashboard">Dashboard</a>
    <a href="/applications">Applications</a>
    <a href="/staff">Staff</a>
    <a href="/crm">CRM</a>
    <a href="/customers">Customers</a>
    <a href="/post-job">Post a Job</a>
    
    <a href="/trainees">Trainees</a>
    <a href="/admin/documents">Documents</a>
    <a href="/schedule">Scheduling</a>
    <a href="/schedule/calendar">Calendar</a>
    <a href="/compliance">Compliance</a>
    <a href="/logout">Logout</a>
  </div>
</nav>
'''



def trainee_nav():
    return '''
    <div class="nav">
        <a href="/training">My Training</a>
        <a href="/trainee/documents">My Documents</a>
        <a href="/timeclock">&#9200; Time Clock</a>
        <a href="/trainee-logout">Logout</a>
        <span class="trainee-badge">TRAINEE</span>
    </div>
    '''


def get_nav():
    if session.get('logged_in'):
        return admin_nav()
    if session.get('trainee_id'):
        return trainee_nav()
    return public_nav()


def yes_no(value):
    if value == 'yes':
        return '<span class="answer-yes">Yes</span>'
    elif value == 'no':
        return '<span class="answer-no">No</span>'
    return '<span style="color:#7f8c8d;">Not answered</span>'


def score_class(score):
    if score is None:
        return 'score-low'
    if score >= 75:
        return 'score-high'
    if score >= 50:
        return 'score-mid'
    return 'score-low'


def extract_youtube_id(url):
    if not url:
        return None
    url = url.strip()
    if 'youtu.be/' in url:
        return url.split('youtu.be/')[-1].split('?')[0].split('&')[0]
    if 'youtube.com/watch' in url and 'v=' in url:
        return url.split('v=')[-1].split('&')[0]
    if 'youtube.com/embed/' in url:
        return url.split('embed/')[-1].split('?')[0].split('&')[0]
    return None


def youtube_embed(url):
    vid = extract_youtube_id(url)
    if not vid:
        return ''
    return f'<iframe src="https://www.youtube.com/embed/{vid}" allowfullscreen></iframe>'


# ============ PUBLIC ROUTES ============


# ── DB Migration ──────────────────────────────────────────────────────────────
def run_doc_library_migration():
    conn = get_db()
    cur = conn.cursor()

    cur.execute("""
        CREATE TABLE IF NOT EXISTS documents (
            id INT AUTO_INCREMENT PRIMARY KEY,
            title VARCHAR(255) NOT NULL,
            doc_type ENUM('signable', 'admin_verified') NOT NULL DEFAULT 'signable',
            drive_link TEXT,
            description TEXT,
            active INT DEFAULT 1,
            created_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS trainee_documents (
            id INT AUTO_INCREMENT PRIMARY KEY,
            trainee_id INT NOT NULL,
            document_id INT NOT NULL,
            assigned_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            status ENUM('pending', 'signed', 'verified') DEFAULT 'pending',
            signed_date TIMESTAMP NULL,
            signature_data LONGTEXT,
            verified_by VARCHAR(255),
            verified_date TIMESTAMP NULL,
            notes TEXT,
            UNIQUE KEY unique_assignment (trainee_id, document_id)
        )
    """)

    conn.commit()
    print("✅ documents and trainee_documents tables created.")
# ── End DB Migration ──────────────────────────────────────────────────────────

@app.route('/')
def home():
    if session.get('logged_in'):
        top_nav = admin_nav()
    elif session.get('trainee_id'):
        top_nav = trainee_nav()
    else:
        top_nav = ''

    html = STYLE + top_nav + '''
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <style>
    * { box-sizing: border-box; }
    .lp { font-family: -apple-system, 'Segoe UI', Roboto, sans-serif; color:#222; }
    .lp-hero {
        background: linear-gradient(135deg,#2c3e50 0%,#3d5a73 100%);
        color:#fff; text-align:center; padding: 44px 22px 38px;
    }
    .lp-hero h1 { font-size: 30px; line-height:1.2; margin:0 0 10px; color:#ffffff; text-shadow:0 1px 3px rgba(0,0,0,.35); }
    .lp-hero .tag { font-size:17px; opacity:.92; margin:0 0 22px; }
    .lp-cta {
        display:inline-block; background:#e67e22; color:#fff;
        font-size:19px; font-weight:800; padding:16px 40px;
        border-radius:10px; text-decoration:none;
        box-shadow:0 4px 14px rgba(0,0,0,.25);
    }
    .lp-cta:hover { background:#d35400; }
    .lp-trust {
        display:flex; flex-wrap:wrap; justify-content:center; gap:10px;
        background:#f4efe9; padding:16px 12px; margin:0;
    }
    .lp-trust span {
        font-size:13px; font-weight:700; color:#5C3D2E;
        background:#fff; border:1px solid #e2d6cc;
        padding:7px 13px; border-radius:20px;
    }
    .lp-photos {
        display:none; grid-template-columns:1fr; gap:12px;
        max-width:640px; margin:26px auto; padding:0 16px;
    }
    @media (min-width:600px){ .lp-photos { grid-template-columns:1fr 1fr 1fr; } }
    .lp-photo {
        aspect-ratio:4/3; border-radius:12px; overflow:hidden;
        background:#ddd; box-shadow:0 2px 10px rgba(0,0,0,.12);
    }
    .lp-photo img { width:100%; height:100%; object-fit:cover; display:block; }
    .lp-ph {
        width:100%; height:100%; display:flex; align-items:center;
        justify-content:center; color:#888; font-size:13px; font-weight:700;
        background:repeating-linear-gradient(45deg,#e9e4de,#e9e4de 12px,#f2eee9 12px,#f2eee9 24px);
        text-align:center; padding:10px;
    }
    .lp-services {
        display:flex; flex-wrap:wrap; justify-content:center; gap:10px;
        max-width:640px; margin:0 auto 30px; padding:0 16px;
    }
    .lp-svc {
        flex:1 1 130px; background:#fff; border:1px solid #eee;
        border-radius:10px; padding:16px 12px; text-align:center;
        box-shadow:0 1px 6px rgba(0,0,0,.06);
    }
    .lp-svc b { display:block; color:#2c3e50; font-size:15px; margin-bottom:3px; }
    .lp-svc span { font-size:12px; color:#777; }
    .lp-about {
        max-width:620px; margin:0 auto 34px; text-align:center;
        color:#444; line-height:1.7; padding:0 22px; font-size:15px;
    }
    .lp-bottom { text-align:center; padding:0 22px 44px; }
    .lp-foot {
        text-align:center; padding:20px; border-top:1px solid #eee;
        background:#fafafa;
    }
    .lp-foot a { font-size:12px; color:#aaa; margin:0 10px; text-decoration:none; }
    .lp-foot a:hover { color:#3498db; }
    .lp-market-pick { text-align:center; padding:18px 16px 4px; }
    .lp-market-label { font-size:14px; color:#555; margin-bottom:14px; font-weight:600; letter-spacing:.3px; }
    .lp-market-cards { display:flex; justify-content:center; gap:16px; flex-wrap:wrap; }
    .lp-market-card {
        display:flex; flex-direction:column; align-items:center;
        background:#fff; border:2px solid #e2d6cc; border-radius:14px;
        padding:20px 28px; text-decoration:none; color:#2c3e50;
        box-shadow:0 2px 10px rgba(0,0,0,.08); transition:all .2s;
        min-width:140px;
    }
    .lp-market-card:hover { border-color:#e67e22; box-shadow:0 4px 18px rgba(230,126,34,.18); transform:translateY(-2px); }
    .lp-market-card .lp-market-icon { font-size:32px; margin-bottom:8px; }
    .lp-market-card b { font-size:15px; font-weight:700; margin-bottom:4px; }
    .lp-market-card span { font-size:12px; color:#888; }
    .lp-foot { display:flex; flex-wrap:wrap; justify-content:center; gap:14px; padding:24px 16px 32px; background:#fafafa; border-top:1px solid #eee; }
    .lp-nav-card {
        display:flex; flex-direction:column; align-items:center;
        background:#fff; border:1px solid #e2d6cc; border-radius:14px;
        padding:18px 20px; text-decoration:none; color:#2c3e50;
        box-shadow:0 2px 8px rgba(0,0,0,.07); transition:all .2s;
        min-width:110px; text-align:center;
    }
    .lp-nav-card:hover { border-color:#e67e22; transform:translateY(-2px); box-shadow:0 4px 14px rgba(230,126,34,.15); }
    .lp-nav-icon { font-size:28px; margin-bottom:6px; display:block; }
    .lp-nav-card b { font-size:13px; font-weight:700; display:block; margin-bottom:3px; }
    .lp-nav-card span { font-size:11px; color:#999; }
    </style>

    <div class="lp">
      

      <div class="lp-trust">
        <span>&#10003; Bonded</span>
        <span>&#10003; Insured</span>
        <span>&#10003; Veteran-Owned</span>
        <span>&#10003; Background-Checked</span>
      </div>

    <div class="lp-market-pick">
        <p class="lp-market-label">Choose your location to get started:</p>
        <div class="lp-market-cards">
            <a class="lp-market-card" href="/quote?market=las-vegas">
                <div class="lp-market-icon">&#127961;</div>
                <b>Las Vegas, NV</b>
                <span>Nevada market</span>
            </a>
            <a class="lp-market-card" href="/quote?market=salt-lake-city">
                <div class="lp-market-icon">&#9968;</div>
                <b>Salt Lake City, UT</b>
                <span>Utah market</span>
            </a>
        </div>
    </div>

      <div class="lp-photos">
        <!-- PHOTO_1 --><div class="lp-photo"><div class="lp-ph">Your after-photo #1<br>(swap in later)</div></div>
        <!-- PHOTO_2 --><div class="lp-photo"><div class="lp-ph">Your after-photo #2<br>(swap in later)</div></div>
        <!-- PHOTO_3 --><div class="lp-photo"><div class="lp-ph">Your after-photo #3<br>(swap in later)</div></div>
      </div><!-- STATIC_TIP_V1 -->
        <div style="max-width:900px;margin:18px auto;padding:16px 20px;background:#eef4ff;border:1px solid #d3e0f5;border-radius:12px;text-align:center"><div style="font-size:13px;font-weight:700;letter-spacing:.5px;text-transform:uppercase;color:#2d6cdf;margin-bottom:4px">&#128161; Cleaning Tip</div><div style="font-size:16px;color:#33475b;line-height:1.5">Microfiber cloths trap more dust than cotton and need only water &mdash; skip the spray on glass and mirrors for a streak-free shine.</div></div>


      <div class="lp-services">
        <div class="lp-svc"><b>Standard</b><span>Regular upkeep</span></div>
        <div class="lp-svc"><b>Deep Clean</b><span>Top to bottom</span></div>
        <div class="lp-svc"><b>Move-Out</b><span>Ready for new</span></div>
        <div class="lp-svc"><b>Airbnb</b><span>Rental turnover</span></div>
      </div>

      <div class="lp-about">
        We keep Las Vegas homes spotless with a trained, background-checked team
        you can trust. One-time deep clean, recurring service, or a short-term
        rental turnover &mdash; we treat every home like it&rsquo;s our own.
      </div>

      
    </div>
    '''

    if not session.get('logged_in') and not session.get('trainee_id'):
        html += '''
    <div class="lp-foot">
            <a class="lp-nav-card" href="/jobs">
                <span class="lp-nav-icon">&#128188;</span>
                <b>Careers</b>
                <span>Join our team</span>
            </a>
            <a class="lp-nav-card" href="/login">
                <span class="lp-nav-icon">&#128274;</span>
                <b>Admin</b>
                <span>Business login</span>
            </a>
            <a class="lp-nav-card" href="/trainee-login">
                <span class="lp-nav-icon">&#128100;</span>
                <b>Staff</b>
                <span>Trainee portal</span>
            </a>
            <a class="lp-nav-card" href="/dozens">
                <span class="lp-nav-icon">&#127919;</span>
                <b>Name the Group</b>
                <span>Team activity</span>
            </a>
        </div>
    '''

    return html


@app.route('/jobs/seed-slc', methods=['GET'])
@login_required
def jobs_seed_slc():
    conn = get_db()
    cursor = conn.cursor()
    # Only insert if no SLC job exists yet
    cursor.execute("SELECT COUNT(*) as cnt FROM jobs WHERE location LIKE %s", ('%Salt Lake%',))
    row = cursor.fetchone()
    if row['cnt'] == 0:
        cursor.execute(
            "INSERT INTO jobs (title, description, pay, location) VALUES (%s, %s, %s, %s)",
            (
                "Part-Time Cleaner",
                "Join Casey's Cleaning Company! We are hiring reliable, detail-oriented part-time cleaners for residential and commercial cleaning in the Salt Lake City area, including South Salt Lake and surrounding communities.",
                "$16-18/hr DOE",
                "Salt Lake City, UT"
            )
        )
        conn.commit()
        msg = 'SLC job added.'
    else:
        msg = 'SLC job already exists, skipped.'
    conn.close()
    return f'<p>{msg}</p><a href="/jobs">View Jobs</a>'

@app.route('/jobs')
def show_jobs():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM jobs ORDER BY posted_date DESC')
    jobs = cursor.fetchall()
    conn.close()

    html = STYLE + get_nav() + "<h1>Casey's Cleaning Company - Open Positions</h1>"
    if not jobs:
        html += '<p>No open positions at this time. Please check back soon!</p>'
    else:
        for job in jobs:
            html += f'''
            <div class="job">
                <h2>{job['title']}</h2>
                <p><strong>Pay:</strong> {job['pay'] or 'TBD'}</p>
                <p><strong>Location:</strong> {job['location'] or 'TBD'}</p>
                <p>{job['description'] or ''}</p>
                <a class="btn" href="/apply/{job['id']}">Apply Now</a>
            </div>
            '''
    return html


# ============ ADMIN AUTH ============

@app.route('/login', methods=['GET', 'POST'])
def login():
    error = ''
    if request.method == 'POST':
        password = request.form.get('password', '')
        if password == ADMIN_PASSWORD:
            session['logged_in'] = True
            session.permanent = True
            session.pop('rnd_ok', None)  # SESSION_HARDENING_V1 -- R&D unlock is per-session
            return redirect('/dashboard')
        else:
            error = '<div class="error">Incorrect password. Try again.</div>'

    return STYLE + public_nav() + f'''
    <h1>Admin Login</h1>
    {error}
    <form method="POST">
        <label>Password:</label>
        <input type="password" name="password" required autofocus>
        <button class="btn" type="submit">Login</button>
    </form>
    '''


@app.route('/logout')
def logout():
    session.clear()  # SESSION_HARDENING_V1
    return redirect('/')


# ============ ADMIN: APPLICATIONS ============


@app.route('/dashboard')
@login_required
def dashboard():
    conn = get_db()
    cursor = conn.cursor()

    # Open applications (candidates not yet hired)
    cursor.execute('''
        SELECT candidates.*, jobs.title as job_title
        FROM candidates
        LEFT JOIN jobs ON candidates.job_id = jobs.id
        ORDER BY candidates.applied_date DESC
        LIMIT 5
    ''')
    recent_apps = cursor.fetchall()
    cursor.execute("SELECT COUNT(*) as cnt FROM candidates WHERE status IN ('Applied','Reviewing','Vetted','Onboarding','Scheduling')")
    app_count = cursor.fetchone()['cnt']

    # Active trainees
    cursor.execute('''
        SELECT trainees.*, candidates.first_name, candidates.last_name
        FROM trainees
        LEFT JOIN candidates ON trainees.candidate_id = candidates.id
        ORDER BY trainees.hired_date DESC
        LIMIT 5
    ''')
    recent_trainees = cursor.fetchall()
    cursor.execute('SELECT COUNT(*) as cnt FROM trainees')
    trainee_count = cursor.fetchone()['cnt']

    # Recent CRM leads
    cursor.execute('''
        SELECT * FROM leads
        ORDER BY id DESC
        LIMIT 5
    ''')
    recent_leads = cursor.fetchall()
    cursor.execute('SELECT COUNT(*) as cnt FROM leads')
    lead_count = cursor.fetchone()['cnt']

    # Upcoming cleaning jobs (scheduled/in progress, today or later)
    cursor.execute('''
        SELECT cleaning_jobs.*, customers.first_name as cust_first, customers.last_name as cust_last
        FROM cleaning_jobs
        JOIN customers ON cleaning_jobs.customer_id = customers.id
        WHERE cleaning_jobs.scheduled_date >= CURDATE()
          AND cleaning_jobs.status IN ('scheduled', 'in_progress')
        ORDER BY cleaning_jobs.scheduled_date ASC, cleaning_jobs.scheduled_time ASC
        LIMIT 5
    ''')
    recent_jobs = cursor.fetchall()
    cursor.execute('''
        SELECT COUNT(*) as cnt FROM cleaning_jobs
        WHERE scheduled_date >= CURDATE() AND status IN ('scheduled', 'in_progress')
    ''')
    job_count = cursor.fetchone()['cnt']

    # Compliance items due within 30 days
    try:
        cursor.execute('''
            SELECT COUNT(*) as cnt FROM compliance_items
            WHERE due_date <= DATE_ADD(CURDATE(), INTERVAL 30 DAY)
              AND status != "completed"
        ''')
        compliance_due_count = cursor.fetchone()['cnt']
        cursor.execute('''
            SELECT * FROM compliance_items
            WHERE due_date <= DATE_ADD(CURDATE(), INTERVAL 30 DAY)
              AND status != "completed"
            ORDER BY due_date ASC LIMIT 5
        ''')
        compliance_due_items = cursor.fetchall()
    except Exception:
        compliance_due_count = 0
        compliance_due_items = []

    # quote page view counter
    try:
        cursor.execute("CREATE TABLE IF NOT EXISTS page_counters (name VARCHAR(64) PRIMARY KEY, count INT NOT NULL DEFAULT 0)")
        cursor.execute("SELECT count FROM page_counters WHERE name = 'quote_views'")
        _qv = cursor.fetchone()
        quote_view_count = _qv['count'] if _qv else 0
    except Exception:
        quote_view_count = 0

    conn.close()

    # Build application rows
    app_rows = ''
    for a in recent_apps:
        name = f"{a['first_name']} {a['last_name']}" if a.get('first_name') else 'Unknown'
        job = a.get('job_title') or 'N/A'
        date = str(a.get('applied_date', ''))[:10]
        app_rows += f'''
            <tr>
                <td>{name}</td>
                <td>{job}</td>
                <td>{date}</td>
                <td><a class="btn btn-sm" href="/applications">View</a></td>
            </tr>'''

    # Build trainee rows
    trainee_rows = ''
    for t in recent_trainees:
        name = f"{t['first_name']} {t['last_name']}" if t.get('first_name') else 'Unknown'
        hired = str(t.get('hired_date', ''))[:10]
        trainee_rows += f'''
            <tr>
                <td>{name}</td>
                <td>{hired}</td>
                <td><a class="btn btn-sm" href="/trainee/{t['id']}">View</a></td>
            </tr>'''

    # Build lead rows
    lead_rows = ''
    for l in recent_leads:
        name = f"{l['first_name']} {l['last_name']}"
        status = l.get('status', 'new').title()
        stype = l.get('service_type', '')
        badge_color = '#e07b39' if status.lower() == 'new' else '#6b8f71'
        lead_rows += f'''
            <tr>
                <td>{name}</td>
                <td>{stype}</td>
                <td><span style="background:{badge_color};color:#fff;padding:2px 8px;border-radius:10px;font-size:0.8rem;">{status}</span></td>
                <td><a class="btn btn-sm" href="/crm">View</a></td>
            </tr>'''


    # Build upcoming job rows
    job_rows = ''
    for j in recent_jobs:
        cust_name = f"{j['cust_first']} {j['cust_last']}"
        job_date = str(j['scheduled_date'])
        job_time = format_job_time(j['scheduled_time'])
        badge = job_status_badge(j['status'])
        job_rows += f'''
            <tr>
                <td>{cust_name}</td>
                <td>{job_date} {job_time}</td>
                <td>{badge}</td>
                <td><a class="btn btn-sm" href="/schedule">View</a></td>
            </tr>'''

    # Pre-build conditional sections to avoid f-string ternary issues
    if recent_apps:
        apps_section = '<table><tr><th>Name</th><th>Position</th><th>Date</th><th></th></tr>' + app_rows + '</table>'
    else:
        apps_section = '<p class="empty-msg">No applications yet.</p>'

    if recent_trainees:
        trainees_section = '<table><tr><th>Name</th><th>Hired</th><th></th></tr>' + trainee_rows + '</table>'
    else:
        trainees_section = '<p class="empty-msg">No trainees yet.</p>'

    if recent_leads:
        leads_section = '<table><tr><th>Name</th><th>Service</th><th>Status</th><th></th></tr>' + lead_rows + '</table>'
    else:
        # --- leads list (auto-generated; fail-safe) ---
        _empty_msg = '<p class="empty-msg">No leads yet. Add one manually or share your quote request link with customers: <b>/quote</b></p>'
        _leads = None
        try:
            try:
                _c = cursor
                _c.execute("SELECT * FROM leads ORDER BY id DESC")
            except Exception:
                _c = mysql.connection.cursor()
                _c.execute("SELECT * FROM leads ORDER BY id DESC")
            _rows = _c.fetchall()
            _cols = [d[0] for d in _c.description]
            _leads = [dict(zip(_cols, _r)) for _r in _rows]
        except Exception:
            _leads = None
        if not _leads:
            leads_section = _empty_msg
        else:
            _body = ('<table style="width:100%;border-collapse:collapse">'
                     '<tr style="text-align:left;border-bottom:2px solid #ccc">'
                     '<th style="padding:8px">Name</th><th style="padding:8px">Email</th>'
                     '<th style="padding:8px">Phone</th><th style="padding:8px">Source</th>'
                     '<th style="padding:8px">Date</th><th style="padding:8px"></th></tr>')
            for _l in _leads:
                _name = (_l.get('name') or ((str(_l.get('first_name') or '') + ' ' + str(_l.get('last_name') or '')).strip()) or '-')
                _email = _l.get('email') or '-'
                _phone = _l.get('phone') or '-'
                _src = _l.get('source') or _l.get('lead_source') or _l.get('lead_source_id') or '-'
                _date = _l.get('created_at') or _l.get('date') or _l.get('created') or ''
                _lid = _l.get('id')
                _body += ('<tr style="border-bottom:1px solid #eee">'
                          '<td style="padding:8px">%s</td><td style="padding:8px">%s</td>'
                          '<td style="padding:8px">%s</td><td style="padding:8px">%s</td>'
                          '<td style="padding:8px">%s</td>'
                          '<td style="padding:8px"><form method="POST" action="/leads/%s/convert" style="margin:0">'
                          '<button type="submit" style="background:#2c3e50;color:#fff;border:none;padding:6px 12px;border-radius:6px;cursor:pointer">Convert</button>'
                          '</form></td></tr>') % (_name, _email, _phone, _src, str(_date)[:16], _lid)
            leads_section = _body + '</table>'
        # --- end leads list ---

    if recent_jobs:
        schedule_section = '<table><tr><th>Customer</th><th>Date</th><th>Status</th><th></th></tr>' + job_rows + '</table>'
    else:
        schedule_section = '<p class="empty-msg">No upcoming jobs scheduled.</p>'

    compliance_rows = ''
    for _ci in compliance_due_items:
        import datetime as _dt
        _days = (_ci['due_date'] - _dt.date.today()).days
        if _days < 0:
            _color, _urg = '#c0392b', f'OVERDUE by {abs(_days)}d'
        elif _days <= 7:
            _color, _urg = '#e67e22', f'{_days}d left'
        else:
            _color, _urg = '#f39c12', f'{_days}d left'
        _desc = _ci['description'][:40] + ('...' if len(_ci['description']) > 40 else '')
        compliance_rows += f'<tr><td>{_ci["category"]}</td><td>{_desc}</td><td><span style="color:{_color};font-weight:bold;">{_urg}</span></td><td><a class="btn btn-sm" href="/compliance/{_ci["id"]}/edit">Update</a></td></tr>'
    if compliance_due_items:
        compliance_section = f'<table><tr><th>Category</th><th>Item</th><th>Due</th><th></th></tr>{compliance_rows}</table>'
    else:
        compliance_section = '<p class="empty-msg" style="color:#27ae60;">&#10003; All compliance items are current.</p>'

    html = STYLE + admin_nav() + f'''
    <style>
        .dash-grid {{
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
            gap: 1.5rem;
            margin-bottom: 2rem;
        }}
        .dash-stat {{
            background: #fff;
            border-radius: 10px;
            padding: 1.5rem 2rem;
            box-shadow: 0 2px 8px rgba(0,0,0,0.08);
            display: flex;
            flex-direction: column;
            align-items: flex-start;
            border-left: 5px solid #8B5E3C;
            text-decoration: none;
            color: inherit;
            transition: transform 0.15s, box-shadow 0.15s;
        }}
        .dash-stat:hover {{
            transform: translateY(-3px);
            box-shadow: 0 6px 18px rgba(0,0,0,0.13);
        }}
        .dash-stat .stat-number {{
            font-size: 2.8rem;
            font-weight: 700;
            color: #8B5E3C;
            line-height: 1;
        }}
        .dash-stat .stat-label {{
            font-size: 1rem;
            color: #555;
            margin-top: 0.4rem;
            font-family: 'Nunito', sans-serif;
        }}
        .dash-stat .stat-icon {{
            font-size: 2rem;
            margin-bottom: 0.5rem;
        }}
        .dash-card {{
            background: #fff;
            border-radius: 10px;
            padding: 1.5rem;
            box-shadow: 0 2px 8px rgba(0,0,0,0.08);
            margin-bottom: 1.5rem;
        }}
        .dash-card h2 {{
            font-family: 'Lora', serif;
            color: #5a3e2b;
            font-size: 1.2rem;
            margin: 0 0 1rem 0;
            padding-bottom: 0.5rem;
            border-bottom: 2px solid #f0e8df;
            display: flex;
            justify-content: space-between;
            align-items: center;
        }}
        .dash-card h2 a {{
            font-size: 0.8rem;
            font-family: 'Nunito', sans-serif;
            color: #e07b39;
            text-decoration: none;
            font-weight: 600;
        }}
        .dash-card table {{
            width: 100%;
            border-collapse: collapse;
            font-size: 0.92rem;
        }}
        .dash-card th {{
            text-align: left;
            color: #8B5E3C;
            font-weight: 700;
            padding: 0.4rem 0.5rem;
            border-bottom: 1px solid #f0e8df;
            font-size: 0.82rem;
            text-transform: uppercase;
            letter-spacing: 0.04em;
        }}
        .dash-card td {{
            padding: 0.5rem 0.5rem;
            border-bottom: 1px solid #faf6f2;
            color: #333;
        }}
        .dash-card tr:last-child td {{ border-bottom: none; }}
        .dash-card .empty-msg {{
            color: #aaa;
            font-style: italic;
            padding: 0.5rem 0;
        }}
        .schedule-placeholder {{
            text-align: center;
            padding: 2.5rem 1rem;
            color: #aaa;
        }}
        .schedule-placeholder .big-icon {{ font-size: 3rem; }}
        .schedule-placeholder p {{ margin: 0.5rem 0 0 0; font-style: italic; }}
        .dash-cards-grid {{
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(340px, 1fr));
            gap: 1.5rem;
        }}
        .btn-sm {{
            padding: 3px 10px;
            font-size: 0.8rem;
            background: #8B5E3C;
            color: #fff;
            border-radius: 5px;
            text-decoration: none;
        }}
    </style>

    <div style="max-width:1200px;margin:2rem auto;padding:0 1.5rem;">
        <h1 style="font-family:\'Lora\',serif;color:#5a3e2b;margin-bottom:0.25rem;">Dashboard</h1>
        <p style="color:#888;font-family:\'Nunito\',sans-serif;margin-bottom:1.8rem;">Casey\'s Cleaning — Business Overview</p>

        <!-- Stat Cards -->
        <div class="dash-grid">
            <a class="dash-stat" href="/applications">
                <div class="stat-icon">📋</div>
                <div class="stat-number">{app_count}</div>
                <div class="stat-label">Open Applications</div>
            </a>
            <a class="dash-stat" href="/trainees">
                <div class="stat-icon">👷</div>
                <div class="stat-number">{trainee_count}</div>
                <div class="stat-label">Active Trainees</div>
            </a>
            <a class="dash-stat" href="/crm">
                <div class="stat-icon">📞</div>
                <div class="stat-number">{lead_count}</div>
                <div class="stat-label">CRM Leads</div>
            </a>
            <a class="dash-stat" href="/quote" target="_blank">
                <div class="stat-icon">🧮</div>
                <div class="stat-number">{quote_view_count}</div>
                <div class="stat-label">Quote Page Views</div>
            </a>
            <a class="dash-stat" href="/schedule">
                <div class="stat-icon">📅</div>
                <div class="stat-number">{job_count}</div>
                <div class="stat-label">Upcoming Jobs</div>
            </a>
            <a class="dash-stat" href="https://qbo.intuit.com/" target="_blank" rel="noopener noreferrer">
                <div class="stat-icon">&#128176;</div>
                <div class="stat-number" style="font-size:1.7rem;">QuickBooks</div>
                <div class="stat-label">Sign in to manage billing</div>
            </a>
            <a class="dash-stat" href="/compliance" style="border-left-color:{'#c0392b' if compliance_due_count > 0 else '#27ae60'};">
                <div class="stat-icon">{'&#9888;&#65039;' if compliance_due_count > 0 else '&#9989;'}</div>
                <div class="stat-number">{compliance_due_count}</div>
                <div class="stat-label">Compliance Due Soon</div>
            </a>
        </div>

        <!-- Detail Cards -->
        <div class="dash-cards-grid">

            <!-- Applications -->
            <div class="dash-card">
                <h2>Recent Applications <a href="/applications">View All →</a></h2>
                {apps_section}
            </div>

            <!-- Trainees -->
            <div class="dash-card">
                <h2>Active Trainees <a href="/trainees">View All →</a></h2>
                {trainees_section}
            </div>

            <!-- CRM Leads -->
            <div class="dash-card">
                <h2>Recent Leads <a href="/crm">View All →</a></h2>
                {leads_section}
            </div>

            <!-- Upcoming Schedule -->
            <div class="dash-card">
                <h2>Upcoming Schedule <a href="/schedule">View All →</a></h2>
                {schedule_section}
            </div>

            <!-- Compliance -->
            <div class="dash-card">
                <h2>Compliance <a href="/compliance">View All &#8594;</a></h2>
                {compliance_section}
            </div>

            <!-- Advertise -->
            <div class="dash-card">
                <h2>Advertise</h2>
                <p class="form-note" style="margin:4px 0 12px;">Click <strong>Copy link</strong>, then paste it into that ad or post. Every lead from it gets tagged with its source in your CRM.</p>

                <div class="ad-row"><a class="btn" href="https://ads.google.com/" target="_blank" rel="noopener noreferrer" style="background:#4285F4;">Google Ads</a><button class="btn copy-src" data-src="google_ads" style="background:#e9e4de;color:#3a332c;">Copy link</button><span class="ad-tip">Highest intent &mdash; people searching for a cleaner right now</span></div>

                <div class="ad-row"><a class="btn" href="https://www.facebook.com/adsmanager/manage/campaigns" target="_blank" rel="noopener noreferrer" style="background:#1877F2;">Facebook</a><button class="btn copy-src" data-src="facebook" style="background:#e9e4de;color:#3a332c;">Copy link</button><span class="ad-tip">Proven for you &mdash; keep it</span></div>

                <div class="ad-row"><a class="btn" href="https://lasvegas.craigslist.org/" target="_blank" rel="noopener noreferrer" style="background:#5C3D2E;">Craigslist</a><button class="btn copy-src" data-src="craigslist" style="background:#e9e4de;color:#3a332c;">Copy link</button><span class="ad-tip">Proven for you &mdash; keep it</span></div>

                <div class="ad-row"><a class="btn" href="https://business.nextdoor.com/" target="_blank" rel="noopener noreferrer" style="background:#8ED500;color:#123;">Nextdoor</a><button class="btn copy-src" data-src="nextdoor" style="background:#e9e4de;color:#3a332c;">Copy link</button><span class="ad-tip">Free &mdash; best channel for residential cleaning</span></div>

                <div class="ad-row"><a class="btn" href="https://www.thumbtack.com/pro/" target="_blank" rel="noopener noreferrer" style="background:#009FD9;">Thumbtack</a><button class="btn copy-src" data-src="thumbtack" style="background:#e9e4de;color:#3a332c;">Copy link</button><span class="ad-tip">Pay per lead &mdash; worth a test</span></div>

                <div class="ad-row"><a class="btn" href="https://www.instagram.com/" target="_blank" rel="noopener noreferrer" style="background:#C13584;">Instagram</a><button class="btn copy-src" data-src="instagram" style="background:#e9e4de;color:#3a332c;">Copy link</button><span class="ad-tip">Post before/after photos</span></div>

                <div class="ad-row"><a class="btn" href="https://biz.yelp.com/" target="_blank" rel="noopener noreferrer" style="background:#D32323;">Yelp</a><button class="btn copy-src" data-src="yelp" style="background:#e9e4de;color:#3a332c;">Copy link</button><span class="ad-tip">Claim the free listing; skip the paid ads</span></div>

                <div class="ad-row"><a class="btn" href="https://ads.tiktok.com/" target="_blank" rel="noopener noreferrer" style="background:#010101;">TikTok</a><button class="btn copy-src" data-src="tiktok" style="background:#e9e4de;color:#3a332c;">Copy link</button><span class="ad-tip">Better for hiring than for customers</span></div>

                <div class="ad-row"><a class="btn" href="https://forbusiness.snapchat.com/" target="_blank" rel="noopener noreferrer" style="background:#FFFC00;">Snapchat</a><button class="btn copy-src" data-src="snapchat" style="background:#e9e4de;color:#3a332c;">Copy link</button><span class="ad-tip">Better for hiring than for customers</span></div>

                <div class="ad-row"><a class="btn" href="https://ads.x.com/" target="_blank" rel="noopener noreferrer" style="background:#000000;">X</a><button class="btn copy-src" data-src="x" style="background:#e9e4de;color:#3a332c;">Copy link</button><span class="ad-tip">Better for hiring than for customers</span></div>

                <div class="ad-row"><a class="btn" href="https://teams.microsoft.com" target="_blank" rel="noopener noreferrer" style="background:#6264A7;">Teams</a><span class="ad-tip">Team communication</span></div>

                <p class="form-note" id="copied-msg" style="display:none;color:#1d9e75;font-weight:600;margin-top:10px;">Link copied &mdash; paste it into your ad.</p>
            </div>
            <style>
              .ad-row{{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:8px;}}
              .ad-row .btn{{min-width:110px;text-align:center;}}
              .ad-tip{{font-size:12px;color:#8a7f76;}}
            </style>
            <script>
            document.addEventListener('click', function(e){{
              var b = e.target.closest('.copy-src');
              if(!b) return;
              var SHORTS = {{facebook:'/fb', nextdoor:'/nd', instagram:'/ig', craigslist:'/cl', tiktok:'/tt', thumbtack:'/tb', yelp:'/yelp', snapchat:'/sc', x:'/x'}};
              var src = b.getAttribute('data-src');
              var url = window.location.origin + (SHORTS[src] || ('/quote?utm_source=' + src));
              var done = function(){{
                var m = document.getElementById('copied-msg');
                m.textContent = 'Copied: ' + url;
                m.style.display = 'block';
                b.textContent = 'Copied!';
                setTimeout(function(){{ b.textContent = 'Copy link'; }}, 1800);
              }};
              if(navigator.clipboard && navigator.clipboard.writeText){{
                navigator.clipboard.writeText(url).then(done, function(){{ window.prompt('Copy this link:', url); }});
              }} else {{
                window.prompt('Copy this link:', url);
              }}
            }});
            </script>

        </div>
    </div>
    '''
    return html

@app.route('/staff')
@login_required
def staff_list():
    from flask import request
    market = request.args.get('market', 'all')

    conn = get_db()
    cursor = conn.cursor()

    if market == 'lv':
        cursor.execute('''
            SELECT candidates.*,
                    trainees.id as trainee_id,
                    trainees.hired_date,
                    trainees.access_code
            FROM candidates
            LEFT JOIN trainees ON trainees.candidate_id = candidates.id
            LEFT JOIN jobs ON candidates.job_id = jobs.id
            WHERE candidates.status IN ('Active', 'Scheduling')
            AND jobs.location LIKE %s
            ORDER BY candidates.first_name ASC
        ''', ('%Las Vegas%',))
        market_label = 'Las Vegas, NV'
    elif market == 'slc':
        cursor.execute('''
            SELECT candidates.*,
                    trainees.id as trainee_id,
                    trainees.hired_date,
                    trainees.access_code
            FROM candidates
            LEFT JOIN trainees ON trainees.candidate_id = candidates.id
            LEFT JOIN jobs ON candidates.job_id = jobs.id
            WHERE candidates.status IN ('Active', 'Scheduling')
            AND jobs.location LIKE %s
            ORDER BY candidates.first_name ASC
        ''', ('%Salt Lake%',))
        market_label = 'Salt Lake City, UT'
    else:
        cursor.execute('''
            SELECT candidates.*,
                    trainees.id as trainee_id,
                    trainees.hired_date,
                    trainees.access_code
            FROM candidates
            LEFT JOIN trainees ON trainees.candidate_id = candidates.id
            WHERE candidates.status IN ('Active', 'Scheduling')
            ORDER BY candidates.first_name ASC
        ''')
        market_label = 'All Markets'
    staff = cursor.fetchall()

    # Get certification status for each trainee
    cursor.execute('''
        SELECT training_modules.required, module_progress.trainee_id, module_progress.passed
        FROM training_modules
        LEFT JOIN module_progress ON module_progress.module_id = training_modules.id
    ''')
    progress_rows = cursor.fetchall()
    conn.close()

    # Build cert map: trainee_id -> certified bool
    from collections import defaultdict
    required_total = sum(1 for r in progress_rows if r['required'])
    passed_by_trainee = defaultdict(int)
    for r in progress_rows:
        if r['required'] and r['passed'] and r['trainee_id']:
            passed_by_trainee[r['trainee_id']] += 1

    html = STYLE + admin_nav()
    market_links = '<div style="margin-bottom:15px;"><a href="/staff" style="margin-right:10px;color:#3498db;font-weight:bold;">All</a> <a href="/staff?market=lv" style="margin-right:10px;color:#8e44ad;">Las Vegas</a> <a href="/staff?market=slc" style="color:#8e44ad;">Salt Lake City</a></div>'
    html += f'<h1>Staff &mdash; {market_label}</h1>'
    html += market_links
    html += '<p><a class="btn btn-success" href="/employee/new">+ Add Employee</a> <a class="btn" href="/staff/evaluate" style="background:#2c3e50;">&#128202; Evaluate Crew</a></p>  <!--staff-add-->'
    html += '<p class="form-note">Showing Active and Scheduling crew members only. '
    html += '<a href="/applications">View all applicants &rarr;</a></p>'

    if not staff:
        html += '<div class="info"><p>No active staff yet. Hire someone from <a href="/applications">Applications</a> and move them to Active status.</p></div>'
        return html

    html += '<div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(280px,1fr));gap:1rem;margin-top:1rem;">'
    for s in staff:
        name = s['first_name'] + ' ' + s['last_name']
        status = s['status'] or 'Active'
        status_color = '#27ae60' if status == 'Active' else '#3498db'
        phone = s['phone'] or 'No phone'
        email = s['email'] or 'No email'
        hired = str(s['hired_date'])[:10] if s.get('hired_date') else 'Unknown'

        # STAFF_CONTACT_BTNS_V1
        _sp = s['phone']
        _se = s['email']
        contact_btns = ''
        if _sp:
            contact_btns += f'<a class="btn" href="tel:{_sp}" style="font-size:12px;padding:4px 10px;background:#17a2b8;">Call</a> '
            contact_btns += f'<a class="btn" href="sms:{_sp}" style="font-size:12px;padding:4px 10px;background:#6f42c1;">Text</a> '
        if _se:
            contact_btns += f'<a class="btn" href="https://mail.google.com/mail/?view=cm&fs=1&to={_se}" target="_blank" style="font-size:12px;padding:4px 10px;background:#fd7e14;">Email</a>'
        if not contact_btns:
            contact_btns = '<span style="font-size:12px;color:#999;">No contact info on file</span>'
        _statuses = ['Applied','Reviewing','Vetted','Hired','Onboarding','Training','Active','Scheduling']
        _opts = ''.join(f'<option value="{st}" {"selected" if (s.get("status")==st) else ""}>{st}</option>' for st in _statuses)
        status_select = f'<form method="POST" action="/update-status/{s["id"]}" style="display:inline-block;margin-left:6px;box-shadow:none;padding:0;background:none;"><input type="hidden" name="next" value="/staff"><select name="status" onchange="this.form.submit()" style="padding:4px 8px;border-radius:4px;border:1px solid #ccc;font-size:12px;">{_opts}</select></form>'

        # Certification badge
        if s['trainee_id']:
            passed = passed_by_trainee.get(s['trainee_id'], 0)
            if required_total > 0 and passed >= required_total:
                cert_badge = '<span style="background:#27ae60;color:white;padding:2px 8px;border-radius:4px;font-size:11px;font-weight:bold;">CERTIFIED</span>'
            else:
                cert_badge = f'<span style="background:#f39c12;color:white;padding:2px 8px;border-radius:4px;font-size:11px;">{passed}/{required_total} modules</span>'
            trainee_link = f'<a class="btn" href="/trainee/{s["trainee_id"]}" style="font-size:12px;padding:4px 10px;">Training Record</a>'
        else:
            cert_badge = '<span style="background:#95a5a6;color:white;padding:2px 8px;border-radius:4px;font-size:11px;">No training record</span>'
            trainee_link = ''

        html += f'''
        <div class="application" style="margin:0;">
            <h2 style="margin-bottom:6px;">{name}</h2>
            <p style="margin:4px 0;">
                <span style="background:{status_color};color:white;padding:2px 8px;border-radius:4px;font-size:12px;font-weight:bold;">{status}</span>
                &nbsp;{cert_badge}
            </p>
            <p style="margin:8px 0 4px 0;font-size:13px;">
                <strong>Phone:</strong> {phone}
            </p>
            <p style="margin:4px 0;font-size:13px;">
                <strong>Email:</strong> {email}
            </p>
            <p style="margin:4px 0;font-size:13px;color:#888;">
                Hired: {hired}
            </p>
            <div style="margin-top:10px;">
                {contact_btns}
            </div>
            <div style="margin-top:8px;">
                <a class="btn" href="/staff/{s["id"]}" style="font-size:12px;padding:4px 10px;">View Full Info</a>
                {trainee_link}
                {status_select}
            </div>
        </div>
        '''
    html += '</div>'
    _ic = get_db(); _icur = _ic.cursor()
    try:
        _icur.execute("SELECT id, first_name, last_name FROM candidates WHERE status = 'Inactive' ORDER BY first_name")
        _inactive = _icur.fetchall()
    except Exception:
        _inactive = []
    _ic.close()
    if _inactive:
        html += '<h2 style="margin-top:24px;color:#7f8c8d;">Former / Inactive</h2>'
        html += '<p class="form-note">Removed from active crew. All records kept. Reactivate to add them back.</p>'
        for _e in _inactive:
            html += ('<div style="border:1px solid #eee;border-radius:6px;padding:8px 12px;margin-bottom:6px;">'
                     + _e["first_name"] + ' ' + _e["last_name"] + ' &nbsp; '
                     '<a class="btn" href="/staff/' + str(_e["id"]) + '" style="font-size:12px;padding:3px 9px;">View</a> '
                     '<form method="POST" action="/employee/' + str(_e["id"]) + '/reactivate" style="display:inline;background:none;box-shadow:none;padding:0;">'
                     '<button type="submit" class="btn btn-success" style="font-size:12px;padding:3px 9px;">Reactivate</button></form>'
                     '</div>')
    return html


@app.route('/staff/<int:candidate_id>')
@login_required
def staff_detail(candidate_id):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT candidates.*, jobs.title as job_title
        FROM candidates
        LEFT JOIN jobs ON candidates.job_id = jobs.id
        WHERE candidates.id = %s
    """, (candidate_id,))
    c = cursor.fetchone()
    if not c:
        conn.close()
        return STYLE + admin_nav() + '<h1>Staff</h1><div class="info"><p>No such staff member. <a href="/staff">Back to Staff</a></p></div>'

    cursor.execute("SELECT * FROM trainees WHERE candidate_id = %s ORDER BY id DESC LIMIT 1", (candidate_id,))
    tr = cursor.fetchone()

    interview = None
    try:
        cursor.execute("SELECT * FROM phone_interviews WHERE candidate_id = %s ORDER BY id DESC LIMIT 1", (candidate_id,))
        interview = cursor.fetchone()
    except Exception:
        interview = None

    modules = []
    if tr:
        try:
            cursor.execute("""
                SELECT training_modules.title AS title,
                       training_modules.required AS required,
                       module_progress.passed AS passed,
                       module_progress.score AS score,
                       module_progress.attempts AS attempts,
                       module_progress.completed_date AS completed_date
                FROM training_modules
                LEFT JOIN module_progress
                       ON module_progress.module_id = training_modules.id
                      AND module_progress.trainee_id = %s
                ORDER BY training_modules.id
            """, (tr["id"],))
            modules = cursor.fetchall()
        except Exception:
            modules = []
    conn.close()

    name = (c["first_name"] or "") + " " + (c["last_name"] or "")
    status = c.get("status") or "Active"
    _sp = c["phone"]
    _se = c["email"]
    contact_btns = ""
    if _sp:
        contact_btns += f'<a class="btn" href="tel:{_sp}" style="background:#17a2b8;">Call</a> '
        contact_btns += f'<a class="btn" href="sms:{_sp}" style="background:#6f42c1;">Text</a> '
    if _se:
        contact_btns += f'<a class="btn" href="https://mail.google.com/mail/?view=cm&fs=1&to={_se}" target="_blank" style="background:#fd7e14;">Email</a>'

    docs = ""
    if c["resume_filename"]:
        _r = c["resume_filename"]
        _rhref = _r if str(_r).startswith("http") else "/resume/" + str(_r)
        docs += f'<a class="btn" href="{_rhref}" target="_blank">View Resume</a> '
    else:
        docs += '<span style="color:#999;">No resume on file</span> '
    if c["license_filename"]:
        docs += f'<a class="btn" href="/resume/{c["license_filename"]}" target="_blank">View Driver&#39;s License</a>'

    score = c["score"] if c["score"] is not None else 0
    tech_level = c["tech_level"] if c["tech_level"] is not None else "Not answered"

    html = STYLE + admin_nav()
    html += '<p style="margin:0 0 8px 0;"><a href="/staff">&larr; Back to Staff</a></p>'
    html += f'<h1 style="margin-bottom:4px;">{name}</h1>'
    html += f'<p style="margin:2px 0 12px 0;"><span style="background:#27ae60;color:white;padding:2px 10px;border-radius:4px;font-size:13px;font-weight:bold;">{status}</span> '
    html += f'<span class="score-badge {score_class(score)}">App Score: {score}/100</span></p>'
    html += f'<p style="margin:8px 0;">{contact_btns}</p>'
    html += "<script>function empDeact(){return confirm('Remove from active crew? Their records are kept.');}function empDel(){return confirm('PERMANENTLY delete this person and ALL their records (hours, pay)? This cannot be undone.');}</script>"
    _isinactive = (str(status).lower() == 'inactive')
    html += '<div style="margin:6px 0 14px;padding:8px 0;border-top:1px solid #eee;">'
    if _isinactive:
        html += f'<form method="POST" action="/employee/{candidate_id}/reactivate" style="display:inline;background:none;box-shadow:none;padding:0;"><button type="submit" class="btn btn-success" style="font-size:12px;">Reactivate Employee</button></form> '
    else:
        html += f'<form method="POST" action="/employee/{candidate_id}/deactivate" style="display:inline;background:none;box-shadow:none;padding:0;" onsubmit="return empDeact();"><button type="submit" class="btn" style="font-size:12px;background:#e67e22;">Remove from Crew</button></form> '
    html += f'<form method="POST" action="/employee/{candidate_id}/delete" style="display:inline;background:none;box-shadow:none;padding:0;" onsubmit="return empDel();"><button type="submit" class="btn btn-danger" style="font-size:12px;">Delete Permanently</button></form>'
    html += '</div>'

    html += '<div class="application" style="margin-top:12px;"><h2>Application</h2>'
    html += f'<p><strong>Position:</strong> {c.get("job_title") or "N/A"}</p>'
    html += f'<p><strong>Email:</strong> {c["email"] or "&mdash;"}</p>'
    html += f'<p><strong>Phone:</strong> {c["phone"] or "&mdash;"}</p>'
    html += f'<p><strong>Applied:</strong> {c["applied_date"]}</p>'
    html += f'<p style="margin-top:10px;">{docs}</p>'
    html += '<div class="screening-section"><h3>Screening Answers</h3>'
    html += f'<div class="answer-row"><strong>Comfortable cleaning toilets/bathrooms:</strong> {yes_no(c["ok_toilets"])}</div>'
    html += f'<div class="answer-row"><strong>Able to kneel for hand-towel cleaning:</strong> {yes_no(c["ok_kneel"])}</div>'
    html += f'<div class="answer-row"><strong>18 or older:</strong> {yes_no(c["ok_adult"])}</div>'
    html += f'<div class="answer-row"><strong>Can pass background check:</strong> {yes_no(c["ok_background"])}</div>'
    html += f'<div class="answer-row"><strong>Can work in a team AND individually:</strong> {yes_no(c["ok_teamwork"])}</div>'
    html += f'<div class="answer-row"><strong>Available 15-20 hrs/week part-time:</strong> {yes_no(c["ok_parttime"])}</div>'
    html += f'<div class="answer-row"><strong>Tech/internet comfort (1-5):</strong> {tech_level}</div>'
    html += f'<div class="answer-row"><strong>Has own transportation:</strong> {yes_no(c["has_transportation"])}</div>'
    html += f'<div class="answer-row"><strong>Has own cleaning supplies:</strong> {yes_no(c["has_supplies"])}</div>'
    html += '</div></div>'

    html += '<div class="application" style="margin-top:12px;"><h2>Phone Interview</h2>'
    if interview and interview.get("total_score") is not None:
        _iv = interview["total_score"]
        html += f'<p><span class="score-badge {score_class(_iv)}">Interview: {_iv}/100</span></p>'
        if interview.get("recommendation"):
            html += f'<p><strong>Recommendation:</strong> {interview["recommendation"]}</p>'
        if interview.get("interview_date"):
            html += f'<p><strong>Date:</strong> {interview["interview_date"]}</p>'
        if interview.get("notes"):
            html += f'<p><strong>Notes:</strong> {interview["notes"]}</p>'
    else:
        html += '<p style="color:#999;">No phone interview recorded.</p>'
    html += f'<p style="margin-top:8px;"><a class="btn" href="/admin/candidate/{candidate_id}/interview" style="background:#2c3e50;">Open Interview Form</a></p>'
    html += '</div>'

    html += '<div class="application" style="margin-top:12px;"><h2>Training &amp; Test Results</h2>'
    if not tr:
        html += '<p style="color:#999;">No training record yet.</p>'
    elif not modules:
        html += '<p style="color:#999;">No training modules found.</p>'
    else:
        html += '<div class="screening-section">'
        for m in modules:
            _title = m["title"]
            _req = ' <span style="color:#e67e22;font-size:11px;">(required)</span>' if m.get("required") else ''
            if m.get("passed"):
                _sc = m.get("score")
                _scs = f' &mdash; {_sc}%' if _sc is not None else ''
                _badge = f'<span style="background:#27ae60;color:white;padding:2px 8px;border-radius:4px;font-size:12px;">PASSED{_scs}</span>'
            elif m.get("attempts"):
                _badge = f'<span style="background:#e74c3c;color:white;padding:2px 8px;border-radius:4px;font-size:12px;">Attempted, not passed ({m.get("attempts")} tries)</span>'
            else:
                _badge = '<span style="background:#95a5a6;color:white;padding:2px 8px;border-radius:4px;font-size:12px;">Not started</span>'
            _done = f' <span style="color:#888;font-size:11px;">{str(m.get("completed_date"))[:10]}</span>' if m.get("completed_date") else ''
            html += f'<div class="answer-row"><strong>{_title}</strong>{_req} &nbsp; {_badge}{_done}</div>'
        html += '</div>'
    if tr:
        html += f'<p style="margin-top:8px;"><a class="btn" href="/trainee/{tr["id"]}" style="font-size:13px;">Full Training Record</a></p>'
    html += '</div>'

    # --- payments / proof of payment ---
    _pc = get_db(); _pcur = _pc.cursor()
    _pcur.execute("""
        CREATE TABLE IF NOT EXISTS payroll_payments (
            id INT AUTO_INCREMENT PRIMARY KEY,
            candidate_id INT,
            period_start DATE, period_end DATE,
            amount_paid DECIMAL(9,2), pay_date DATE,
            method VARCHAR(40), proof_url VARCHAR(500), notes VARCHAR(500),
            created_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    _pc.commit()
    _pcur.execute("SELECT * FROM payroll_payments WHERE candidate_id=%s ORDER BY pay_date DESC, id DESC", (candidate_id,))
    _pays = _pcur.fetchall()
    _pc.close()
    html += '<div class="application" style="margin-top:12px;"><h2>Payments &amp; Proof</h2>'
    if _pays:
        html += '<table style="width:100%;border-collapse:collapse;font-size:13px;margin-bottom:10px;">'
        html += '<tr style="background:#ecf0f1;"><th style="padding:6px;text-align:left;">Date</th><th>Amount</th><th>Method</th><th>Period</th><th>Proof</th></tr>'
        for _p in _pays:
            _amt = ('$%.2f' % float(_p["amount_paid"])) if _p.get("amount_paid") is not None else '-'
            _per = (str(_p["period_start"]) + ' to ' + str(_p["period_end"])) if _p.get("period_start") else '-'
            _proof = ('<a href="' + str(_p["proof_url"]) + '" target="_blank">View</a>') if _p.get("proof_url") else '<span style="color:#bbb;">none</span>'
            html += ('<tr style="border-bottom:1px solid #eee;"><td style="padding:6px;">' + str(_p.get("pay_date") or '-') + '</td>'
                     '<td style="text-align:right;">' + _amt + '</td>'
                     '<td style="text-align:center;">' + str(_p.get("method") or '-') + '</td>'
                     '<td style="font-size:11px;">' + _per + '</td>'
                     '<td style="text-align:center;">' + _proof + '</td></tr>')
        html += '</table>'
    else:
        html += '<p style="color:#999;">No payments logged yet.</p>'
    html += '<h3 style="margin:8px 0 4px;">Log a payment</h3>'
    html += '<form method="POST" action="/employee/' + str(candidate_id) + '/payment" enctype="multipart/form-data" style="max-width:460px;">'
    html += '<p><label>Amount paid $<input type="number" step="0.01" min="0" name="amount_paid" required style="width:110px;padding:6px;"></label> &nbsp; '
    html += '<label>Date <input type="date" name="pay_date" required style="padding:6px;"></label></p>'
    html += '<p><label>Method <select name="method" style="padding:6px;"><option>Check</option><option>Zelle</option><option>Venmo</option><option>Cash</option><option>Direct deposit</option><option>Other</option></select></label></p>'
    html += '<p><label>Pay period (optional): <input type="date" name="period_start" style="padding:6px;"> to <input type="date" name="period_end" style="padding:6px;"></label></p>'
    html += '<p><label>Proof (check photo, screenshot, or PDF):<br><input type="file" name="proof" accept="image/*,application/pdf"></label></p>'
    html += '<p><label>Notes:<br><input type="text" name="notes" style="width:100%;padding:6px;"></label></p>'
    html += '<button class="btn btn-success" type="submit">Save Payment</button>'
    html += '</form></div>'

    return html


@app.route('/staff/evaluate')
@login_required
def staff_evaluate():
    import datetime as _dt
    from collections import defaultdict
    conn = get_db(); cursor = conn.cursor()

    cursor.execute("""
        SELECT trainees.id AS tid, candidates.id AS cid,
               candidates.first_name AS fn, candidates.last_name AS ln,
               candidates.status AS status, candidates.score AS app_score
        FROM trainees JOIN candidates ON trainees.candidate_id = candidates.id
        ORDER BY candidates.first_name
    """)
    crew = cursor.fetchall()

    cursor.execute("SELECT id, required FROM training_modules")
    tm = cursor.fetchall()
    req_total = sum(1 for r in tm if r["required"])

    try:
        cursor.execute("""
            SELECT mp.trainee_id AS tid, mp.passed AS passed, mp.attempts AS attempts,
                   mp.score AS score, tmod.required AS required
            FROM module_progress mp JOIN training_modules tmod ON tmod.id = mp.module_id
        """)
        mp_rows = cursor.fetchall()
    except Exception:
        cursor.execute("""
            SELECT mp.trainee_id AS tid, mp.passed AS passed, mp.attempts AS attempts,
                   tmod.required AS required
            FROM module_progress mp JOIN training_modules tmod ON tmod.id = mp.module_id
        """)
        mp_rows = cursor.fetchall()

    req_passed = defaultdict(int)
    scores = defaultdict(list)
    for r in mp_rows:
        if r.get("required") and r.get("passed") and r.get("tid"):
            req_passed[r["tid"]] += 1
        if r.get("passed") and r.get("score") is not None:
            try:
                scores[r["tid"]].append(float(r["score"]))
            except Exception:
                pass

    interview = {}
    try:
        cursor.execute("SELECT candidate_id AS cid, MAX(total_score) AS iv FROM phone_interviews GROUP BY candidate_id")
        for r in cursor.fetchall():
            interview[r["cid"]] = r["iv"]
    except Exception:
        pass

    last_in = {}
    try:
        cursor.execute("SELECT candidate_id AS cid, MAX(clock_in) AS li FROM time_punches GROUP BY candidate_id")
        for r in cursor.fetchall():
            last_in[r["cid"]] = r["li"]
    except Exception:
        pass

    hrs7 = defaultdict(float); hrs30 = defaultdict(float)
    now = _dt.datetime.now()
    cutoff30 = now - _dt.timedelta(days=30)
    cutoff7 = now - _dt.timedelta(days=7)
    try:
        cursor.execute("SELECT candidate_id AS cid, clock_in, clock_out FROM time_punches WHERE clock_out IS NOT NULL AND clock_in >= %s", (cutoff30,))
        for r in cursor.fetchall():
            ci = r["clock_in"]; co = r["clock_out"]
            if not ci or not co:
                continue
            h = (co - ci).total_seconds() / 3600.0
            hrs30[r["cid"]] += h
            if ci >= cutoff7:
                hrs7[r["cid"]] += h
    except Exception:
        pass
    docs_signed = defaultdict(int); docs_total = defaultdict(int); bg_ok = {}
    try:
        cursor.execute("SELECT td.trainee_id AS tid, td.status AS status, d.title AS title FROM trainee_documents td JOIN documents d ON d.id = td.document_id")
        for r in cursor.fetchall():
            _t = r.get("tid")
            if _t is None:
                continue
            docs_total[_t] += 1
            if (r.get("status") or "") in ("signed", "verified"):
                docs_signed[_t] += 1
                if "background" in (r.get("title") or "").lower():
                    bg_ok[_t] = True
    except Exception:
        pass
    paid_total = defaultdict(float); paid_30 = defaultdict(float); paid_7 = {}; last_pay = {}
    _c30 = cutoff30.date(); _c7 = cutoff7.date()
    try:
        cursor.execute("SELECT candidate_id AS cid, amount_paid AS amt, pay_date AS pd FROM payroll_payments")
        for r in cursor.fetchall():
            _cd = r.get("cid")
            if _cd is None:
                continue
            _amt = float(r["amt"]) if r.get("amt") is not None else 0.0
            paid_total[_cd] += _amt
            _pd = r.get("pd"); _d = None
            try:
                if hasattr(_pd, "date"):
                    _d = _pd.date()
                elif isinstance(_pd, _dt.date):
                    _d = _pd
                elif _pd:
                    _d = _dt.date.fromisoformat(str(_pd)[:10])
            except Exception:
                _d = None
            if _d:
                if (_cd not in last_pay) or (_d > last_pay[_cd]):
                    last_pay[_cd] = _d
                if _d >= _c30:
                    paid_30[_cd] += _amt
                if _d >= _c7:
                    paid_7[_cd] = True
    except Exception:
        pass
    conn.close()

    rows = []
    for c in crew:
        tid = c["tid"]; cid = c["cid"]
        rp = req_passed.get(tid, 0)
        certified = (req_total > 0 and rp >= req_total)
        sc = scores.get(tid, [])
        avg = round(sum(sc) / len(sc)) if sc else None
        h7 = round(hrs7.get(cid, 0.0), 1)
        h30 = round(hrs30.get(cid, 0.0), 1)
        worked7 = (h7 > 0) or bool(paid_7.get(cid))
        worked30 = (h30 > 0) or (paid_30.get(cid, 0) > 0)
        if worked7:
            flag, fc = "Working this week", "#1e8449"
        elif worked30:
            flag, fc = "Active this month", "#17a2b8"
        elif certified:
            flag, fc = "Certified – idle", "#e67e22"
        elif rp > 0:
            flag, fc = "In training", "#f39c12"
        else:
            flag, fc = "No activity", "#c0392b"
        rows.append({
            "name": (c["fn"] or "") + " " + (c["ln"] or ""), "cid": cid,
            "status": c["status"] or "", "rp": rp, "cert": certified, "avg": avg,
            "iv": interview.get(cid), "app": c["app_score"],
            "h7": h7, "h30": h30, "last": last_in.get(cid),
            "ds": docs_signed.get(tid, 0), "dt": docs_total.get(tid, 0), "bg": bg_ok.get(tid, False),
            "paid30": round(paid_30.get(cid, 0), 2), "lastpay": last_pay.get(cid), "worked7": worked7,
            "flag": flag, "fc": fc, "sort_flag": (0 if worked7 else 1 if worked30 else 2 if certified else 3 if rp > 0 else 4),
        })
    rows.sort(key=lambda r: (r["sort_flag"], -r["h30"], -r["rp"], r["name"].lower()))

    working = sum(1 for r in rows if r.get("worked7"))
    certified_ct = sum(1 for r in rows if r["cert"])
    dead = sum(1 for r in rows if r["flag"] == "No activity")
    bg_cleared = sum(1 for r in rows if r.get("bg"))

    html = STYLE + admin_nav() + '<h1>Crew Evaluation</h1>'
    html += '<p><a class="btn" href="/staff" style="background:#7f8c8d;">&larr; Back to Staff</a></p>'
    html += ('<p style="margin:6px 0 14px;">'
             '<span style="background:#eafaf1;border:1px solid #1e8449;color:#1e8449;padding:4px 12px;border-radius:14px;margin-right:8px;font-weight:600;">' + str(working) + ' worked this week</span>'
             '<span style="background:#eef5f9;border:1px solid #17a2b8;color:#127a8a;padding:4px 12px;border-radius:14px;margin-right:8px;font-weight:600;">' + str(certified_ct) + ' certified</span>'
             '<span style="background:#eafaf1;border:1px solid #1e8449;color:#1e8449;padding:4px 12px;border-radius:14px;margin-right:8px;font-weight:600;">' + str(bg_cleared) + ' background cleared</span>'
             '<span style="background:#fdecea;border:1px solid #c0392b;color:#c0392b;padding:4px 12px;border-radius:14px;font-weight:600;">' + str(dead) + ' no activity</span>'
             ' &nbsp; <span style="color:#888;">' + str(len(rows)) + ' total on the roster</span></p>')

    if not rows:
        html += '<p style="color:#999;">No staff or trainees on file yet.</p>'
        return html

    html += '<div style="overflow-x:auto;"><table style="width:100%;border-collapse:collapse;font-size:13px;min-width:820px;">'
    html += ('<tr style="background:#2c3e50;color:#fff;">'
             '<th style="padding:7px;text-align:left;">Employee</th>'
             '<th style="padding:7px;">Evaluation</th>'
             '<th style="padding:7px;">Status</th>'
             '<th style="padding:7px;">Training</th>'
             '<th style="padding:7px;">Test avg</th>'
             '<th style="padding:7px;">Interview</th>'
             '<th style="padding:7px;">Hrs 7d</th>'
             '<th style="padding:7px;">Hrs 30d</th>'
             '<th style="padding:7px;">Paid 30d</th>'
             '<th style="padding:7px;">Docs</th>'
             '<th style="padding:7px;">Last active</th></tr>')
    for r in rows:
        cert_txt = ('<span style="color:#1e8449;font-weight:600;">Certified</span>' if r["cert"]
                    else (str(r["rp"]) + "/" + str(req_total) + " modules"))
        avg_txt = (str(r["avg"]) + "%") if r["avg"] is not None else "&mdash;"
        iv_txt = (str(r["iv"]) + "/100") if r["iv"] is not None else "&mdash;"
        _lc = r["last"]
        try:
            _lc = _lc.date() if hasattr(_lc, "date") else _lc
        except Exception:
            pass
        _lp = r.get("lastpay")
        _la = None
        for _x in (_lc, _lp):
            if _x is not None and (_la is None or _x > _la):
                _la = _x
        last_txt = str(_la)[:10] if _la else '<span style="color:#c0392b;">never</span>'
        if r["dt"]:
            docs_txt = ('<span style="color:#1e8449;font-weight:600;">' if (r["ds"] >= r["dt"]) else '<span style="color:#e67e22;">') + str(r["ds"]) + '/' + str(r["dt"]) + '</span>'
            if r["bg"]:
                docs_txt += ' <span style="background:#1e8449;color:#fff;padding:1px 5px;border-radius:8px;font-size:10px;">BG</span>'
        else:
            docs_txt = '<span style="color:#bbb;">&mdash;</span>'
        h7c = "#1e8449" if r["h7"] > 0 else "#bbb"
        html += ('<tr style="border-bottom:1px solid #eee;">'
                 '<td style="padding:7px;"><a href="/staff/' + str(r["cid"]) + '">' + r["name"] + '</a></td>'
                 '<td style="padding:7px;text-align:center;"><span style="background:' + r["fc"] + ';color:#fff;padding:2px 8px;border-radius:10px;font-size:11px;white-space:nowrap;">' + r["flag"] + '</span></td>'
                 '<td style="padding:7px;text-align:center;">' + r["status"] + '</td>'
                 '<td style="padding:7px;text-align:center;">' + cert_txt + '</td>'
                 '<td style="padding:7px;text-align:center;">' + avg_txt + '</td>'
                 '<td style="padding:7px;text-align:center;">' + iv_txt + '</td>'
                 '<td style="padding:7px;text-align:right;color:' + h7c + ';font-weight:600;">' + ("%.1f" % r["h7"]) + '</td>'
                 '<td style="padding:7px;text-align:right;">' + ("%.1f" % r["h30"]) + '</td>'
                 '<td style="padding:7px;text-align:right;">' + (('$%.0f' % r["paid30"]) if r["paid30"] else '<span style="color:#bbb;">&mdash;</span>') + '</td>'
                 '<td style="padding:7px;text-align:center;font-size:12px;">' + docs_txt + '</td>'
                 '<td style="padding:7px;text-align:center;font-size:12px;">' + last_txt + '</td></tr>')
    html += '</table></div>'
    html += '<p class="form-note" style="margin-top:10px;">Sorted by who is actually working. &ldquo;No activity&rdquo; = has never clocked in, been paid, or made training progress &mdash; your first candidates to re-engage or cut.</p>'
    return html


@app.route('/applications')
@login_required
def view_applications():
    from flask import request
    market = request.args.get('market', '')

    # ── Market picker ───────────────────────────────────────────────────────
    if not market:
        picker_html = STYLE + admin_nav() + '''
        <style>
        .mkt-pick { display:flex; gap:2rem; justify-content:center; margin:4rem auto; max-width:600px; }
        .mkt-card { flex:1; display:flex; flex-direction:column; align-items:center; justify-content:center;
                    background:#fff; border:2px solid #e0e0e0; border-radius:14px; padding:2.5rem 1.5rem;
                    text-decoration:none; color:#222; transition:box-shadow .2s,border-color .2s; }
        .mkt-card:hover { box-shadow:0 4px 18px rgba(0,0,0,.13); border-color:#3498db; }
        .mkt-icon { font-size:3rem; margin-bottom:.75rem; }
        .mkt-card b { font-size:1.25rem; }
        .mkt-card span { font-size:.9rem; color:#666; margin-top:.3rem; }
        </style>
        <h1 style="text-align:center;margin-top:2rem;">Job Applications</h1>
        <p style="text-align:center;color:#666;">Choose a market to view applicants:</p>
        <div class="mkt-pick">
            <a class="mkt-card" href="/applications?market=lv">
                <div class="mkt-icon">&#127961;</div>
                <b>Las Vegas, NV</b>
                <span>Nevada market</span>
            </a>
            <a class="mkt-card" href="/applications?market=slc">
                <div class="mkt-icon">&#9968;</div>
                <b>Salt Lake City, UT</b>
                <span>Utah market</span>
            </a>
        </div>
        '''
        return picker_html

    # ── Market filter ───────────────────────────────────────────────────────
    if market == 'lv':
        loc_filter = "AND jobs.location LIKE '%Las Vegas%'"
        market_label = 'Las Vegas, NV'
        other_market = 'slc'
        other_label = 'Salt Lake City'
    else:
        loc_filter = "AND jobs.location LIKE '%Salt Lake%'"
        market_label = 'Salt Lake City, UT'
        other_market = 'lv'
        other_label = 'Las Vegas'

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(f'''
        SELECT candidates.*, jobs.title as job_title
        FROM candidates
        LEFT JOIN jobs ON candidates.job_id = jobs.id
        WHERE (candidates.status IS NULL OR candidates.status NOT IN ('Active', 'Scheduling', 'Archived'))
        {loc_filter}
        ORDER BY candidates.flagged ASC, candidates.score DESC, candidates.applied_date DESC
    ''')
    apps = cursor.fetchall()
    interview_scores = {}
    try:
        cursor.execute("CREATE TABLE IF NOT EXISTS phone_interviews (id INT AUTO_INCREMENT PRIMARY KEY, candidate_id INT NOT NULL, interviewer VARCHAR(150), interview_date DATE, answers TEXT, scores TEXT, total_score INT, recommendation VARCHAR(50), notes TEXT, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)")
        conn.commit()
        cursor.execute("SELECT candidate_id, total_score FROM phone_interviews")
        for _ir in cursor.fetchall():
            interview_scores[_ir['candidate_id']] = _ir['total_score']
    except Exception:
        interview_scores = {}
    conn.close()

    html = STYLE + admin_nav() + f'<h1>Job Applications &mdash; {market_label}</h1>'
    html += f'<p class="form-note">Sorted by: not flagged first, then highest score, then newest. &nbsp;|&nbsp; <a href="/applications?market={other_market}">Switch to {other_label}</a></p>'

    if not apps:
        html += '<p>No applications yet.</p>'
    else:
        html += '<form method="POST" action="/applications/bulk-email" id="bulk-email-form">'
        html += '''<div style="background:#f0f4ff;border:1px solid #c0d0f0;border-radius:8px;padding:12px 16px;margin-bottom:16px;display:flex;align-items:center;gap:16px;flex-wrap:wrap;">
          <label style="display:flex;align-items:center;gap:6px;font-weight:600;cursor:pointer;">
            <input type="checkbox" id="select-all-apps" onchange="document.querySelectorAll('.app-check').forEach(c=>c.checked=this.checked)" style="width:16px;height:16px;">
            Select All
          </label>
          <button type="submit" style="background:#2563eb;color:#fff;border:none;border-radius:6px;padding:8px 20px;font-weight:600;cursor:pointer;">&#9993; Send &#8220;Still Interested?&#8221; Email</button>
          <span style="color:#666;font-size:0.9em;">Replies go to nathan@caseyscleaning.com</span>
        </div>
        '''
        for app_row in apps:
            resume_link = ''
            if app_row['resume_filename']:
                resume_link = f'<a class="btn" href="{app_row["resume_filename"] if str(app_row["resume_filename"]).startswith("http") else "/resume/" + app_row["resume_filename"]}" target="_blank">View Resume</a> '

            license_link = ''
            if app_row['license_filename']:
                license_link = f'<a class="btn" href="/resume/{app_row["license_filename"]}" target="_blank">View Driver\'s License</a>'

            _pos = app_row.get('job_title') or 'Cleaner'
            _sms_msg = quote(f"Hi {app_row['first_name']}, this is Nathan with Casey's Cleaning. Thanks for applying for the {_pos} position! I'd like to schedule a quick phone interview - what days and times work best for you this week?")
            _email_subj = quote("Interview Invitation - Casey's Cleaning")
            _email_body = quote(f"Hi {app_row['first_name']},\n\nThank you for applying for the {_pos} position at Casey's Cleaning. We've reviewed your application and would like to schedule a brief phone interview.\n\nPlease reply with two or three days and times that work for you this week, and I'll confirm one.\n\nLooking forward to speaking with you,\nNathan\nCasey's Cleaning")
            contact_html = (
                f'<a class="btn" href="tel:{app_row["phone"]}" style="background:#17a2b8;">Call</a> '
                f'<a class="btn" href="sms:{app_row["phone"]}?&body={_sms_msg}" style="background:#6f42c1;">Text</a> '
                f'<a class="btn" href="https://mail.google.com/mail/?view=cm&fs=1&to={app_row["email"]}&su={_email_subj}&body={_email_body}" target="_blank" style="background:#fd7e14;">Email</a>'
            )
            flag_html = '<span class="flag-badge">FLAGGED</span>' if app_row['flagged'] else ''
            hired_html = '<span class="hired-badge">HIRED</span>' if app_row['hired'] else ''
            score = app_row['score'] if app_row['score'] is not None else 0
            score_html = f'<span class="score-badge {score_class(score)}">Score: {score}/100</span>'
            _iv = interview_scores.get(app_row['id'])
            interview_html = f'<span class="score-badge {score_class(_iv)}">Interview: {_iv}/100</span>' if _iv is not None else ''
            interview_btn = f'<a class="btn" href="/admin/candidate/{app_row["id"]}/interview" style="background:#2c3e50;">Phone Interview</a>'
            flagged_class = ' flagged' if app_row['flagged'] else ''
            tech_level = app_row['tech_level'] if app_row['tech_level'] is not None else 'Not answered'

            hire_button = ''
            if not app_row['hired']:
                hire_button = f'''
                <a href="/hire/{app_row['id']}" onclick="return confirm('Hire this applicant and send training access?')" style="display:inline-block;margin-top:10px;padding:6px 14px;background:#27ae60;color:#fff;border-radius:4px;text-decoration:none;font-size:0.9em;">Hire &amp; Send Training Access</a>
                '''

            html += f'''
            <div class="application{flagged_class}">
                <input type="checkbox" class="app-check" name="candidate_ids" value="{app_row['id']}" style="width:18px;height:18px;margin-right:8px;vertical-align:middle;"><h2>{app_row['first_name']} {app_row['last_name']} {score_html} {interview_html} {flag_html} {hired_html}</h2>
                <p><strong>Position:</strong> {app_row['job_title'] or 'N/A'}</p>
                <p><strong>Email:</strong> {app_row['email']}</p>
                <p><strong>Phone:</strong> {app_row['phone'] or 'Not provided'}</p>
                <p><strong>Applied:</strong> {app_row['applied_date']}</p>
                <div class="screening-section">
                    <h3>Screening Answers</h3>
                    <div class="answer-row"><strong>Comfortable cleaning toilets/bathrooms:</strong> {yes_no(app_row['ok_toilets'])}</div>
                    <div class="answer-row"><strong>Able to kneel for hand-towel cleaning:</strong> {yes_no(app_row['ok_kneel'])}</div>
                    <div class="answer-row"><strong>18 or older:</strong> {yes_no(app_row['ok_adult'])}</div>
                    <div class="answer-row"><strong>Can pass background check:</strong> {yes_no(app_row['ok_background'])}</div>
                    <div class="answer-row"><strong>Can work in a team AND individually:</strong> {yes_no(app_row['ok_teamwork'])}</div>
                    <div class="answer-row"><strong>Available 15-20 hrs/week part-time:</strong> {yes_no(app_row['ok_parttime'])}</div>
                    <div class="answer-row"><strong>Tech/internet comfort (1-5):</strong> {tech_level}</div>
                    <div class="answer-row"><strong>Has own transportation:</strong> {yes_no(app_row['has_transportation'])}</div>
                    <div class="answer-row"><strong>Has own cleaning supplies:</strong> {yes_no(app_row['has_supplies'])}</div>
                </div>
                <p style="margin-top:15px;">{resume_link}{license_link}</p>
                <p style="margin-top:8px;"><strong>Schedule interview:</strong> {contact_html}</p>
                <p style="margin-top:8px;"><strong>Phone interview:</strong> {interview_btn}</p>
                {hire_button}
                <select name="status" onchange="fetch('/update-status/{app_row['id']}',{{method:'POST',headers:{{'Content-Type':'application/x-www-form-urlencoded'}},body:'status='+this.value}}).then(()=>{{}})" style="padding:4px 8px; border-radius:4px; border:1px solid #ccc; font-size:13px;">
                {''.join(f'<option value="{s}" {"selected" if app_row.get("status")==s else ""}>{s}</option>'
                for s in ['Applied','Reviewing','Vetted','Hired','Onboarding','Training','Active','Scheduling'])}
                </select>
                <a href="/delete/{app_row['id']}" onclick="return confirm('Delete this application?')" style="display:inline-block;margin-top:10px;padding:6px 14px;background:#e74c3c;color:#fff;border-radius:4px;text-decoration:none;font-size:0.9em;">Delete</a>
            </div>
            '''
    html += '</form>  <!-- end bulk-email-form -->'

    return html


@app.route('/admin/candidate/<int:candidate_id>/interview', methods=['GET', 'POST'])
@login_required
def candidate_interview(candidate_id):
    import json as _json
    import html as _html
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("CREATE TABLE IF NOT EXISTS phone_interviews (id INT AUTO_INCREMENT PRIMARY KEY, candidate_id INT NOT NULL, interviewer VARCHAR(150), interview_date DATE, answers TEXT, scores TEXT, total_score INT, recommendation VARCHAR(50), notes TEXT, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)")
    conn.commit()

    cursor.execute("SELECT * FROM candidates WHERE id = %s", (candidate_id,))
    cand = cursor.fetchone()
    if not cand:
        conn.close()
        return redirect('/applications')

    questions = [
        ("Experience", "Tell me about your experience in cleaning. How long, and what kinds of spaces?"),
        ("Challenges", "Describe a challenging cleaning situation. How did you handle it and what was the outcome?"),
        ("Cleaning Process", "Walk me through your process for cleaning a room start to finish. How do you make sure nothing gets missed?"),
        ("Products & Tools", "What products and tools do you prefer? Do you have your own supplies and equipment?"),
        ("Learning New Methods", "Are you open to learning and adapting to our specific methods and standards?"),
        ("Teamwork", "Tell me about working with a team. How do you collaborate and coordinate your work?"),
        ("Transportation", "Do you have reliable transportation to different job sites?"),
        ("Quality Control", "How do you feel about supervisors or clients double-checking your work? Give an example of handling feedback."),
        ("Taking Direction", "Describe a time you received direct criticism about your work. How did you respond?"),
        ("Pay Expectations", "What are your hourly rate expectations for this position?"),
    ]

    if request.method == 'POST':
        answers = {}
        scores = {}
        total = 0
        for i in range(1, 11):
            answers[str(i)] = request.form.get('answer_%d' % i, '').strip()
            try:
                sc = int(request.form.get('score_%d' % i, 0) or 0)
            except ValueError:
                sc = 0
            scores[str(i)] = sc
            total += sc
        interviewer = request.form.get('interviewer', '').strip()
        interview_date = request.form.get('interview_date', '').strip() or None
        recommendation = request.form.get('recommendation', '').strip()
        notes = request.form.get('notes', '').strip()

        cursor.execute("SELECT id FROM phone_interviews WHERE candidate_id = %s ORDER BY id DESC LIMIT 1", (candidate_id,))
        existing = cursor.fetchone()
        if existing:
            cursor.execute(
                "UPDATE phone_interviews SET interviewer=%s, interview_date=%s, answers=%s, scores=%s, total_score=%s, recommendation=%s, notes=%s WHERE id=%s",
                (interviewer, interview_date, _json.dumps(answers), _json.dumps(scores), total, recommendation, notes, existing['id'])
            )
        else:
            cursor.execute(
                "INSERT INTO phone_interviews (candidate_id, interviewer, interview_date, answers, scores, total_score, recommendation, notes) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                (candidate_id, interviewer, interview_date, _json.dumps(answers), _json.dumps(scores), total, recommendation, notes)
            )
        conn.commit()
        try:
            _iv_name = None
            _ivc = get_db()
            _ivcur = _ivc.cursor()
            _ivcur.execute("SELECT * FROM candidates WHERE id = %s", (candidate_id,))
            _ivrow = _ivcur.fetchone()
            _ivc.close()
            if _ivrow:
                for _k in ('name','full_name','first_name','applicant_name','email'):
                    try:
                        _v = _ivrow[_k]
                    except Exception:
                        _v = None
                    if _v:
                        _iv_name = _v
                        break
            _iv_cal_sync(candidate_id, _iv_name, interview_date)
        except Exception:
            pass

        conn.close()
        return redirect('/applications')

    cursor.execute("SELECT * FROM phone_interviews WHERE candidate_id = %s ORDER BY id DESC LIMIT 1", (candidate_id,))
    existing = cursor.fetchone()
    conn.close()

    saved_answers, saved_scores = {}, {}
    saved_interviewer = saved_date = saved_rec = saved_notes = ''
    saved_total = None
    if existing:
        try:
            saved_answers = _json.loads(existing['answers']) if existing['answers'] else {}
            saved_scores = _json.loads(existing['scores']) if existing['scores'] else {}
        except Exception:
            saved_answers, saved_scores = {}, {}
        saved_interviewer = existing['interviewer'] or ''
        saved_date = str(existing['interview_date']) if existing['interview_date'] else ''
        saved_rec = existing['recommendation'] or ''
        saved_notes = existing['notes'] or ''
        saved_total = existing['total_score']

    app_score = cand['score'] if cand['score'] is not None else 0
    cand_name = _html.escape("%s %s" % (cand['first_name'], cand['last_name']))

    q_html = ''
    for idx, (qtitle, qtext) in enumerate(questions, start=1):
        ans = _html.escape(saved_answers.get(str(idx), ''))
        sel = saved_scores.get(str(idx), '')
        options = '<option value="">-</option>'
        for n in range(1, 11):
            selected = 'selected' if str(sel) == str(n) else ''
            options += '<option value="%d" %s>%d</option>' % (n, selected, n)
        q_html += (
            '<div class="iv-q">'
            '<h3>%d. %s</h3>'
            '<p class="iv-prompt">%s</p>'
            '<textarea name="answer_%d" rows="3" placeholder="Type their answer during the call...">%s</textarea>'
            '<label>Score (1-10): <select name="score_%d">%s</select></label>'
            '</div>'
        ) % (idx, qtitle, _html.escape(qtext), idx, ans, idx, options)

    total_badge = ''
    if saved_total is not None:
        total_badge = '<span class="score-badge %s">Interview: %s/100</span>' % (score_class(saved_total), saved_total)

    rec_options = ''
    for r in ['', 'Move to next round', 'Reject', 'Need more info']:
        selected = 'selected' if saved_rec == r else ''
        label = r if r else '-- choose --'
        rec_options += '<option value="%s" %s>%s</option>' % (r, selected, label)

    style_block = (
        '<style>'
        '.iv-q { background:#fff; border:1px solid #e0e0e0; border-radius:8px; padding:16px; margin-bottom:14px; }'
        '.iv-q h3 { margin:0 0 4px; }'
        '.iv-prompt { color:#666; font-size:14px; margin:0 0 10px; }'
        '.iv-q textarea { width:100%; padding:8px; border:1px solid #ccc; border-radius:6px; box-sizing:border-box; }'
        '.iv-q label { display:block; margin-top:8px; font-weight:bold; }'
        '.iv-q select { padding:6px; border-radius:6px; border:1px solid #ccc; margin-left:6px; }'
        '.iv-meta { margin-bottom:14px; }'
        '.iv-meta label { margin-right:20px; font-weight:bold; }'
        '.iv-meta input { padding:6px; border-radius:6px; border:1px solid #ccc; margin-left:6px; }'
        '</style>'
    )

    body = STYLE + admin_nav()
    body += '<h1>Phone Interview: %s</h1>' % cand_name
    body += '<p class="form-note">Application score: <span class="score-badge %s">App: %s/100</span> %s</p>' % (score_class(app_score), app_score, total_badge)
    body += '<form method="POST">'
    body += '<div class="iv-meta">'
    body += '<label>Interviewer: <input type="text" name="interviewer" value="%s"></label>' % _html.escape(saved_interviewer)
    body += '<label>Date: <input type="date" name="interview_date" value="%s"></label>' % saved_date
    body += '</div>'
    body += q_html
    body += '<div class="iv-q"><h3>Overall Notes</h3><textarea name="notes" rows="4" placeholder="Overall impression, anything notable...">%s</textarea></div>' % _html.escape(saved_notes)
    body += '<div class="iv-q"><h3>Recommendation</h3><select name="recommendation">%s</select></div>' % rec_options
    body += '<button class="btn btn-success" type="submit">Save Interview</button> '
    body += '<a class="btn" href="/applications">Back to Applications</a>'
    body += '</form>'
    body += style_block
    return body


@app.route('/hire/<int:candidate_id>', methods=['POST'])
@login_required
def hire_candidate(candidate_id):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM candidates WHERE id = %s', (candidate_id,))
    candidate = cursor.fetchone()
    if not candidate:
        conn.close()
        return redirect('/applications')

    cursor.execute('SELECT * FROM trainees WHERE candidate_id = %s', (candidate_id,))
    existing = cursor.fetchone()
    if existing:
        conn.close()
        return redirect(f'/trainee/{existing["id"]}')

    while True:
        code = generate_access_code()
        cursor.execute('SELECT 1 FROM trainees WHERE access_code = %s', (code,))
        if not cursor.fetchone():
            break

    cursor.execute('INSERT INTO trainees (candidate_id, email, access_code) VALUES (%s, %s, %s)',
                   (candidate_id, candidate['email'], code))
    cursor.execute('UPDATE candidates SET hired = 1, status = %s WHERE id = %s',
                   ('Onboarding', candidate_id))
    trainee_id = cursor.lastrowid
    # Auto-assign onboarding documents
    cursor.execute("SELECT id FROM documents WHERE phase='onboarding'")
    onboarding_docs = cursor.fetchall()
    for doc in onboarding_docs:
        try:
            cursor.execute(
                "INSERT IGNORE INTO trainee_documents (trainee_id, document_id, status) VALUES (%s, %s, 'pending')",
                (trainee_id, doc['id'])
            )
        except Exception:
            pass
    conn.commit()
    conn.close()
    return redirect(f'/trainee/{trainee_id}')


@app.route('/update-status/<int:candidate_id>', methods=['POST'])
@login_required
def update_candidate_status(candidate_id):
    status = request.form.get('status', 'Applied')
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('UPDATE candidates SET status=%s WHERE id=%s', (status, candidate_id))
    conn.commit()
    conn.close()
    return redirect(request.form.get('next') or request.referrer or '/applications')

@app.route('/delete/<int:candidate_id>', methods=['POST'])
@login_required
def delete_application(candidate_id):
    conn = get_db()
    cursor = conn.cursor()
    # Delete child rows first to satisfy foreign key constraints
    cursor.execute('DELETE FROM phone_interviews WHERE candidate_id = %s', (candidate_id,))
    # Delete any trainee record linked to this candidate
    cursor.execute('SELECT id FROM trainees WHERE candidate_id = %s', (candidate_id,))
    trainee = cursor.fetchone()
    if trainee:
        tid = trainee['id']
        cursor.execute('DELETE FROM onboarding_signatures WHERE trainee_id = %s', (tid,))
        cursor.execute('DELETE FROM trainee_documents WHERE trainee_id = %s', (tid,))
        cursor.execute('DELETE FROM module_progress WHERE trainee_id = %s', (tid,))
        cursor.execute('DELETE FROM trainees WHERE id = %s', (tid,))
    cursor.execute('DELETE FROM candidates WHERE id = %s', (candidate_id,))
    conn.commit()
    conn.close()
    market = request.args.get('market', '')
    return redirect('/applications' + (f'?market={market}' if market else ''))


@app.route('/post-job', methods=['GET', 'POST'])
@login_required
def post_job():
    if request.method == 'POST':
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute('''INSERT INTO jobs (title, description, pay, location)
                          VALUES (%s, %s, %s, %s)''',
                       (request.form['title'],
                        request.form['description'],
                        request.form['pay'],
                        request.form['location']))
        conn.commit()
        conn.close()
        return redirect('/jobs')

    return STYLE + admin_nav() + '''
    <h1>Post a New Job</h1>
    <form method="POST">
        <label>Job Title:</label>
        <input type="text" name="title" required>
        <label>Pay:</label>
        <input type="text" name="pay" placeholder="e.g. $15-17/hr DOE">
        <label>Location:</label>
        <input type="text" name="location" placeholder="e.g. Las Vegas, NV">
        <label>Description:</label>
        <textarea name="description" rows="5"></textarea>
        <button class="btn" type="submit">Post Job</button>
    </form>
    '''


# ============ APPLY (PUBLIC) ============

@app.route('/apply/<int:job_id>', methods=['GET', 'POST'])
def apply(job_id):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM jobs WHERE id = %s', (job_id,))
    job = cursor.fetchone()

    if request.method == 'POST':
        first_name = request.form['first_name']
        last_name = request.form['last_name']
        email = request.form['email']
        phone = request.form.get('phone', '')

        answers = {
            'ok_toilets': request.form.get('ok_toilets'),
            'ok_kneel': request.form.get('ok_kneel'),
            'ok_adult': request.form.get('ok_adult'),
            'ok_background': request.form.get('ok_background'),
            'ok_teamwork': request.form.get('ok_teamwork'),
            'ok_parttime': request.form.get('ok_parttime'),
            'tech_level': request.form.get('tech_level'),
            'has_transportation': request.form.get('has_transportation'),
            'has_supplies': request.form.get('has_supplies'),
        }

        score, flagged = calculate_score_and_flag(answers)

        resume_filename = None
        if 'resume' in request.files:
            resume_file = request.files['resume']
            if resume_file and resume_file.filename:
                timestamp = str(int(time.time()))
                resume_filename = f"{timestamp}_resume_{resume_file.filename}"
                _up = cloudinary.uploader.upload(resume_file, resource_type="auto", folder="resumes")
                resume_filename = _up.get('secure_url')

        license_filename = None
        if 'license' in request.files:
            license_file = request.files['license']
            if license_file and license_file.filename:
                timestamp = str(int(time.time()))
                license_filename = f"{timestamp}_license_{license_file.filename}"
                license_file.save(os.path.join(UPLOAD_FOLDER, license_filename))

        try:
            tech_int = int(answers['tech_level']) if answers['tech_level'] else None
        except (ValueError, TypeError):
            tech_int = None

        cursor.execute('''INSERT INTO candidates
                          (first_name, last_name, email, phone, resume_filename, job_id,
                           license_filename, ok_toilets, ok_kneel, ok_adult, ok_background,
                           ok_teamwork, ok_parttime, tech_level, has_transportation, has_supplies,
                           score, flagged)
                          VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)''',
                       (first_name, last_name, email, phone, resume_filename, job_id,
                        license_filename, answers['ok_toilets'], answers['ok_kneel'],
                        answers['ok_adult'], answers['ok_background'], answers['ok_teamwork'],
                        answers['ok_parttime'], tech_int, answers['has_transportation'],
                        answers['has_supplies'], score, flagged))
        conn.commit()
        conn.close()

        return STYLE + public_nav() + '''
        <h1>Thank You!</h1>
        <p>Your application has been submitted successfully. We will review it and be in touch soon.</p>
        <a class="btn" href="/jobs">Back to Jobs</a>
        '''

    conn.close()

    if not job:
        return STYLE + public_nav() + '<h1>Job not found</h1><a href="/jobs">Back</a>'

    return STYLE + public_nav() + f'''
    <h1>Apply: {job['title']}</h1>
    <p class="form-note">Please answer all questions honestly. A driver's license copy is required.</p>
    <form method="POST" enctype="multipart/form-data">

        <h2>Contact Information</h2>
        <label>First Name:</label>
        <input type="text" name="first_name" required>
        <label>Last Name:</label>
        <input type="text" name="last_name" required>
        <label>Email:</label>
        <input type="email" name="email" required>
        <label>Phone:</label>
        <input type="tel" name="phone">

        <h2>Screening Questions</h2>
        <p class="form-note">Casey's Cleaning Company performs background checks on all hires.</p>

        <label>Are you 18 or older?</label>
        <div class="radio-group">
            <label><input type="radio" name="ok_adult" value="yes" required> Yes</label>
            <label><input type="radio" name="ok_adult" value="no"> No</label>
        </div>

        <label>Are you comfortable cleaning toilets and thoroughly cleaning bathrooms?</label>
        <div class="radio-group">
            <label><input type="radio" name="ok_toilets" value="yes" required> Yes</label>
            <label><input type="radio" name="ok_toilets" value="no"> No</label>
        </div>

        <label>We clean floors with hand towels (not mops). Are you able to kneel and work on your hands and knees?</label>
        <div class="radio-group">
            <label><input type="radio" name="ok_kneel" value="yes" required> Yes</label>
            <label><input type="radio" name="ok_kneel" value="no"> No</label>
        </div>

        <label>Are you able to pass a background check?</label>
        <div class="radio-group">
            <label><input type="radio" name="ok_background" value="yes" required> Yes</label>
            <label><input type="radio" name="ok_background" value="no"> No</label>
        </div>

        <label>Our normal process uses 3-person teams, and individuals on smaller jobs. Are you comfortable working both in a team AND independently?</label>
        <div class="radio-group">
            <label><input type="radio" name="ok_teamwork" value="yes" required> Yes</label>
            <label><input type="radio" name="ok_teamwork" value="no"> No</label>
        </div>

        <label>This role starts part-time at 15-20 hours per week (DOE). Are you available for that schedule?</label>
        <div class="radio-group">
            <label><input type="radio" name="ok_parttime" value="yes" required> Yes</label>
            <label><input type="radio" name="ok_parttime" value="no"> No</label>
        </div>

        <label>Rate your comfort using the internet and technology for work communication (1 = beginner, 5 = very comfortable):</label>
        <select name="tech_level" required>
            <option value="">-- Select --</option>
            <option value="1">1 - Beginner</option>
            <option value="2">2 - Basic</option>
            <option value="3">3 - Comfortable</option>
            <option value="4">4 - Very comfortable</option>
            <option value="5">5 - Expert</option>
        </select>

        <label>Do you have your own reliable transportation? (Plus, not required)</label>
        <div class="radio-group">
            <label><input type="radio" name="has_transportation" value="yes" required> Yes</label>
            <label><input type="radio" name="has_transportation" value="no"> No</label>
        </div>

        <label>Do you have your own cleaning supplies? (Plus, not required)</label>
        <div class="radio-group">
            <label><input type="radio" name="has_supplies" value="yes" required> Yes</label>
            <label><input type="radio" name="has_supplies" value="no"> No</label>
        </div>

        <h2>Documents</h2>
        <label>Resume (PDF, DOC, etc.):</label>
        <input type="file" name="resume">
        <p class="form-note">Finalists will be asked to provide a driver's license at the background-check stage.</p>

        <button class="btn" type="submit">Submit Application</button>
    </form>
    '''


@app.route('/resume/<filename>')
@login_required
def download_resume(filename):
    return send_from_directory(UPLOAD_FOLDER, filename)


# ============ ADMIN: TRAINING MODULES ============

@app.route('/training-modules')
@login_required
def training_modules():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM training_modules ORDER BY created_date')
    modules = cursor.fetchall()

    html = STYLE + admin_nav() + '<h1>Training Modules</h1>'
    html += '<p><a class="btn btn-success" href="/training-modules/new">+ New Module</a></p>'

    if not modules:
        html += '<p>No training modules yet. Click "New Module" to create one.</p>'
    else:
        for m in modules:
            required_label = '<span class="status-label status-passed">Required</span>' if m['required'] else '<span class="status-label status-not-started">Optional</span>'
            cursor.execute('SELECT COUNT(*) as cnt FROM quiz_questions WHERE module_id = %s', (m['id'],))
            q_count = cursor.fetchone()['cnt']

            html += f'''
            <div class="module-card">
                <h2>{m['title']} {required_label}</h2>
                <p>{m['description'] or ''}</p>
                <p class="form-note">{q_count} quiz question(s)</p>
                <a class="btn" href="/training-modules/{m['id']}/edit">Edit</a>
                <a class="btn" href="/training-modules/{m['id']}/questions">Manage Questions</a>
                <form method="POST" action="/training-modules/{m['id']}/delete" onsubmit="return confirm('Delete this module and all its questions?');" style="display:inline-block; box-shadow:none; padding:0; background:none;">
                    <button class="btn btn-danger" type="submit">Delete</button>
                </form>
            </div>
            '''
    conn.close()
    return html


@app.route('/training-modules/new', methods=['GET', 'POST'])
@login_required
def new_module():
    if request.method == 'POST':
        required = 1 if request.form.get('required') == 'on' else 0
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute('''INSERT INTO training_modules (title, description, video_url, content, required)
                          VALUES (%s, %s, %s, %s, %s)''',
                       (request.form['title'],
                        request.form.get('description', ''),
                        request.form.get('video_url', ''),
                        request.form.get('content', ''),
                        required))
        new_id = cursor.lastrowid
        conn.commit()
        conn.close()
        return redirect(f'/training-modules/{new_id}/questions')

    return STYLE + admin_nav() + '''
    <h1>New Training Module</h1>
    <form method="POST">
        <label>Module Title:</label>
        <input type="text" name="title" required placeholder="e.g. Bathroom Cleaning 101">
        <label>Description:</label>
        <textarea name="description" rows="2" placeholder="Brief description of what this module covers"></textarea>
        <label>YouTube Video URL (optional):</label>
        <input type="text" name="video_url" placeholder="https://www.youtube.com/watch?v=...">
        <p class="form-note">Upload your training video to YouTube as "Unlisted" and paste the link here.</p>
        <label>Written Content:</label>
        <textarea name="content" rows="10" placeholder="Step-by-step instructions, key points, etc."></textarea>
        <label style="font-weight:normal;">
            <input type="checkbox" name="required" checked style="width:auto; margin-right:8px;">
            Required for certification
        </label>
        <button class="btn" type="submit">Create Module &amp; Add Questions</button>
    </form>
    '''


@app.route('/training-modules/<int:module_id>/edit', methods=['GET', 'POST'])
@login_required
def edit_module(module_id):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM training_modules WHERE id = %s', (module_id,))
    module = cursor.fetchone()
    if not module:
        conn.close()
        return redirect('/training-modules')

    if request.method == 'POST':
        required = 1 if request.form.get('required') == 'on' else 0
        cursor.execute('''UPDATE training_modules
                          SET title = %s, description = %s, video_url = %s, content = %s, required = %s
                          WHERE id = %s''',
                       (request.form['title'],
                        request.form.get('description', ''),
                        request.form.get('video_url', ''),
                        request.form.get('content', ''),
                        required, module_id))
        conn.commit()
        conn.close()
        return redirect('/training-modules')

    conn.close()
    checked = 'checked' if module['required'] else ''

    return STYLE + admin_nav() + f'''
    <h1>Edit Module</h1>
    <form method="POST">
        <label>Module Title:</label>
        <input type="text" name="title" required value="{module['title']}">
        <label>Description:</label>
        <textarea name="description" rows="2">{module['description'] or ''}</textarea>
        <label>YouTube Video URL (optional):</label>
        <input type="text" name="video_url" value="{module['video_url'] or ''}">
        <label>Written Content:</label>
        <textarea name="content" rows="10">{module['content'] or ''}</textarea>
        <label style="font-weight:normal;">
            <input type="checkbox" name="required" {checked} style="width:auto; margin-right:8px;">
            Required for certification
        </label>
        <button class="btn" type="submit">Save Changes</button>
    </form>
    '''


@app.route('/training-modules/<int:module_id>/delete', methods=['POST'])
@login_required
def delete_module(module_id):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('DELETE FROM quiz_questions WHERE module_id = %s', (module_id,))
    cursor.execute('DELETE FROM module_progress WHERE module_id = %s', (module_id,))
    cursor.execute('DELETE FROM training_modules WHERE id = %s', (module_id,))
    conn.commit()
    conn.close()
    return redirect('/training-modules')


@app.route('/training-modules/<int:module_id>/questions', methods=['GET', 'POST'])
@login_required
def manage_questions(module_id):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM training_modules WHERE id = %s', (module_id,))
    module = cursor.fetchone()
    if not module:
        conn.close()
        return redirect('/training-modules')

    if request.method == 'POST':
        correct = request.form.get('correct_answer', 'a')
        cursor.execute('''INSERT INTO quiz_questions
                          (module_id, question, option_a, option_b, option_c, option_d, correct_answer)
                          VALUES (%s, %s, %s, %s, %s, %s, %s)''',
                       (module_id,
                        request.form['question'],
                        request.form['option_a'],
                        request.form['option_b'],
                        request.form.get('option_c', ''),
                        request.form.get('option_d', ''),
                        correct))
        conn.commit()
        conn.close()
        return redirect(f'/training-modules/{module_id}/questions')

    cursor.execute('SELECT * FROM quiz_questions WHERE module_id = %s', (module_id,))
    questions = cursor.fetchall()
    conn.close()

    html = STYLE + admin_nav() + f'<h1>Quiz Questions: {module["title"]}</h1>'
    html += '<p class="form-note">Trainees must answer ALL questions correctly to pass this module.</p>'

    if questions:
        html += '<h2>Existing Questions</h2>'
        for i, q in enumerate(questions, 1):
            html += f'''
            <div class="quiz-question">
                <p>Q{i}: {q['question']}</p>
                <p>A: {q['option_a']} {"✓" if q['correct_answer'] == 'a' else ''}</p>
                <p>B: {q['option_b']} {"✓" if q['correct_answer'] == 'b' else ''}</p>
                {f"<p>C: {q['option_c']} {'✓' if q['correct_answer'] == 'c' else ''}</p>" if q['option_c'] else ''}
                {f"<p>D: {q['option_d']} {'✓' if q['correct_answer'] == 'd' else ''}</p>" if q['option_d'] else ''}
                <form method="POST" action="/quiz-question/{q['id']}/delete" style="display:inline-block; box-shadow:none; padding:0; background:none;">
                    <button class="btn btn-danger" type="submit">Delete</button>
                </form>
            </div>
            '''

    html += '''
    <h2>Add New Question</h2>
    <form method="POST">
        <label>Question:</label>
        <textarea name="question" rows="2" required></textarea>
        <label>Option A:</label>
        <input type="text" name="option_a" required>
        <label>Option B:</label>
        <input type="text" name="option_b" required>
        <label>Option C (optional):</label>
        <input type="text" name="option_c">
        <label>Option D (optional):</label>
        <input type="text" name="option_d">
        <label>Correct Answer:</label>
        <select name="correct_answer" required>
            <option value="a">A</option>
            <option value="b">B</option>
            <option value="c">C</option>
            <option value="d">D</option>
        </select>
        <button class="btn" type="submit">Add Question</button>
    </form>
    <p><a class="btn" href="/training-modules">Back to Modules</a></p>
    '''
    return html


@app.route('/quiz-question/<int:question_id>/delete', methods=['POST'])
@login_required
def delete_question(question_id):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT module_id FROM quiz_questions WHERE id = %s', (question_id,))
    q = cursor.fetchone()
    if q:
        cursor.execute('DELETE FROM quiz_questions WHERE id = %s', (question_id,))
        conn.commit()
        module_id = q['module_id']
        conn.close()
        return redirect(f'/training-modules/{module_id}/questions')
    conn.close()
    return redirect('/training-modules')


# ============ ADMIN: TRAINEES ============

@app.route('/trainees')
@login_required
def trainees_list():
    from flask import request
    market = request.args.get('market', 'all')

    conn = get_db()
    cursor = conn.cursor()

    if market == 'lv':
        cursor.execute('''
            SELECT trainees.*, candidates.first_name, candidates.last_name
            FROM trainees
            LEFT JOIN candidates ON trainees.candidate_id = candidates.id
            LEFT JOIN jobs ON candidates.job_id = jobs.id
            WHERE jobs.location LIKE %s
            ORDER BY trainees.hired_date DESC
        ''', ('%Las Vegas%',))
        market_label = 'Las Vegas, NV'
        other_market, other_label = 'slc', 'Salt Lake City'
    elif market == 'slc':
        cursor.execute('''
            SELECT trainees.*, candidates.first_name, candidates.last_name
            FROM trainees
            LEFT JOIN candidates ON trainees.candidate_id = candidates.id
            LEFT JOIN jobs ON candidates.job_id = jobs.id
            WHERE jobs.location LIKE %s
            ORDER BY trainees.hired_date DESC
        ''', ('%Salt Lake%',))
        market_label = 'Salt Lake City, UT'
        other_market, other_label = 'lv', 'Las Vegas'
    else:
        cursor.execute('''
            SELECT trainees.*, candidates.first_name, candidates.last_name
            FROM trainees
            LEFT JOIN candidates ON trainees.candidate_id = candidates.id
            ORDER BY trainees.hired_date DESC
        ''')
        market_label = 'All Markets'
        other_market, other_label = None, None
    trainees = cursor.fetchall()

    cursor.execute('SELECT COUNT(*) as cnt FROM training_modules WHERE required = 1')
    required_count = cursor.fetchone()['cnt']

    market_links = '''<div style="margin-bottom:15px;">
        <a href="/trainees" style="margin-right:10px;color:#3498db;font-weight:bold;">All</a>
        <a href="/trainees?market=lv" style="margin-right:10px;color:#8e44ad;">Las Vegas</a>
        <a href="/trainees?market=slc" style="color:#8e44ad;">Salt Lake City</a>
    </div>'''

    html = STYLE + admin_nav() + f'<h1>Trainees &mdash; {market_label}</h1>'
    html += market_links

    if not trainees:
        html += '<p>No trainees yet. Hire someone from the Applications page to create a trainee.</p>'
    else:
        for t in trainees:
            cursor.execute('''
                SELECT COUNT(*) as cnt FROM module_progress mp
                JOIN training_modules tm ON mp.module_id = tm.id
                WHERE mp.trainee_id = %s AND mp.passed = 1 AND tm.required = 1
            ''', (t['id'],))
            passed_count = cursor.fetchone()['cnt']
            certified = passed_count >= required_count and required_count > 0
            cert_html = '<span class="cert-badge">CERTIFIED</span>' if certified else ''
            progress_txt = f'{passed_count}/{required_count} required modules passed' if required_count else 'No required modules set'

            html += f'''
            <div class="application">
                <h2>{t['first_name']} {t['last_name']} {cert_html}</h2>
                <p><strong>Email:</strong> {t['email']}</p>
                <p><strong>Hired:</strong> {t['hired_date']}</p>
                <p><strong>Progress:</strong> {progress_txt}</p>
                <a class="btn" href="/trainee/{t['id']}">View Details &amp; Access Code</a>
                <a class="btn" href="/admin/documents/assign/{t['id']}">Assign Documents</a>
            
            <form method="POST" action="/trainee/{t['id']}/delete" style="display:inline;" onsubmit="return confirm('Delete this trainee? Also removes their application.');"><button class="btn btn-danger" type="submit" style="margin-top:8px;">Delete</button></form>
</div>
            '''
    conn.close()
    return html


@app.route('/trainee/<int:trainee_id>')
@login_required
def trainee_detail(trainee_id):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
        SELECT trainees.*, candidates.first_name, candidates.last_name, candidates.phone
        FROM trainees
        LEFT JOIN candidates ON trainees.candidate_id = candidates.id
        WHERE trainees.id = %s
    ''', (trainee_id,))
    t = cursor.fetchone()

    if not t:
        conn.close()
        return redirect('/trainees')

    _results = []
    try:
        cursor.execute('SELECT tm.title AS mtitle, mp.passed, mp.score, mp.attempts, mp.completed_date FROM module_progress mp JOIN training_modules tm ON tm.id = mp.module_id WHERE mp.trainee_id = %s ORDER BY tm.title', (trainee_id,))
        _results = cursor.fetchall()
    except Exception:
        _results = []
    conn.close()

    html = STYLE + admin_nav() + f'<h1>{t["first_name"]} {t["last_name"]}</h1>'
    html += f'''
    <div class="application">
        <p><strong>Email:</strong> {t['email']}</p>
        <p><strong>Phone:</strong> {t['phone'] or 'Not provided'}</p>
        <p><strong>Hired Date:</strong> {t['hired_date']}</p>
        <h3>Trainee Access Code</h3>
        <div class="access-code-display">{t['access_code']}</div>
        
        <p class="form-note">Send this code to {t['first_name']} along with the training login URL. They will use their email ({t['email']}) and this code to log in.</p>
    </div>
    '''
    _bg = (t.get('background_check_status') or 'pending').lower()
    _bg_date = t.get('background_check_date')
    _bg_colors = {'cleared': '#27ae60', 'failed': '#c0392b', 'pending': '#f39c12'}
    _bg_labels = {'cleared': 'CLEARED', 'failed': 'FAILED', 'pending': 'PENDING'}
    _bg_color = _bg_colors.get(_bg, '#f39c12')
    _bg_label = _bg_labels.get(_bg, 'PENDING')
    _bg_date_txt = (' &nbsp;<span style="color:#666;">(set %s)</span>' % _bg_date) if _bg_date else ''
    html += f'''
    <div class="application">
        <h3>Background Check</h3>
        <p>Status: <span style="background:{_bg_color};color:#fff;padding:3px 10px;border-radius:4px;font-weight:bold;">{_bg_label}</span>{_bg_date_txt}</p>
        <p class="form-note">Trainee emails their driver's license to <strong>cindy@caseyscleaning.com</strong>. When Cindy replies, set the result here. (No lock yet &mdash; this only records the status.)</p>
        <form method="POST" action="/trainee/{trainee_id}/set-bgcheck" style="display:inline;">
            <input type="hidden" name="status" value="cleared">
            <button type="submit" style="background:#27ae60;color:#fff;border:none;padding:8px 14px;border-radius:4px;cursor:pointer;margin-right:6px;">Mark Cleared</button>
        </form>
        <form method="POST" action="/trainee/{trainee_id}/set-bgcheck" style="display:inline;">
            <input type="hidden" name="status" value="failed">
            <button type="submit" style="background:#c0392b;color:#fff;border:none;padding:8px 14px;border-radius:4px;cursor:pointer;margin-right:6px;">Mark Failed</button>
        </form>
        <form method="POST" action="/trainee/{trainee_id}/set-bgcheck" style="display:inline;">
            <input type="hidden" name="status" value="pending">
            <button type="submit" style="background:#95a5a6;color:#fff;border:none;padding:8px 14px;border-radius:4px;cursor:pointer;">Set Pending</button>
        </form>
    </div>
    '''
    _rows = ''
    for _r in _results:
        _sc = _r.get('score')
        _sc_txt = ('%d%%' % _sc) if _sc is not None else '-'
        _status = '<span style="color:#27ae60;font-weight:bold;">PASSED</span>' if _r['passed'] else '<span style="color:#c0392b;font-weight:bold;">Not passed</span>'
        _date_txt = _r['completed_date'] if _r['completed_date'] else ''
        _rows += '<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>' % (_r['mtitle'], _status, _sc_txt, _r['attempts'], _date_txt)
    if _rows:
        html += ('<div class="application"><h3>Training Results (management only)</h3>'
                 '<table style="width:100%;border-collapse:collapse;" border="1" cellpadding="6">'
                 '<tr><th align="left">Module</th><th align="left">Status</th><th align="left">Grade</th><th align="left">Attempts</th><th align="left">Completed</th></tr>'
                 + _rows + '</table></div>')
    else:
        html += '<div class="application"><h3>Training Results (management only)</h3><p class="form-note">No test results yet.</p></div>'
    return html


@app.route('/trainee/<int:trainee_id>/set-bgcheck', methods=['POST'])
@login_required
def set_trainee_bgcheck(trainee_id):
    status = request.form.get('status', '')
    if status not in ('pending', 'cleared', 'failed'):
        return redirect('/trainee/%d' % trainee_id)
    conn = get_db()
    cursor = conn.cursor()
    if status == 'pending':
        cursor.execute('UPDATE trainees SET background_check_status=%s, background_check_date=NULL WHERE id=%s', (status, trainee_id))
    else:
        cursor.execute('UPDATE trainees SET background_check_status=%s, background_check_date=NOW() WHERE id=%s', (status, trainee_id))
    conn.commit()
    conn.close()
    return redirect('/trainee/%d' % trainee_id)


# ============ TRAINEE AUTH ============

@app.route('/trainee-login', methods=['GET', 'POST'])
def trainee_login():
    error = ''
    if request.method == 'POST':
        email = request.form.get('email', '').strip().lower()
        code = request.form.get('access_code', '').strip().upper()
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute(
            'SELECT * FROM trainees WHERE LOWER(email) = %s AND access_code = %s',
            (email, code)
        )
        trainee = cursor.fetchone()
        conn.close()

        if trainee:
            session['trainee_id'] = trainee['id']
            return redirect('/trainee/documents')
        else:
            error = '<div class="error">Email or access code is incorrect. Please try again.</div>'

    return STYLE + public_nav() + f'''
    <h1>Trainee Login</h1>
    <p>If you have been hired, use the email you applied with and the access code we sent you.</p>
    {error}
    <form method="POST">
        <label>Email:</label>
        <input type="email" name="email" required autofocus>
        <label>Access Code:</label>
        <input type="text" name="access_code" required style="text-transform:uppercase; letter-spacing:2px;">
        <button class="btn" type="submit">Login</button>
    </form>
    '''


@app.route('/trainee-logout')
def trainee_logout():
    session.clear()  # SESSION_HARDENING_V1
    return redirect('/')


# ============ TRAINEE: TRAINING PORTAL ============

@app.route('/training')
@trainee_required
def my_training():
    trainee_id = session.get('trainee_id')
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
        SELECT trainees.*, candidates.first_name
        FROM trainees LEFT JOIN candidates ON trainees.candidate_id = candidates.id
        WHERE trainees.id = %s
    ''', (trainee_id,))
    trainee = cursor.fetchone()

    cursor.execute('SELECT * FROM training_modules ORDER BY created_date')
    modules = cursor.fetchall()
    cursor.execute('SELECT * FROM module_progress WHERE trainee_id = %s', (trainee_id,))
    progress_rows = cursor.fetchall()
    progress = {p['module_id']: p for p in progress_rows}

    cursor.execute('SELECT COUNT(*) as cnt FROM training_modules WHERE required = 1')
    required_count = cursor.fetchone()['cnt']
    passed_required = sum(1 for m in modules if m['required'] and progress.get(m['id']) and progress[m['id']]['passed'])
    certified = passed_required >= required_count and required_count > 0
    cursor.execute("""
        SELECT
          SUM(CASE WHEN (d.category IS NULL OR d.category = 'onboarding') THEN 1 ELSE 0 END) AS ob_total,
          SUM(CASE WHEN (d.category IS NULL OR d.category = 'onboarding') AND td.status NOT IN ('signed','verified') THEN 1 ELSE 0 END) AS ob_unsigned
        FROM trainee_documents td JOIN documents d ON td.document_id = d.id
        WHERE td.trainee_id = %s
    """, (trainee_id,))
    _ob = cursor.fetchone()
    _ob_total = (_ob['ob_total'] or 0) if _ob else 0
    _ob_unsigned = (_ob['ob_unsigned'] or 0) if _ob else 0
    _docs_done = (_ob_total > 0 and _ob_unsigned == 0)
    _bg_cleared = bool(trainee) and (str(trainee.get('background_check_status') or '').lower() == 'cleared')
    onboarding_done = _docs_done and _bg_cleared
    cursor.execute("""
        SELECT td.id AS assignment_id, d.title, d.doc_type, d.drive_link, d.file_url, td.status
        FROM trainee_documents td JOIN documents d ON td.document_id = d.id
        WHERE td.trainee_id = %s AND d.category = 'training'
        ORDER BY d.title
    """, (trainee_id,))
    _training_docs = cursor.fetchall()
    conn.close()

    name = trainee['first_name'] if trainee else 'Trainee'

    if not onboarding_done:
        html = STYLE + trainee_nav() + f'<h1>Welcome, {name}!</h1>'
        _need_docs = '' if _docs_done else '<p>&#8226; Sign all of your onboarding documents in <a href="/trainee/documents">My Documents</a>.</p>'
        _need_bg = '' if _bg_cleared else '<p>&#8226; Your background check must be completed and cleared. If you have not already, email a photo of your ID to <strong>cindy@caseyscleaning.com</strong>.</p>'
        html += ('<div class="info" style="border-left:4px solid #f39c12;">'
                 '<h2 style="margin-top:0;">Finish your onboarding first</h2>'
                 '<p>Your training unlocks once onboarding is complete. Still needed:</p>'
                 + _need_docs + _need_bg +
                 '<p class="form-note">Questions? Check with your manager.</p>'
                 '</div>')
        return html

    html = STYLE + trainee_nav() + f'<h1>Welcome, {name}!</h1>'

    if certified:
        html += '<div class="success"><h2 style="margin-top:0;">🎉 You are CERTIFIED!</h2><p>You have passed all required modules. Great work!</p></div>'
    else:
        html += f'<div class="info"><strong>Progress:</strong> {passed_required} of {required_count} required modules passed.</div>'

    if not modules:
        html += '<p>No training modules available yet. Check back later.</p>'
    else:
        html += '<h2>Training Modules</h2>'
        html += '<p class="form-note">Complete modules in any order. You must answer ALL quiz questions correctly to pass a module.</p>'
        for m in modules:
            p = progress.get(m['id'])
            if p and p['passed']:
                status = '<span class="status-label status-passed">PASSED</span>'
                card_class = 'module-card passed'
                btn_text = 'Review'
            elif p and p['attempts'] > 0:
                status = f'<span class="status-label status-failed">Try Again ({p["attempts"]} attempt(s))</span>'
                card_class = 'module-card failed'
                btn_text = 'Retry Module'
            else:
                status = '<span class="status-label status-not-started">Not Started</span>'
                card_class = 'module-card'
                btn_text = 'Start Module'

            req_label = '<span style="color:#e74c3c; font-weight:bold;">Required</span>' if m['required'] else '<span style="color:#7f8c8d;">Optional</span>'

            html += f'''
            <div class="{card_class}">
                <h2>{m['title']}</h2>
                <p>{req_label} · {status}</p>
                <p>{m['description'] or ''}</p>
                <a class="btn" href="/training/module/{m['id']}">{btn_text}</a>
            </div>
            '''

    if _training_docs:
        html += '<h2>Training Documents</h2>'
        for _d in _training_docs:
            _link = _d.get('drive_link') or _d.get('file_url') or ''
            if _d['status'] in ('signed', 'verified'):
                _st = '<span class="status-label status-passed">Signed</span>'
            else:
                _st = '<span class="status-label status-not-started">Action needed</span>'
            html += '<div class="module-card"><h2>' + (_d['title'] or 'Document') + '</h2><p>' + _st + '</p>'
            if _link:
                html += '<a class="btn" href="' + _link + '" target="_blank" style="background:#27ae60;">View</a> '
            if _d['doc_type'] == 'signable' and _d['status'] not in ('signed', 'verified'):
                html += '<a class="btn" href="/trainee/documents/sign/' + str(_d['assignment_id']) + '">Sign</a>'
            html += '</div>'

    return html


@app.route('/training/module/<int:module_id>')
@trainee_required
def view_module(module_id):
    trainee_id = session.get('trainee_id')
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM training_modules WHERE id = %s', (module_id,))
    module = cursor.fetchone()
    if not module:
        conn.close()
        return redirect('/trainee/documents')

    cursor.execute('SELECT * FROM quiz_questions WHERE module_id = %s', (module_id,))
    questions = cursor.fetchall()
    cursor.execute('SELECT * FROM module_progress WHERE trainee_id = %s AND module_id = %s',
                   (trainee_id, module_id))
    p = cursor.fetchone()
    conn.close()

    video_html = youtube_embed(module['video_url']) if module['video_url'] else ''
    content_html = (module['content'] or '').replace('\n', '<br>')

    html = STYLE + trainee_nav() + f'<h1>{module["title"]}</h1>'
    if p and p['passed']:
        html += '<div class="success">✅ You have already passed this module. Feel free to review.</div>'

    if video_html:
        html += f'<h2>Training Video</h2>{video_html}'

    if content_html:
        html += f'<h2>Instructions</h2><div class="application">{content_html}</div>'

    if questions:
        html += f'<h2>Quiz ({len(questions)} questions)</h2>'
        html += '<p class="form-note">Answer each question, then submit. Take your time.</p>'
        html += f'<form method="POST" action="/training/module/{module_id}/submit">'
        for i, q in enumerate(questions, 1):
            html += f'<div class="quiz-question"><p>Q{i}: {q["question"]}</p>'
            for letter in ['a', 'b', 'c', 'd']:
                opt = q[f'option_{letter}']
                if opt:
                    html += f'<div class="radio-group"><label><input type="radio" name="q_{q["id"]}" value="{letter}" required> {opt}</label></div>'
            html += '</div>'
        html += '<button class="btn btn-success" type="submit">Submit Quiz</button></form>'
    elif p and p['passed']:
        html += '<p style="color:#1e8449;font-weight:600;">&#10003; Completed.</p>'
    else:
        html += '<form method="POST" action="/training/module/' + str(module_id) + '/submit">'
        html += '<p class="form-note">Review the video and instructions above, then confirm you have completed this module.</p>'
        html += '<button class="btn btn-success" type="submit">I have completed this &mdash; Mark Complete</button></form>'

    html += '<p><a class="btn" href="/training">Back to My Training</a></p>'
    return html


@app.route('/training/module/<int:module_id>/submit', methods=['POST'])
@trainee_required
def submit_quiz(module_id):
    trainee_id = session.get('trainee_id')
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM quiz_questions WHERE module_id = %s', (module_id,))
    questions = cursor.fetchall()

    if not questions:
        # video / content-only module: mark complete when the trainee confirms
        cursor.execute('SELECT * FROM module_progress WHERE trainee_id = %s AND module_id = %s', (trainee_id, module_id))
        _ex = cursor.fetchone()
        if _ex:
            cursor.execute('UPDATE module_progress SET passed = 1, attempts = attempts + 1, completed_date = NOW() WHERE id = %s', (_ex['id'],))
        else:
            cursor.execute('INSERT INTO module_progress (trainee_id, module_id, passed, score, attempts, completed_date) VALUES (%s, %s, 1, NULL, 1, NOW())', (trainee_id, module_id))
        conn.commit()
        conn.close()
        return redirect(f'/training/module/{module_id}')

    correct = 0
    total = len(questions)
    for q in questions:
        answer = request.form.get(f'q_{q["id"]}', '')
        if answer == q['correct_answer']:
            correct += 1

    percent = int(round((correct / total) * 100)) if total else 0
    threshold = 100
    try:
        cursor.execute('SELECT pass_percent FROM training_modules WHERE id = %s', (module_id,))
        _mrow = cursor.fetchone()
        if _mrow and _mrow.get('pass_percent') is not None:
            threshold = _mrow['pass_percent']
    except Exception:
        threshold = 100
    passed = (percent >= threshold)

    cursor.execute('SELECT * FROM module_progress WHERE trainee_id = %s AND module_id = %s',
                   (trainee_id, module_id))
    existing = cursor.fetchone()

    if existing:
        if passed:
            cursor.execute('UPDATE module_progress SET passed = 1, score = %s, attempts = attempts + 1, completed_date = NOW() WHERE id = %s', (percent, existing['id']))
        else:
            cursor.execute('UPDATE module_progress SET score = %s, attempts = attempts + 1 WHERE id = %s', (percent, existing['id']))
    else:
        cursor.execute('INSERT INTO module_progress (trainee_id, module_id, passed, score, attempts, completed_date) VALUES (%s, %s, %s, %s, 1, %s)',
                       (trainee_id, module_id, 1 if passed else 0, percent,
                        time.strftime('%Y-%m-%d %H:%M:%S') if passed else None))
    conn.commit()
    conn.close()

    html = STYLE + trainee_nav()
    if passed:
        html += f'''
        <h1>🎉 You Passed!</h1>
        <div class="success">
            <p>You got {correct} out of {total} correct. Module complete!</p>
        </div>
        <p><a class="btn" href="/training">Back to My Training</a></p>
        '''
    else:
        html += f'''
        <h1>Not Quite</h1>
        <div class="error">
            <p>You got {correct} out of {total} correct ({percent}%). You need {threshold}% to pass this module.</p>
            <p>Review the material and try again — you can attempt as many times as you need.</p>
        </div>
        <p><a class="btn" href="/training/module/{module_id}">Review &amp; Retry</a></p>
        <p><a class="btn" href="/training">Back to My Training</a></p>
        '''
    return html


# ============ ONBOARDING MODULE ============

def onboarding_nav():
    return '''
    <div class="nav">
        <a href="/onboarding">My Onboarding</a>
        <a href="/trainee-logout">Logout</a>
        <span class="trainee-badge">ONBOARDING</span>
    </div>
    '''

ONBOARDING_STYLE = '''
<style>
    .onboard-step { background: white; padding: 20px; border-radius: 8px; box-shadow: 0 2px 4px rgba(0,0,0,0.1); margin: 15px 0; border-left: 5px solid #95a5a6; }
    .onboard-step.complete { border-left-color: #27ae60; }
    .onboard-step.pending { border-left-color: #f39c12; }
    .step-number { display: inline-block; background: #95a5a6; color: white; border-radius: 50%; width: 28px; height: 28px; text-align: center; line-height: 28px; font-weight: bold; margin-right: 10px; font-size: 14px; }
    .step-number.complete { background: #27ae60; }
    .step-number.pending { background: #f39c12; }
    .doc-box { background: #f9f9f9; border: 1px solid #ddd; border-radius: 5px; padding: 20px; margin: 15px 0; max-height: 350px; overflow-y: auto; font-size: 13px; line-height: 1.6; white-space: pre-wrap; }
    .sign-box { background: #fff3cd; border: 1px solid #ffc107; border-radius: 5px; padding: 15px; margin: 15px 0; }
    .sign-box label { color: #856404; }
    .progress-bar { background: #ecf0f1; border-radius: 10px; height: 10px; margin: 10px 0; }
    .progress-fill { background: #27ae60; border-radius: 10px; height: 10px; transition: width 0.3s; }
    .upload-area { border: 2px dashed #ddd; border-radius: 5px; padding: 20px; text-align: center; margin: 10px 0; }
    .onboard-badge { background: #e67e22; color: white; padding: 4px 10px; border-radius: 4px; font-size: 12px; margin-left: 10px; font-weight: bold; }
</style>
'''


def init_onboarding_db():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS onboarding_forms (
            id INT AUTO_INCREMENT PRIMARY KEY,
            title VARCHAR(255) NOT NULL,
            description TEXT,
            form_type VARCHAR(50) DEFAULT 'custom',
            content TEXT,
            file_filename VARCHAR(255),
            required_for VARCHAR(20) DEFAULT 'both',
            sort_order INT DEFAULT 0,
            active INT DEFAULT 1,
            created_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS onboarding_signatures (
            id INT AUTO_INCREMENT PRIMARY KEY,
            trainee_id INT NOT NULL,
            form_id INT NOT NULL,
            signed_name VARCHAR(255),
            signed_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            ip_address VARCHAR(50),
            FOREIGN KEY (trainee_id) REFERENCES trainees(id),
            FOREIGN KEY (form_id) REFERENCES onboarding_forms(id),
            UNIQUE KEY unique_sig (trainee_id, form_id)
        )
    ''')
    conn.commit()
    conn.close()

try:
    init_onboarding_db()
except Exception as e:
    print(f"Onboarding DB init warning: {e}")


# ---- ADMIN: MANAGE ONBOARDING FORMS ----

@app.route('/onboarding-forms')
@login_required
def onboarding_forms_list():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM onboarding_forms ORDER BY sort_order, created_date')
    forms = cursor.fetchall()
    conn.close()

    html = STYLE + ONBOARDING_STYLE + admin_nav() + '<h1>Onboarding Forms</h1>'
    html += '<p class="form-note">These forms are presented to new hires after training. They must sign each one to complete onboarding.</p>'
    html += '<p><a class="btn btn-success" href="/onboarding-forms/new">+ Add Form / Document</a></p>'

    if not forms:
        html += '<div class="info"><p>No onboarding forms yet. Add your NCA, policies, W-4, I-9, etc.</p></div>'
    else:
        for f in forms:
            required_for_label = {'both': 'Employees & Contractors', 'employee': 'Employees only', 'contractor': 'Contractors only'}.get(f['required_for'], 'Both')
            active_badge = '<span style="background:#27ae60;color:white;padding:2px 8px;border-radius:3px;font-size:11px;">Active</span>' if f['active'] else '<span style="background:#95a5a6;color:white;padding:2px 8px;border-radius:3px;font-size:11px;">Inactive</span>'
            file_note = 'File uploaded' if f['file_filename'] else 'Text content'
            html += f'''
            <div class="onboard-step">
                <h2>#{f["sort_order"] or "?"} {f["title"]} {active_badge}</h2>
                <p><strong>Type:</strong> {f["form_type"].upper()} &nbsp;|&nbsp; <strong>Required for:</strong> {required_for_label} &nbsp;|&nbsp; {file_note}</p>
                <p>{f["description"] or ""}</p>
                <a class="btn" href="/onboarding-forms/{f["id"]}/edit">Edit</a>
                <form method="POST" action="/onboarding-forms/{f["id"]}/delete" onsubmit="return confirm('Delete this form?');" style="display:inline-block;box-shadow:none;padding:0;background:none;">
                    <button class="btn btn-danger" type="submit">Delete</button>
                </form>
            </div>
            '''
    return html


@app.route('/onboarding-forms/new', methods=['GET', 'POST'])
@login_required
def new_onboarding_form():
    if request.method == 'POST':
        conn = get_db()
        cursor = conn.cursor()
        file_filename = None
        if 'form_file' in request.files:
            f = request.files['form_file']
            if f and f.filename:
                timestamp = str(int(time.time()))
                file_filename = f"{timestamp}_form_{f.filename}"
                f.save(os.path.join(UPLOAD_FOLDER, file_filename))
        cursor.execute('''INSERT INTO onboarding_forms
                          (title, description, form_type, content, file_filename, required_for, sort_order, active)
                          VALUES (%s, %s, %s, %s, %s, %s, %s, 1)''',
                       (request.form['title'],
                        request.form.get('description', ''),
                        request.form.get('form_type', 'custom'),
                        request.form.get('content', ''),
                        file_filename,
                        request.form.get('required_for', 'both'),
                        int(request.form.get('sort_order', 1))))
        conn.commit()
        conn.close()
        return redirect('/onboarding-forms')

    return STYLE + ONBOARDING_STYLE + admin_nav() + '''
    <h1>Add Onboarding Form</h1>
    <form method="POST" enctype="multipart/form-data">
        <label>Form Title:</label>
        <input type="text" name="title" required placeholder="e.g. Non-Compete Agreement, Company Policy, W-4">

        <label>Form Type:</label>
        <select name="form_type">
            <option value="nca">NCA / Non-Compete</option>
            <option value="policy">Company Policy</option>
            <option value="w4">W-4 (Employee Tax)</option>
            <option value="w9">W-9 (Contractor Tax)</option>
            <option value="i9">I-9 (Identity Verification)</option>
            <option value="custom">Other / Custom</option>
        </select>

        <label>Required For:</label>
        <select name="required_for">
            <option value="both">Both Employees & Contractors</option>
            <option value="employee">Employees Only</option>
            <option value="contractor">Contractors Only</option>
        </select>

        <label>Display Order (1 = shown first):</label>
        <input type="number" name="sort_order" value="1" min="1" max="20">

        <label>Description (shown to employee before signing):</label>
        <textarea name="description" rows="2" placeholder="Brief description of what this document is"></textarea>

        <label>Document Text (paste your NCA, policy text, etc. here):</label>
        <textarea name="content" rows="12" placeholder="Paste the full text of the document here. The employee will read this before signing."></textarea>

        <label>OR Upload a PDF/Image of the form:</label>
        <div class="upload-area">
            <input type="file" name="form_file" accept=".pdf,.doc,.docx,.png,.jpg,.jpeg">
            <p class="form-note">Upload a PDF or image instead of pasting text above</p>
        </div>

        <button class="btn btn-success" type="submit">Save Form</button>
        <a class="btn" href="/onboarding-forms" style="background:#95a5a6;">Cancel</a>
    </form>
    '''


@app.route('/onboarding-forms/<int:form_id>/edit', methods=['GET', 'POST'])
@login_required
def edit_onboarding_form(form_id):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM onboarding_forms WHERE id = %s', (form_id,))
    form = cursor.fetchone()
    if not form:
        conn.close()
        return redirect('/onboarding-forms')

    if request.method == 'POST':
        file_filename = form['file_filename']
        if 'form_file' in request.files:
            f = request.files['form_file']
            if f and f.filename:
                timestamp = str(int(time.time()))
                file_filename = f"{timestamp}_form_{f.filename}"
                f.save(os.path.join(UPLOAD_FOLDER, file_filename))
        active = 1 if request.form.get('active') == 'on' else 0
        cursor.execute('''UPDATE onboarding_forms
                          SET title=%s, description=%s, form_type=%s, content=%s,
                              file_filename=%s, required_for=%s, sort_order=%s, active=%s
                          WHERE id=%s''',
                       (request.form['title'],
                        request.form.get('description', ''),
                        request.form.get('form_type', 'custom'),
                        request.form.get('content', ''),
                        file_filename,
                        request.form.get('required_for', 'both'),
                        int(request.form.get('sort_order', 1)),
                        active, form_id))
        conn.commit()
        conn.close()
        return redirect('/onboarding-forms')

    conn.close()
    type_options = ''
    for val, label in [('nca','NCA / Non-Compete'),('policy','Company Policy'),('w4','W-4'),('w9','W-9'),('i9','I-9'),('custom','Other / Custom')]:
        sel = 'selected' if form['form_type'] == val else ''
        type_options += f'<option value="{val}" {sel}>{label}</option>'
    req_options = ''
    for val, label in [('both','Both'),('employee','Employees Only'),('contractor','Contractors Only')]:
        sel = 'selected' if form['required_for'] == val else ''
        req_options += f'<option value="{val}" {sel}>{label}</option>'
    active_checked = 'checked' if form['active'] else ''
    file_note = f'<p class="form-note">Current file: {form["file_filename"]}</p>' if form['file_filename'] else ''

    return STYLE + ONBOARDING_STYLE + admin_nav() + f'''
    <h1>Edit: {form["title"]}</h1>
    <form method="POST" enctype="multipart/form-data">
        <label>Form Title:</label>
        <input type="text" name="title" required value="{form['title']}">
        <label>Form Type:</label>
        <select name="form_type">{type_options}</select>
        <label>Required For:</label>
        <select name="required_for">{req_options}</select>
        <label>Display Order:</label>
        <input type="number" name="sort_order" value="{form['sort_order'] or 1}" min="1" max="20">
        <label>Description:</label>
        <textarea name="description" rows="2">{form['description'] or ''}</textarea>
        <label>Document Text:</label>
        <textarea name="content" rows="12">{form['content'] or ''}</textarea>
        <label>Upload New File (optional):</label>
        <div class="upload-area">
            <input type="file" name="form_file" accept=".pdf,.doc,.docx,.png,.jpg,.jpeg">
            {file_note}
        </div>
        <label style="font-weight:normal;">
            <input type="checkbox" name="active" {active_checked} style="width:auto;margin-right:8px;">
            Active (visible to new hires)
        </label>
        <button class="btn btn-success" type="submit">Save Changes</button>
        <a class="btn" href="/onboarding-forms" style="background:#95a5a6;">Cancel</a>
    </form>
    '''


@app.route('/onboarding-forms/<int:form_id>/delete', methods=['POST'])
@login_required
def delete_onboarding_form(form_id):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('DELETE FROM onboarding_signatures WHERE form_id = %s', (form_id,))
    cursor.execute('DELETE FROM onboarding_forms WHERE id = %s', (form_id,))
    conn.commit()
    conn.close()
    return redirect('/onboarding-forms')


@app.route('/onboarding-file/<filename>')
@login_required
def view_onboarding_file(filename):
    return send_from_directory(UPLOAD_FOLDER, filename)


# ---- ADMIN: VIEW TRAINEE ONBOARDING STATUS ----

@app.route('/trainee/<int:trainee_id>/onboarding')
@login_required
def trainee_onboarding_status(trainee_id):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
        SELECT trainees.*, candidates.first_name, candidates.last_name
        FROM trainees LEFT JOIN candidates ON trainees.candidate_id = candidates.id
        WHERE trainees.id = %s
    ''', (trainee_id,))
    t = cursor.fetchone()
    if not t:
        conn.close()
        return redirect('/trainees')

    cursor.execute('SELECT * FROM onboarding_forms WHERE active = 1 ORDER BY sort_order, created_date')
    forms = cursor.fetchall()
    cursor.execute('SELECT * FROM onboarding_signatures WHERE trainee_id = %s', (trainee_id,))
    sigs = {s['form_id']: s for s in cursor.fetchall()}
    conn.close()

    total = len(forms)
    signed = sum(1 for f in forms if f['id'] in sigs)
    pct = int((signed / total * 100)) if total else 0

    html = STYLE + ONBOARDING_STYLE + admin_nav()
    html += f'<h1>Onboarding Status: {t["first_name"]} {t["last_name"]}</h1>'
    html += f'''
    <div class="application">
        <p><strong>Email:</strong> {t["email"]}</p>
        <p><strong>Progress:</strong> {signed}/{total} forms signed</p>
        <div class="progress-bar"><div class="progress-fill" style="width:{pct}%"></div></div>
        {"<p><strong style='color:#27ae60;'>✅ Fully Onboarded!</strong></p>" if signed == total and total > 0 else "<p><strong style='color:#f39c12;'>⏳ Onboarding in progress</strong></p>"}
    </div>
    '''
    for f in forms:
        sig = sigs.get(f['id'])
        if sig:
            status_html = f'<span class="status-label status-passed">SIGNED — {sig["signed_name"]} on {str(sig["signed_date"])[:10]}</span>'
            card_class = 'onboard-step complete'
        else:
            status_html = '<span class="status-label status-not-started">Not Signed Yet</span>'
            card_class = 'onboard-step pending'
        html += f'''
        <div class="{card_class}">
            <h3>{f["title"]}</h3>
            <p>{status_html}</p>
            {('<p class="form-note">IP recorded: ' + sig["ip_address"] + '</p>') if sig and sig.get("ip_address") else ''}
        </div>
        '''
    html += f'<p><a class="btn" href="/trainee/{trainee_id}">Back to Trainee Profile</a></p>'
    return html
    
# ---- TRAINEE: ONBOARDING PORTAL ----

@app.route('/onboarding')
@trainee_required
def trainee_onboarding():
    conn = get_db()
    cursor = conn.cursor()
    trainee_id = session.get('trainee_id')
    cursor.execute('''
        SELECT trainees.*, candidates.first_name, candidates.last_name
        FROM trainees LEFT JOIN candidates ON trainees.candidate_id = candidates.id
        WHERE trainees.id = %s
    ''', (trainee_id,))
    trainee = cursor.fetchone()
    cursor.execute('SELECT * FROM onboarding_forms WHERE active = 1 ORDER BY sort_order, created_date')
    forms = cursor.fetchall()
    cursor.execute('SELECT * FROM onboarding_signatures WHERE trainee_id = %s', (trainee_id,))
    sigs = {s['form_id']: s for s in cursor.fetchall()}
    conn.close()

    total  = len(forms)
    signed = sum(1 for f in forms if f['id'] in sigs)
    pct    = int((signed / total * 100)) if total else 0
    name   = trainee['first_name'] if trainee else 'Team Member'

    return render_template(
        'trainee_onboarding.html',
        trainee=trainee,
        forms=forms,
        sigs=sigs,
        signed=signed,
        total=total,
        pct=pct,
        name=name
    )

@app.route('/onboarding/<int:form_id>/sign', methods=['GET', 'POST'])
@trainee_required
def sign_onboarding_form(form_id):
    trainee_id = session.get('trainee_id')
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM onboarding_forms WHERE id = %s AND active = 1', (form_id,))
    form = cursor.fetchone()
    if not form:
        conn.close()
        return redirect('/onboarding')

    cursor.execute('''
        SELECT trainees.*, candidates.first_name, candidates.last_name
        FROM trainees LEFT JOIN candidates ON trainees.candidate_id = candidates.id
        WHERE trainees.id = %s
    ''', (trainee_id,))
    trainee = cursor.fetchone()

    cursor.execute('SELECT * FROM onboarding_signatures WHERE trainee_id = %s AND form_id = %s',
                   (trainee_id, form_id))
    existing_sig = cursor.fetchone()

    if request.method == 'POST':
        signed_name = request.form.get('signed_name', '').strip()
        ip = request.remote_addr
        if not signed_name:
            conn.close()
            return redirect(f'/onboarding/{form_id}/sign')
        if existing_sig:
            cursor.execute('''UPDATE onboarding_signatures
                              SET signed_name=%s, signed_date=NOW(), ip_address=%s
                              WHERE id=%s''',
                           (signed_name, ip, existing_sig['id']))
        else:
            cursor.execute('''INSERT INTO onboarding_signatures
                              (trainee_id, form_id, signed_name, ip_address)
                              VALUES (%s, %s, %s, %s)''',
                           (trainee_id, form_id, signed_name, ip))
        conn.commit()
        conn.close()
        return redirect('/onboarding')

    conn.close()
    full_name = f'{trainee["first_name"]} {trainee["last_name"]}' if trainee else ''
    return render_template('sign_onboarding_form.html', form=form, full_name=full_name, existing_sig=existing_sig)

@app.route('/onboarding-file-trainee/<filename>')
@trainee_required
def view_onboarding_file_trainee(filename):
    return send_from_directory(UPLOAD_FOLDER, filename)


@app.route('/dozens')
def dozens_page():
    return render_template('dozens.html')


# ============ CRM MODULE ============

def init_crm_db():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS leads (
            id INT AUTO_INCREMENT PRIMARY KEY,
            first_name VARCHAR(100) NOT NULL,
            last_name VARCHAR(100) NOT NULL,
            phone VARCHAR(50),
            email VARCHAR(255),
            address TEXT,
            service_type VARCHAR(100),
            status VARCHAR(20) DEFAULT 'new',
            notes TEXT,
            created_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
        )
    ''')
    try:
        cursor.execute('SELECT source FROM leads LIMIT 1')
    except Exception:
        try:
            cursor.execute('ALTER TABLE leads ADD COLUMN source VARCHAR(100)')
        except Exception:
            pass
    try:
        cursor.execute('SELECT city FROM leads LIMIT 1')
    except Exception:
        try:
            cursor.execute('ALTER TABLE leads ADD COLUMN city VARCHAR(50)')
        except Exception:
            pass
    try:
        cursor.execute('SELECT market FROM customers LIMIT 1')
    except Exception:
        try:
            cursor.execute("ALTER TABLE customers ADD COLUMN market VARCHAR(20) DEFAULT 'las-vegas'")
        except Exception:
            pass
    try:
        cursor.execute('''CREATE TABLE IF NOT EXISTS quote_events (
            id INT AUTO_INCREMENT PRIMARY KEY,
            event VARCHAR(20),
            source VARCHAR(100),
            created_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )''')
    except Exception:
        pass
    conn.commit()
    conn.close()

try:
    init_crm_db()
except Exception as e:
    print(f"CRM DB init warning: {e}")


SERVICE_TYPES = [
    'Regular House Cleaning',
    'Deep Cleaning',
    'Move-In Cleaning',
    'Move-Out Cleaning',
    'Office / Commercial Cleaning',
    'Short-Term Rental / Airbnb Turnover',
    'Post-Construction Cleaning',
    'Other',
]

STATUS_LABELS = {
    'new': ('New', '#3498db'),
    'in_progress': ('In Progress', '#f39c12'),
    'done': ('Done', '#27ae60'),
}


def status_badge(status):
    label, color = STATUS_LABELS.get(status, ('Unknown', '#95a5a6'))
    return f'<span style="background:{color};color:white;padding:3px 10px;border-radius:4px;font-size:12px;font-weight:bold;">{label}</span>'


def _source_funnel_html():
    """Views vs leads per source, so you can see which ads actually work."""
    try:
        conn = get_db()
        cur = conn.cursor()
        cur.execute("CREATE TABLE IF NOT EXISTS quote_events (id INT AUTO_INCREMENT PRIMARY KEY, event VARCHAR(20), source VARCHAR(100), created_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP)")
        conn.commit()
        cur.execute("SELECT source, event, COUNT(*) AS n FROM quote_events GROUP BY source, event")
        rows = cur.fetchall()
        conn.close()
    except Exception:
        return ''

    if not rows:
        return ('<div class="application"><h3>Lead Sources</h3>'
                '<p class="form-note">No quote traffic recorded yet. Add '
                '<code>?utm_source=facebook</code> to your ad links to start tracking.</p></div>')

    data = {}
    for r in rows:
        s = r['source'] or 'unknown'
        data.setdefault(s, {'view': 0, 'lead': 0})
        data[s][r['event']] = r['n']

    body = ''
    for s in sorted(data, key=lambda k: -data[k]['view']):
        v = data[s]['view']
        l = data[s]['lead']
        rate = ('%d%%' % round(l * 100.0 / v)) if v else '-'
        body += ('<tr><td>%s</td><td>%d</td><td>%d</td><td><strong>%s</strong></td></tr>'
                 % (s, v, l, rate))

    return ('<div class="application"><h3>Lead Sources</h3>'
            '<table style="width:100%;border-collapse:collapse;" border="1" cellpadding="6">'
            '<tr><th align="left">Source</th><th align="left">Quote views</th>'
            '<th align="left">Leads</th><th align="left">Convert</th></tr>'
            + body + '</table>'
            '<p class="form-note">Tag your ads: caseyscleaning.net/quote?utm_source=facebook</p></div>')


# --- CRM_EMAIL_BUTTONS_V1: copy / email-all buttons -------------------------
import html as _crmeb_html


def _crm_email_buttons(leads):
    """Two buttons (copy all emails, email all in Gmail) from the shown leads."""
    emails = []
    for _ld in (leads or []):
        try:
            _e = _ld.get("email")
        except AttributeError:
            _e = None
        if _e:
            _e = str(_e).strip()
            if _e and "@" in _e and _e not in emails:
                emails.append(_e)
    n = len(emails)
    if n == 0:
        return ('<p style="margin:10px 0;color:#888">'
                'No email addresses among these leads.</p>')
    joined = ",".join(emails)
    j_attr = _crmeb_html.escape(joined, quote=True)
    gmail = ("https://mail.google.com/mail/?view=cm&fs=1&bcc=" +
             _crmeb_html.escape(joined, quote=True) +
             "&su=" + _crmeb_html.escape("A quote from Casey's Cleaning", quote=True))
    return (
        '<div style="margin:10px 0">'
        '<span id="crmeb-emails" style="display:none">' + j_attr + '</span>'
        '<button type="button" class="btn" onclick="crmebCopy()" '
        'style="margin-right:8px">Copy emails (' + str(n) + ')</button>'
        '<a class="btn" href="' + gmail + '" target="_blank" '
        'rel="noopener">Email all in Gmail (' + str(n) + ')</a>'
        '<span id="crmeb-msg" style="margin-left:10px;color:#127a2e"></span>'
        '<script>'
        'function crmebCopy(){'
        'var t=document.getElementById("crmeb-emails").textContent;'
        'navigator.clipboard.writeText(t).then(function(){'
        'document.getElementById("crmeb-msg").textContent="Copied "+'
        't.split(",").length+" emails";},function(){'
        'var ta=document.createElement("textarea");ta.value=t;'
        'document.body.appendChild(ta);ta.select();'
        'try{document.execCommand("copy");'
        'document.getElementById("crmeb-msg").textContent="Copied";}'
        'catch(e){}document.body.removeChild(ta);});}'
        '</script>'
        '</div>')
# --- end CRM_EMAIL_BUTTONS_V1 ----------------------------------------------


@app.route('/crm')
@login_required
def crm_list():
    status_filter = request.args.get('status', 'all')
    city_filter = request.args.get('city', 'all')
    conn = get_db()
    cursor = conn.cursor()
    _where, _params = [], []
    if status_filter != 'all':
        _where.append('status = %s'); _params.append(status_filter)
    if city_filter != 'all':
        _where.append('city = %s'); _params.append(city_filter)
    _q = 'SELECT * FROM leads'
    if _where:
        _q += ' WHERE ' + ' AND '.join(_where)
    _q += ' ORDER BY created_date DESC'
    cursor.execute(_q, tuple(_params))
    leads = cursor.fetchall()
    cursor.execute('SELECT status, COUNT(*) as cnt FROM leads GROUP BY status')
    counts = {row['status']: row['cnt'] for row in cursor.fetchall()}
    total = sum(counts.values())
    conn.close()

    new_count = counts.get('new', 0)
    inprog_count = counts.get('in_progress', 0)
    done_count = counts.get('done', 0)

    filter_links = f'''
    <div style="margin-bottom:15px;">
        <a href="/crm" style="margin-right:10px;color:#3498db;font-weight:bold;">All ({total})</a>
        <a href="/crm?status=new" style="margin-right:10px;color:#3498db;">New ({new_count})</a>
        <a href="/crm?status=in_progress" style="margin-right:10px;color:#f39c12;">In Progress ({inprog_count})</a>
        <a href="/crm?status=done" style="color:#27ae60;">Done ({done_count})</a>
    </div>
    <div style="margin-bottom:15px;">
        <a href="/crm" style="margin-right:10px;color:#8e44ad;font-weight:bold;">All Areas</a>
        <a href="/crm?city=Las+Vegas" style="margin-right:10px;color:#8e44ad;">Las Vegas</a>
        <a href="/crm?city=Salt+Lake+City" style="color:#8e44ad;">Salt Lake City</a>
    </div>
    '''

    html = STYLE + admin_nav() + '<h1>CRM - Leads</h1>'
    html += filter_links
    html += '<p><a class="btn btn-success" href="/crm/new">+ Add Lead</a></p>'
    html += _crm_email_buttons(leads)  # CRM_EMAIL_BUTTONS_V1
    html += _source_funnel_html()

    if not leads:
        html += '<div class="info"><p>No leads yet. Add one manually or share your quote request link with customers: <strong>/quote</strong></p></div>'
    else:
        for lead in leads:
            # Extract photo URLs from notes (format: "... | Photos: url1, url2")
            notes_raw = lead['notes'] or ''
            photo_urls = []
            notes_clean = notes_raw
            if '| Photos:' in notes_raw:
                parts = notes_raw.split('| Photos:', 1)
                notes_clean = parts[0].strip().rstrip('|').strip()
                photo_urls = [u.strip() for u in parts[1].strip().split(',') if u.strip()]

            photo_html = ''
            if photo_urls:
                photo_html = '<div style="margin:8px 0;">'
                photo_html += '<p style="margin:0 0 6px 0;font-size:13px;font-weight:600;">Quote Photos:</p>'
                for url in photo_urls:
                    photo_html += (
                        f'<a href="{url}" target="_blank" rel="noopener">'
                        f'<img src="{url}" style="width:120px;height:90px;object-fit:cover;'
                        f'border-radius:6px;border:2px solid #D4A843;margin-right:8px;'
                        f'margin-bottom:4px;cursor:pointer;" title="Click to view full size">'
                        f'</a>'
                    )
                photo_html += '</div>'

            notes_html = f'<p><strong>Notes:</strong> {notes_clean}</p>' if notes_clean else ''

            _src = None
            try:
                _src = lead["source"]
            except Exception:
                _src = None
            if _src:
                _sc = {'facebook': '#3b5998', 'instagram': '#c13584', 'google': '#0f9d58',
                       'nextdoor': '#8ed500', 'direct': '#6b6259'}.get(str(_src).split('_')[0].lower(), '#b5651d')
                source_badge = f'<span style="background:{_sc};color:#fff;padding:2px 9px;border-radius:10px;font-size:11px;font-weight:600;margin-left:6px;">{_src}</span>'
            else:
                source_badge = ''

            _city = None
            try:
                _city = lead["city"]
            except Exception:
                _city = None
            if _city:
                _cc = {'las vegas': '#c0392b', 'salt lake city': '#2980b9'}.get(str(_city).lower(), '#7f8c8d')
                city_badge = f'<span style="background:{_cc};color:#fff;padding:2px 9px;border-radius:10px;font-size:11px;font-weight:600;margin-left:6px;">{_city}</span>'
            else:
                city_badge = ''

            html += f'''
            <div class="application">
                <h2>{lead["first_name"]} {lead["last_name"]} {status_badge(lead["status"])} {source_badge}{city_badge}</h2>
                <p><strong>Service:</strong> {lead["service_type"] or "Not specified"} &nbsp;|&nbsp;
                   <strong>Phone:</strong> {lead["phone"] or "N/A"} &nbsp;|&nbsp;
                   <strong>Email:</strong> {lead["email"] or "N/A"}</p>
                <p><strong>Address:</strong> {lead["address"] or "Not provided"}</p>
                {notes_html}
                {photo_html}
                <p class="form-note">Added: {str(lead["created_date"])[:10]}</p>
                <a class="btn" href="/crm/{lead["id"]}/edit">Edit / Update</a>
                <form method="POST" action="/leads/{lead["id"]}/convert" onsubmit="return confirm('Convert this lead to a customer?');" style="display:inline-block;margin-top:10px;margin-right:8px;box-shadow:none;padding:0;background:none;">
                    <button class="btn" type="submit" style="background:#28a745;color:#fff;border-color:#28a745;">Convert to Customer</button>
                </form>
                <form method="POST" action="/crm/{lead["id"]}/delete" onsubmit="return confirm('Delete this lead?');"
                      style="display:inline-block;margin-top:10px;box-shadow:none;padding:0;background:none;">
                    <button class="btn btn-danger" type="submit">Delete</button>
                </form>
            </div>
            '''
    return html


def get_marketing_sources_options(selected_id=None):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT id, name FROM marketing_sources ORDER BY name')
    sources = cursor.fetchall()
    conn.close()
    selected_id = str(selected_id) if selected_id else ''
    options = '<option value="">-- Not specified --</option>'
    for s in sources:
        sel = 'selected' if str(s['id']) == selected_id else ''
        options += f'<option value="{s["id"]}" {sel}>{s["name"]}</option>'
    return options


@app.route('/crm/new', methods=['GET', 'POST'])
@login_required
def crm_new():
    if request.method == 'POST':
        conn = get_db()
        cursor = conn.cursor()
        try:
            cursor.execute('''INSERT INTO leads
                          (first_name, last_name, phone, email, address, service_type, status, notes, lead_source_id, city)
                          VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)''',
                       (request.form['first_name'], request.form['last_name'],
                        request.form.get('phone', ''), request.form.get('email', ''),
                        request.form.get('address', ''), request.form.get('service_type', ''),
                        request.form.get('status', 'new'), request.form.get('notes', ''),
                        request.form.get('lead_source_id') or None,
                        request.form.get('city', '') or None))
        except Exception:
            cursor.execute('''INSERT INTO leads
                          (first_name, last_name, phone, email, address, service_type, status, notes, lead_source_id)
                          VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)''',
                       (request.form['first_name'], request.form['last_name'],
                        request.form.get('phone', ''), request.form.get('email', ''),
                        request.form.get('address', ''), request.form.get('service_type', ''),
                        request.form.get('status', 'new'), request.form.get('notes', ''),
                        request.form.get('lead_source_id') or None,
             request.form.get('market', 'las-vegas')))
        conn.commit()
        conn.close()
        return redirect('/crm')

    service_options = ''.join(f'<option value="{s}">{s}</option>' for s in SERVICE_TYPES)
    lead_source_options = get_marketing_sources_options()
    return STYLE + admin_nav() + f'''
    <h1>Add New Lead</h1>
    <form method="POST">
        <label>First Name:</label>
        <input type="text" name="first_name" required>
        <label>Last Name:</label>
        <input type="text" name="last_name" required>
        <label>Phone:</label>
        <input type="tel" name="phone">
        <label>Email:</label>
        <input type="email" name="email">
        <label>Address:</label>
        <input type="text" name="address" placeholder="Street, City, State">
        <label>City / Market:</label>
        <select name="city">  <!--crm-new-city-->
            <option value="">-- Not set --</option>
            <option value="Las Vegas">Las Vegas</option>
            <option value="Salt Lake City">Salt Lake City</option>
        </select>
        <label>Lead Source (how did they hear about us?):</label>
        <select name="lead_source_id">{lead_source_options}</select>
        <label>Service Type:</label>
        <select name="service_type">
            <option value="">-- Select service --</option>
            {service_options}
        </select>
        <label>Status:</label>
        <select name="status">
            <option value="new">New</option>
            <option value="in_progress">In Progress</option>
            <option value="done">Done</option>
        </select>
        <label>Notes:</label>
        <textarea name="notes" rows="3" placeholder="Any notes about this lead..."></textarea>
        <button class="btn btn-success" type="submit">Save Lead</button>
        <a class="btn" href="/crm" style="background:#95a5a6;">Cancel</a>
    </form>
    '''


@app.route('/crm/<int:lead_id>/edit', methods=['GET', 'POST'])
@login_required
def crm_edit(lead_id):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM leads WHERE id = %s', (lead_id,))
    lead = cursor.fetchone()
    if not lead:
        conn.close()
        return redirect('/crm')

    if request.method == 'POST':
        try:
            cursor.execute('''UPDATE leads SET first_name=%s, last_name=%s, phone=%s, email=%s,
                          address=%s, service_type=%s, status=%s, notes=%s, lead_source_id=%s, city=%s WHERE id=%s''',
                       (request.form['first_name'], request.form['last_name'],
                        request.form.get('phone', ''), request.form.get('email', ''),
                        request.form.get('address', ''), request.form.get('service_type', ''),
                        request.form.get('status', 'new'), request.form.get('notes', ''),
                        request.form.get('lead_source_id') or None, request.form.get('city', '') or None, lead_id))
        except Exception:
            cursor.execute('''UPDATE leads SET first_name=%s, last_name=%s, phone=%s, email=%s,
                          address=%s, service_type=%s, status=%s, notes=%s, lead_source_id=%s WHERE id=%s''',
                       (request.form['first_name'], request.form['last_name'],
                        request.form.get('phone', ''), request.form.get('email', ''),
                        request.form.get('address', ''), request.form.get('service_type', ''),
                        request.form.get('status', 'new'), request.form.get('notes', ''),
                        request.form.get('lead_source_id') or None, lead_id))
        conn.commit()
        conn.close()
        return redirect('/crm')

    conn.close()
    service_options = ''
    for s in SERVICE_TYPES:
        sel = 'selected' if lead['service_type'] == s else ''
        service_options += f'<option value="{s}" {sel}>{s}</option>'
    status_options = ''
    for val, (label, color) in STATUS_LABELS.items():
        sel = 'selected' if lead['status'] == val else ''
        status_options += f'<option value="{val}" {sel}>{label}</option>'
    lead_source_options = get_marketing_sources_options(lead.get('lead_source_id'))
    _lc = (lead.get('city') or '')
    _city_opts = ''
    for _cv in ['', 'Las Vegas', 'Salt Lake City']:
        _lbl = _cv if _cv else '-- Not set --'
        _sel = 'selected' if _lc == _cv else ''
        _city_opts += f'<option value="{_cv}" {_sel}>{_lbl}</option>'

    return STYLE + admin_nav() + f'''
    <h1>Edit Lead: {lead["first_name"]} {lead["last_name"]}</h1>
    <form method="POST">
        <label>First Name:</label>
        <input type="text" name="first_name" required value="{lead['first_name']}">
        <label>Last Name:</label>
        <input type="text" name="last_name" required value="{lead['last_name']}">
        <label>Phone:</label>
        <input type="tel" name="phone" value="{lead['phone'] or ''}">
        <label>Email:</label>
        <input type="email" name="email" value="{lead['email'] or ''}">
        <label>Address:</label>
        <input type="text" name="address" value="{lead['address'] or ''}">
        <label>City / Market:</label>
        <select name="city">{_city_opts}</select>  <!--crm-edit-city-->
        <label>Lead Source:</label>
        <select name="lead_source_id">{lead_source_options}</select>
        <label>Service Type:</label>
        <select name="service_type">
            <option value="">-- Select service --</option>
            {service_options}
        </select>
        <label>Status:</label>
        <select name="status">{status_options}</select>
        <label>Notes:</label>
        <textarea name="notes" rows="3">{lead['notes'] or ''}</textarea>
        <button class="btn btn-success" type="submit">Save Changes</button>
        <a class="btn" href="/crm" style="background:#95a5a6;">Cancel</a>
    </form>
    '''


@app.route('/crm/<int:lead_id>/delete', methods=['POST'])
@login_required
def crm_delete(lead_id):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('DELETE FROM leads WHERE id = %s', (lead_id,))
    conn.commit()
    conn.close()
    return redirect('/crm')


QUOTE_BASE = 17.0
QUOTE_PER_BED = 25.0
QUOTE_PER_BATH = 50.0
QUOTE_PER_SQFT = 0.010
QUOTE_MIN = 150.0

QUOTE_TYPE_MULT = {
    'standard': 1.00,
    'deep': 1.43,
    'moveout': 1.60,
    'airbnb': 1.00,
}
QUOTE_FREQ_MULT = {
    'weekly': 0.82,
    'biweekly': 0.90,
    'monthly': 1.00,
    'onetime': 1.15,
}
QUOTE_TYPE_LABEL = {
    'standard': 'Standard Clean',
    'deep': 'Deep Clean',
    'moveout': 'Move-Out Clean',
    'airbnb': 'Airbnb Turnover',
}
QUOTE_FREQ_LABEL = {
    'weekly': 'Weekly',
    'biweekly': 'Every 2 weeks',
    'monthly': 'Monthly',
    'onetime': 'One-time only',
}


def compute_quote(cleaning_type, bedrooms, bathrooms, sqft, frequency, market='las-vegas'):
    """Return (price, label) for a quote configuration."""
    try:
        bedrooms = max(0, min(10, int(bedrooms)))
    except (TypeError, ValueError):
        bedrooms = 3
    try:
        bathrooms = max(0, min(10, int(bathrooms)))
    except (TypeError, ValueError):
        bathrooms = 2
    try:
        sqft = max(0, min(20000, int(sqft)))
    except (TypeError, ValueError):
        sqft = 2000

    ctype = cleaning_type if cleaning_type in QUOTE_TYPE_MULT else 'standard'
    freq = frequency if frequency in QUOTE_FREQ_MULT else 'onetime'

    if market == 'salt-lake-city':
        slc_base = (QUOTE_BASE * 0.90
                    + QUOTE_PER_BED * 0.90 * bedrooms
                    + QUOTE_PER_BATH * 0.90 * bathrooms
                    + QUOTE_PER_SQFT * 0.90 * sqft)
        base = slc_base
        quote_min = QUOTE_MIN * 0.90
    else:
        base = (QUOTE_BASE
                + QUOTE_PER_BED * bedrooms
                + QUOTE_PER_BATH * bathrooms
                + QUOTE_PER_SQFT * sqft)
        quote_min = QUOTE_MIN
    price = base * QUOTE_TYPE_MULT[ctype]

    # deep and move-out cleans are inherently one-off; no frequency discount
    if ctype in ('standard', 'airbnb'):
        price = price * QUOTE_FREQ_MULT[freq]

    if price < quote_min:
        price = quote_min
    return int(round(price)), QUOTE_TYPE_LABEL[ctype]


def detect_source():
    """Where did this visitor come from? utm_source wins, then referrer."""
    try:
        utm = (request.args.get('utm_source') or '').strip().lower()
        if utm:
            return utm[:100]
        ref = (request.referrer or '').lower()
        if not ref:
            return 'direct'
        for name in ('facebook', 'instagram', 'google', 'bing', 'nextdoor',
                     'yelp', 'youtube', 'tiktok', 'twitter', 'linkedin'):
            if name in ref:
                return name
        if 'caseyscleaning' in ref:
            return 'direct'
        return ref.split('/')[2][:100] if '//' in ref else 'other'
    except Exception:
        return 'unknown'


def log_quote_event(event, source):
    try:
        conn = get_db()
        cur = conn.cursor()
        cur.execute("CREATE TABLE IF NOT EXISTS quote_events (id INT AUTO_INCREMENT PRIMARY KEY, event VARCHAR(20), source VARCHAR(100), created_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP)")
        cur.execute("INSERT INTO quote_events (event, source) VALUES (%s, %s)", (event, source))
        conn.commit()
        conn.close()
    except Exception:
        pass


def send_quote_emails(customer_email, customer_name, price, type_label,
                      freq_label, bedrooms, bathrooms, sqft, address, phone, source):
    """Send a lead alert to the owner and the quote to the customer.
    Never raises: any failure is swallowed so the lead/price flow is unaffected."""
    import os, smtplib
    from email.mime.text import MIMEText
    from email.mime.multipart import MIMEMultipart
    api_key = os.environ.get('RESEND_API_KEY')
    owner_email = os.environ.get('GMAIL_USER') or os.environ.get('OWNER_EMAIL')
    from_addr = os.environ.get('MAIL_FROM', 'quotes@caseyscleaning.net')
    if not api_key or not owner_email:
        return False
    try:
        biz = "Casey's Cleaning"
        owner = MIMEMultipart('alternative')
        owner['Subject'] = "New quote lead: %s ($%s)" % (customer_name, price)
        owner['From'] = "Casey's Cleaning <%s>" % from_addr
        owner['To'] = owner_email
        owner.attach(MIMEText(
            "New quote request via %s\n\nName: %s\nEmail: %s\nPhone: %s\n"
            "Address: %s\n\n%s | %s | %s bed / %s bath / %s sqft\n"
            "Estimate sent to customer: $%s\n" % (
                source, customer_name, customer_email, phone or '(not given)',
                address or '(not given)', type_label, freq_label,
                bedrooms, bathrooms, sqft, price), 'plain'))
        cust = MIMEMultipart('alternative')
        cust['Subject'] = "Your free quote from %s" % biz
        cust['From'] = "%s <%s>" % (biz, from_addr)
        cust['To'] = customer_email
        cust['Reply-To'] = owner_email
        cust.attach(MIMEText(
            "Hi %s,\n\nThanks for reaching out to Casey's Cleaning! "
            "Based on what you told us, your estimated price is:\n\n"
            "    $%s  (%s, %s)\n\n"
            "This is an estimate. We'll confirm the final price after a quick "
            "walkthrough, so you only pay for what your home actually needs.\n\n"
            "We'll be in touch shortly to schedule. Reply to this email anytime.\n\n"
            "Casey's Cleaning of Las Vegas\n(702) 506-8918\n" % (
                customer_name, price, type_label, freq_label), 'plain'))
        server = smtplib.SMTP('smtp.resend.com', 587, timeout=15)
        server.starttls()
        server.login('resend', api_key)
        server.sendmail(from_addr, [owner_email], owner.as_string())
        server.sendmail(from_addr, [customer_email], cust.as_string())
        server.quit()
        return True
    except Exception as e:
        import traceback
        print("QUOTE EMAIL FAILED:", repr(e), flush=True)
        traceback.print_exc()
        return False


@app.route('/quote/price', methods=['POST'])
def quote_price():
    """Capture the lead, then return their price."""
    import json as _json
    first_name = (request.form.get('first_name') or '').strip()
    last_name = (request.form.get('last_name') or '').strip()
    phone = (request.form.get('phone') or '').strip()
    email = (request.form.get('email') or '').strip()
    address = (request.form.get('address') or '').strip()
    notes = (request.form.get('notes') or '').strip()

    cleaning_type = request.form.get('cleaning_type', 'standard')
    frequency = request.form.get('frequency', 'onetime')
    bedrooms = request.form.get('bedrooms', '3')
    bathrooms = request.form.get('bathrooms', '2')
    sqft = request.form.get('sqft', '2000')
    source = (request.form.get('source') or 'unknown').strip()[:100]
    city = (request.form.get('city') or '').strip()[:50]

    if not first_name or not email:
        return {'ok': False, 'error': 'Name and email are required.'}, 400

    market = 'salt-lake-city' if 'salt lake' in city.lower() or 'slc' in city.lower() or 'utah' in city.lower() else 'las-vegas'
    price, type_label = compute_quote(cleaning_type, bedrooms, bathrooms, sqft, frequency, market)
    freq_label = QUOTE_FREQ_LABEL.get(frequency, 'One-time only')

    full_notes = "[Quote] %s | %s | Beds: %s | Baths: %s | SqFt: %s | Estimate: $%s" % (
        type_label, freq_label, bedrooms, bathrooms, sqft, price)
    full_notes += " | Offer: $25 off first clean"
    if address:
        full_notes += " | Address: " + address
    if city:
        full_notes += " | Area: " + city
    if notes:
        full_notes += " | Notes: " + notes

    try:
        conn = get_db()
        cursor = conn.cursor()
        try:
            cursor.execute(
                "INSERT INTO leads (first_name, last_name, phone, email, address, service_type, status, notes, source, city) VALUES (%s,%s,%s,%s,%s,%s,'new',%s,%s,%s)",
                (first_name, last_name, phone, email, address, cleaning_type, full_notes, source, city))
        except Exception:
            try:
                cursor.execute(
                    "INSERT INTO leads (first_name, last_name, phone, email, address, service_type, status, notes, source) VALUES (%s,%s,%s,%s,%s,%s,'new',%s,%s)",
                    (first_name, last_name, phone, email, address, cleaning_type, full_notes, source))
            except Exception:
                cursor.execute(
                    "INSERT INTO leads (first_name, last_name, phone, email, address, service_type, status, notes) VALUES (%s,%s,%s,%s,%s,%s,'new',%s)",
                    (first_name, last_name, phone, email, address, cleaning_type, full_notes))
        conn.commit()
        conn.close()
    except Exception as _e:
        import traceback
        print("LEAD INSERT FAILED:", repr(_e), flush=True)
        traceback.print_exc()

    log_quote_event('lead', source)

    try:

        send_quote_emails(email, first_name, price, type_label,

                          freq_label, bedrooms, bathrooms, sqft,

                          address, phone, source)

    except Exception:

        pass

    return {'ok': True, 'price': price, 'type_label': type_label,
            'freq_label': freq_label, 'name': first_name}


@app.route('/quote', methods=['GET', 'POST'])
def quote_request():
    if request.method == 'POST':
        first_name    = request.form.get('first_name', '').strip()
        last_name     = request.form.get('last_name', '').strip()
        phone         = request.form.get('phone', '').strip()
        email         = request.form.get('email', '').strip()
        address       = request.form.get('address', '').strip()
        notes         = request.form.get('notes', '').strip()
        cleaning_type = request.form.get('cleaning_type', 'standard')
        bedrooms      = request.form.get('bedrooms', '3')
        bathrooms     = request.form.get('bathrooms', '2')
        sqft        = request.form.get('sqft', '')
        estimate      = request.form.get('estimate', '0')

        photo_urls = []
        for i in range(1, 4):
            pf = request.files.get(f'photo_{i}')
            if pf and pf.filename:
                try:
                    res = cloudinary.uploader.upload(pf, resource_type='image',
                                                      folder='imhotep_quote_photos',
                                                      use_filename=True, unique_filename=True,
                                                      access_mode='public', type='upload')
                    photo_urls.append(res.get('secure_url', ''))
                except Exception:
                    pass

        full_notes = f"[Quote] Type: {cleaning_type.upper()} | Beds: {bedrooms} | Baths: {bathrooms} | SqFt: {sqft} | Estimate: ${estimate}"
        if notes:
            full_notes += f" | Notes: {notes}"
        if address:
            full_notes += f" | Address: {address}"
        if photo_urls:
            full_notes += " | Photos: " + ", ".join(photo_urls)

        conn = get_db()
        cursor = conn.cursor()
        cursor.execute('''INSERT INTO leads
            (first_name, last_name, phone, email, address, service_type, status, notes)
            VALUES (%s, %s, %s, %s, %s, %s, 'new', %s)''',
            (first_name, last_name, phone, email, address, cleaning_type, full_notes))
        conn.commit()
        conn.close()

        return render_template('quote_thanks.html', name=first_name, estimate=estimate)

    # --- count quote-page visits (Request a Quote clicks) ---
    try:
        _c = get_db()
        _cur = _c.cursor()
        _cur.execute("CREATE TABLE IF NOT EXISTS page_counters (name VARCHAR(64) PRIMARY KEY, count INT NOT NULL DEFAULT 0)")
        _cur.execute("INSERT INTO page_counters (name, count) VALUES ('quote_views', 1) ON DUPLICATE KEY UPDATE count = count + 1")
        _c.commit()
        _c.close()
    except Exception:
        pass

    source = detect_source()
    log_quote_event('view', source)
    return render_quote_page(source)


def render_quote_page(source):
    return """<!DOCTYPE html>
<html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Get Your Free Quote &mdash; Casey's Cleaning</title>
<style>
 *{box-sizing:border-box;}
 body{margin:0;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;
      background:#faf7f4;color:#2f2a26;}
 .topnav{background:#5a3d26;padding:12px 20px;display:flex;align-items:center;
      justify-content:space-between;flex-wrap:wrap;gap:8px;}
 .topnav .brand{color:#fff;font-weight:700;font-size:18px;text-decoration:none;}
 .topnav .brand span{color:#e8b84b;}
 .topnav .navlinks a{color:#f0e6dc;text-decoration:none;font-size:14px;margin-left:18px;}
 .topnav .navlinks a:hover{color:#fff;text-decoration:underline;}
 .backlink{text-align:center;margin-top:18px;}
 .backlink a{color:#8a7f76;font-size:14px;text-decoration:none;}
 .backlink a:hover{color:#b5651d;text-decoration:underline;}
 .hero{background:#6b4a2f;color:#fff;padding:38px 20px 30px;text-align:center;}
 .hero h1{margin:0 0 8px;font-size:28px;}
 .hero p{margin:0;opacity:.9;font-size:15px;}
 .wrap{max-width:640px;margin:-18px auto 40px;padding:0 16px;}
 .card{background:#fff;border:1px solid #e8e0d8;border-radius:12px;
       padding:20px;margin-bottom:16px;}
 .card h2{margin:0 0 4px;font-size:17px;}
 .card .sub{margin:0 0 14px;color:#8a7f76;font-size:13px;}
 .opts{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:10px;}
 .opt{border:2px solid #e8e0d8;border-radius:10px;padding:12px;text-align:center;
      cursor:pointer;background:#fff;transition:.15s;}
 .opt:hover{border-color:#c9a227;}
 .opt.sel{border-color:#b5651d;background:#fdf6ee;}
 .opt b{display:block;font-size:14px;margin-bottom:2px;}
 .opt span{font-size:12px;color:#8a7f76;}
 .row{display:flex;align-items:center;gap:12px;margin-bottom:14px;}
 .row label{flex:0 0 120px;font-size:14px;color:#6b6259;}
 .row input[type=range]{flex:1;}
 .val{flex:0 0 62px;text-align:right;font-weight:600;font-size:14px;}
 .fld{margin-bottom:12px;}
 .fld label{display:block;font-size:13px;color:#6b6259;margin-bottom:4px;}
 .fld input,.fld textarea{width:100%;padding:11px;border:1px solid #d8cfc5;
      border-radius:8px;font-size:15px;font-family:inherit;}
 .two{display:grid;grid-template-columns:1fr 1fr;gap:10px;}
 .btn{width:100%;background:#b5651d;color:#fff;border:0;border-radius:10px;
      padding:15px;font-size:16px;font-weight:600;cursor:pointer;}
 .btn:hover{background:#9c5518;}
 .btn:disabled{background:#c9bcb0;cursor:not-allowed;}
 .locked{text-align:center;padding:22px;background:#fdf6ee;border:2px dashed #e0cdb4;
      border-radius:10px;color:#8a7f76;font-size:14px;}
 .price{text-align:center;padding:8px 0 4px;}
 .price .amt{font-size:46px;font-weight:700;color:#b5651d;line-height:1;}
 .range{text-align:center;font-size:34px;font-weight:700;color:#6b4a2f;line-height:1.1;}
 .price .lbl{color:#8a7f76;font-size:14px;margin-top:6px;}
 .err{color:#b3261e;font-size:13px;margin-top:8px;display:none;}
 .note{font-size:12px;color:#9a8f85;text-align:center;margin-top:10px;}
 .hidden{display:none;}
</style></head><body>
<div class="topnav">
  <a class="brand" href="/">Casey's <span>Cleaning</span></a>
  <div class="navlinks">
    <a href="/">Home</a>
    <a href="/jobs">View Jobs</a>
  </div>
</div>
<div class="hero">
  <h1>Get Your Free Instant Quote</h1>
  <p>See your price the moment you finish &mdash; no waiting on an email.</p>
</div>
<div class="wrap">

  <div class="card">
    <h2>Type of cleaning</h2>
    <p class="sub">Pick what fits your needs</p>
    <div class="opts" id="types"><!-- QUOTE_PHOTOS_V1 -->
      <div class="opt sel" data-v="standard"><img src="https://drive.google.com/thumbnail?id=1qpO4ZFRXdKGfXdPtax5IzzGvx9DtWkK8&sz=w1000" alt="" loading="lazy" style="width:100%;height:90px;object-fit:cover;border-radius:8px;margin-bottom:6px;display:block" onerror="this.style.display='none'"><b>Standard</b><span>Regular upkeep</span></div>
      <div class="opt" data-v="deep"><img src="https://drive.google.com/thumbnail?id=1o9cF-uQB46Q4vHkvMlrIkr7HRIkmOGlk&sz=w1000" alt="" loading="lazy" style="width:100%;height:90px;object-fit:cover;border-radius:8px;margin-bottom:6px;display:block" onerror="this.style.display='none'"><b>Deep Clean</b><span>Top to bottom</span></div>
      <div class="opt" data-v="moveout"><img src="https://drive.google.com/thumbnail?id=11Ac_4QcqdzKNyXhtcQH8QhXdJWEi11Sa&sz=w1000" alt="" loading="lazy" style="width:100%;height:90px;object-fit:cover;border-radius:8px;margin-bottom:6px;display:block" onerror="this.style.display='none'"><b>Move-Out</b><span>Ready for new</span></div>
      <div class="opt" data-v="airbnb"><img src="https://drive.google.com/thumbnail?id=1naqHHAFwmYxO76LyrzFTLjQgUjmQpoeY&sz=w1000" alt="" loading="lazy" style="width:100%;height:90px;object-fit:cover;border-radius:8px;margin-bottom:6px;display:block" onerror="this.style.display='none'"><b>Airbnb</b><span>Rental turnover</span></div>
    </div>
  </div>

  <div class="card" id="freqcard">
    <h2>How often?</h2>
    <p class="sub">Recurring service saves you money</p>
    <div class="opts" id="freqs">
      <div class="opt" data-v="weekly"><b>Weekly</b><span>Best value</span></div>
      <div class="opt sel" data-v="biweekly"><b>Every 2 weeks</b><span>Most popular</span></div>
      <div class="opt" data-v="monthly"><b>Monthly</b><span>Light upkeep</span></div>
      <div class="opt" data-v="onetime"><b>One-time</b><span>Just once</span></div>
    </div>
  </div>

  <div class="card">
    <h2>Home size</h2>
    <p class="sub">Adjust to match your home</p>
    <div class="row"><label>Bedrooms</label>
      <input type="range" id="bed" min="0" max="7" step="1" value="3">
      <div class="val" id="bedv">3</div></div>
    <div class="row"><label>Bathrooms</label>
      <input type="range" id="bath" min="1" max="6" step="1" value="2">
      <div class="val" id="bathv">2</div></div>
    <div class="row"><label>Square feet</label>
      <input type="range" id="sqft" min="500" max="6000" step="100" value="2000">
      <div class="val" id="sqftv">2000</div></div>
  </div>

  <div class="card" id="rangecard">
    <p class="sub" style="text-align:center;margin:0 0 6px;">Ballpark range for a home like yours</p>
    <div class="range" id="range">$210 &ndash; $250</div>
    <p class="note" id="rangenote">Enter your info below to lock in your <strong>exact price</strong> &mdash; and take $25 off your first clean.</p>
  </div>

  <div class="card" id="gate">
    <h2>See your exact price &mdash; and save $25</h2>
    <div style="background:#e8f8f0;border:1px solid #27ae60;border-radius:8px;padding:10px 12px;margin:0 0 12px;text-align:center;color:#1e8449;font-weight:600;">&#127881; $25 off your first clean when you lock in today</div>
    <p class="sub">Enter your info to reveal your exact price and claim your discount. No cost, no obligation.</p>
    <div class="fld"><label>Which area? *</label>
      <select id="city" style="width:100%;padding:10px;border:1px solid #ccc;border-radius:8px;font-size:16px;">
        <option value="Las Vegas">Las Vegas</option>
        <option value="Salt Lake City">Salt Lake City</option>
      </select>
    </div>
    <div class="two">
      <div class="fld"><label>First name *</label><input id="fn" required></div>
      <div class="fld"><label>Email *</label><input id="em" type="email" required></div>
    </div>
    <!-- kept in the DOM so the JS still works; submitted empty -->
    <div class="fld hidden"><label>Last name</label><input id="ln"></div>
    <div class="fld"><label>Phone (optional)</label><input id="ph" type="tel"></div>
    <div class="fld"><label>Address (optional)</label><input id="ad"></div>
    <button class="btn" id="go">Get My Exact Price &amp; $25 Off</button>
    <div class="err" id="err"></div>
    <p class="note">No obligation. We'll never share your information.</p>
  </div>

  <div class="card hidden" id="result">
    <div class="price">
      <div class="amt" id="amt">$0</div>
      <div class="lbl" id="lbl"></div>
    </div>
    <p class="note" id="thanks"></p>
  </div>

  <div class="backlink"><a href="/">&larr; Back to Casey's Cleaning</a></div>

</div>
<script>
var SOURCE = "__SOURCE__";
var state = {type:'standard', freq:'biweekly'};

function pick(boxId, key){
  var box = document.getElementById(boxId);
  box.addEventListener('click', function(e){
    var t = e.target.closest('.opt');
    if(!t) return;
    box.querySelectorAll('.opt').forEach(function(o){o.classList.remove('sel');});
    t.classList.add('sel');
    state[key] = t.getAttribute('data-v');
    toggleFreq();
    estimate();
  });
}
pick('types','type');
pick('freqs','freq');

function toggleFreq(){
  var fc = document.getElementById('freqcard');
  if(state.type === 'deep' || state.type === 'moveout'){ fc.classList.add('hidden'); }
  else { fc.classList.remove('hidden'); }
}
toggleFreq();

var TYPE_MULT = {standard:1.00, deep:1.43, moveout:1.60, airbnb:1.00};
var FREQ_MULT = {weekly:0.82, biweekly:0.90, monthly:1.00, onetime:1.15};

function estimate(){
  var bed  = +document.getElementById('bed').value;
  var bath = +document.getElementById('bath').value;
  var sqft = +document.getElementById('sqft').value;
  var p = 17 + 25*bed + 50*bath + 0.010*sqft;
  p = p * (TYPE_MULT[state.type] || 1);
  if(state.type === 'standard' || state.type === 'airbnb'){
    p = p * (FREQ_MULT[state.freq] || 1);
  }
  if(p < 150) p = 150;
  var lo = Math.floor((p * 0.80) / 5) * 5;
  var hi = Math.ceil((p * 1.22) / 5) * 5;
  document.getElementById('range').innerHTML = '$' + lo + ' &ndash; $' + hi;
}

['bed','bath','sqft'].forEach(function(id){
  var el = document.getElementById(id);
  el.addEventListener('input', function(){
    document.getElementById(id+'v').textContent = el.value;
    estimate();
  });
});

estimate();

/* LEAD_CITY_PRESELECT: /quote?city=slc or ?city=lv pre-picks the area */
(function(){
  var cp = (new URLSearchParams(location.search).get('city')||'').toLowerCase();
  var sel = document.getElementById('city');
  if(!sel) return;
  if(cp==='slc'||cp==='saltlake'||cp==='salt-lake'||cp==='ut'){ sel.value='Salt Lake City'; }
  else if(cp==='lv'||cp==='vegas'||cp==='lasvegas'||cp==='nv'){ sel.value='Las Vegas'; }
})();

document.getElementById('go').addEventListener('click', function(){
  var fn = document.getElementById('fn').value.trim();
  var ph = document.getElementById('ph').value.trim();
  var em = document.getElementById('em').value.trim();
  var err = document.getElementById('err');
  if(!fn || !em){
    err.textContent = 'Please enter your name and email.';
    err.style.display = 'block';
    return;
  }
  err.style.display = 'none';
  var btn = this;
  btn.disabled = true; btn.textContent = 'Locking in your price...';

  var d = new FormData();
  d.append('first_name', fn);
  d.append('last_name', document.getElementById('ln').value.trim());
  d.append('phone', ph);
  d.append('email', em);
  d.append('address', document.getElementById('ad').value.trim());
  d.append('cleaning_type', state.type);
  d.append('frequency', state.freq);
  d.append('bedrooms', document.getElementById('bed').value);
  d.append('bathrooms', document.getElementById('bath').value);
  d.append('sqft', document.getElementById('sqft').value);
  d.append('source', SOURCE);
  d.append('city', (document.getElementById('city')||{}).value || '');

  fetch('/quote/price', {method:'POST', body:d})
    .then(function(r){ return r.json(); })
    .then(function(j){
      if(!j.ok){ throw new Error(j.error || 'error'); }
      document.getElementById('gate').classList.add('hidden');
      document.getElementById('rangecard').classList.add('hidden');
      var res = document.getElementById('result');
      res.classList.remove('hidden');
      document.getElementById('amt').textContent = '$' + j.price;
      var lbl = j.type_label;
      if(state.type === 'standard' || state.type === 'airbnb'){ lbl += ' \u00b7 ' + j.freq_label; }
      document.getElementById('lbl').textContent = lbl;
      var _disc = Math.max(0, j.price - 25);
      document.getElementById('amt').innerHTML = '$' + j.price + ' <span style="font-size:15px;color:#27ae60;">&rarr; $' + _disc + ' with $25 off your first clean</span>';
      document.getElementById('thanks').textContent =
        'Thanks ' + j.name + '! Your free quote is on its way to your inbox. We\\'ll confirm the final price after a quick walkthrough, so you only pay for what your home actually needs.';
      res.scrollIntoView({behavior:'smooth'});
    })
    .catch(function(){
      btn.disabled = false; btn.textContent = 'Lock In My Price';
      err.textContent = 'Something went wrong. Please call us at (702) 506-8918.';
      err.style.display = 'block';
    });
});
</script>
</body></html>""".replace("__SOURCE__", source)


@app.route('/customers')
@login_required
def customers_list():
    from flask import request
    market = request.args.get('market', 'all')
    conn = get_db()
    cursor = conn.cursor()
    if market == 'las-vegas':
        cursor.execute('SELECT * FROM customers WHERE market = %s ORDER BY created_date DESC', ('las-vegas',))
    elif market == 'salt-lake-city':
        cursor.execute('SELECT * FROM customers WHERE market = %s ORDER BY created_date DESC', ('salt-lake-city',))
    else:
        cursor.execute('SELECT * FROM customers ORDER BY created_date DESC')
    customers = cursor.fetchall()
    conn.close()

    market_links = '<div style="margin-bottom:15px;"><a href="/customers" style="margin-right:10px;color:#3498db;font-weight:bold;">All</a> <a href="/customers?market=las-vegas" style="margin-right:10px;color:#8e44ad;">Las Vegas</a> <a href="/customers?market=salt-lake-city" style="color:#8e44ad;">Salt Lake City</a></div>'
    html = STYLE + admin_nav() + '<h1>Customers</h1>'
    html += market_links
    html += '<p><a class="btn btn-success" href="/customers/new">+ Add Customer</a></p>'

    if not customers:
        html += '<div class="info"><p>No customers yet. Add one manually to get started.</p></div>'
    else:
        for c in customers:
            active_label = 'Active' if c['active'] else 'Inactive'
            active_color = '#27ae60' if c['active'] else '#95a5a6'
            html += f'''
            <div class="application">
                <h2>{c["first_name"]} {c["last_name"]} <span style="font-size:13px;color:{active_color};">({active_label})</span></h2>
                <p><strong>Phone:</strong> {c["phone"] or "N/A"} &nbsp;|&nbsp;
                   <strong>Email:</strong> {c["email"] or "N/A"}</p>
                <p><strong>Address:</strong> {c["address"] or "Not provided"}</p>
                <p class="form-note">Added: {str(c["created_date"])[:10]}</p>
                <a class="btn" href="/customers/{c["id"]}/edit">Edit</a>
            </div>
            '''
    return html


@app.route('/customers/new', methods=['GET', 'POST'])
@login_required
def customers_new():
    if request.method == 'POST':
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute('''INSERT INTO customers
                          (first_name, last_name, phone, email, address, active, lead_source_id, market)
                          VALUES (%s, %s, %s, %s, %s, %s, %s, %s)''',
                       (request.form['first_name'], request.form['last_name'],
                        request.form.get('phone', ''), request.form.get('email', ''),
                        request.form.get('address', ''),
                        1 if request.form.get('active') == 'on' else 0,
                        request.form.get('lead_source_id') or None))
        conn.commit()
        conn.close()
        return redirect('/customers')

    lead_source_options = get_marketing_sources_options()
    return STYLE + admin_nav() + f'''
    <h1>Add New Customer</h1>
    <form method="POST">
        <label>First Name:</label>
        <input type="text" name="first_name" required>
        <label>Last Name:</label>
        <input type="text" name="last_name" required>
        <label>Phone:</label>
        <input type="tel" name="phone">
        <label>Email:</label>
        <input type="email" name="email">
        <label>Address:</label>
        <input type="text" name="address" placeholder="Street, City, State">
        <label>Lead Source:</label>
        <select name="lead_source_id">{lead_source_options}</select>
        <label><input type="checkbox" name="active" checked style="width:auto;display:inline-block;margin-right:6px;">Active customer</label>
        <button class="btn btn-success" type="submit">Save Customer</button>
        <a class="btn" href="/customers" style="background:#95a5a6;">Cancel</a>
    </form>
    '''


@app.route('/customers/<int:customer_id>/edit', methods=['GET', 'POST'])
@login_required
def customers_edit(customer_id):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM customers WHERE id = %s', (customer_id,))
    customer = cursor.fetchone()
    if not customer:
        conn.close()
        return redirect('/customers')

    if request.method == 'POST':
        cursor.execute('''UPDATE customers SET first_name=%s, last_name=%s, phone=%s,
                          email=%s, address=%s, active=%s, lead_source_id=%s WHERE id=%s''',
                       (request.form['first_name'], request.form['last_name'],
                        request.form.get('phone', ''), request.form.get('email', ''),
                        request.form.get('address', ''),
                        1 if request.form.get('active') == 'on' else 0,
                        request.form.get('lead_source_id') or None, customer_id))
        conn.commit()
        conn.close()
        return redirect('/customers')

    conn.close()
    checked = 'checked' if customer['active'] else ''
    lead_source_options = get_marketing_sources_options(customer.get('lead_source_id'))
    return STYLE + admin_nav() + f'''
    <h1>Edit Customer: {customer["first_name"]} {customer["last_name"]}</h1>
    <form method="POST">
        <label>First Name:</label>
        <input type="text" name="first_name" required value="{customer['first_name']}">
        <label>Last Name:</label>
        <input type="text" name="last_name" required value="{customer['last_name']}">
        <label>Phone:</label>
        <input type="tel" name="phone" value="{customer['phone'] or ''}">
        <label>Email:</label>
        <input type="email" name="email" value="{customer['email'] or ''}">
        <label>Address:</label>
        <input type="text" name="address" value="{customer['address'] or ''}">
        <label>Lead Source:</label>
        <select name="lead_source_id">{lead_source_options}</select>
        <label><input type="checkbox" name="active" {checked} style="width:auto;display:inline-block;margin-right:6px;">Active customer</label>
        <button class="btn btn-success" type="submit">Save Changes</button>
        <a class="btn" href="/customers" style="background:#95a5a6;">Cancel</a>
    </form>
    '''


JOB_STATUS_LABELS = {
    'pending_confirmation': ('Pending Confirmation', '#9b59b6'),
    'scheduled': ('Scheduled', '#3498db'),
    'in_progress': ('In Progress', '#f39c12'),
    'completed': ('Completed', '#27ae60'),
    'rescheduled': ('Rescheduled', '#e67e22'),
    'cancelled': ('Cancelled', '#c0392b'),
}

RECURRENCE_LABELS = {
    'one_time': 'One-Time',
    'weekly': 'Weekly',
    'biweekly': 'Biweekly',
    'monthly': 'Monthly',
}

def format_job_time(t):
    """pymysql returns TIME columns as datetime.timedelta, not a clock time --
    str(timedelta)[:5] breaks for any single-digit hour (e.g. 9:00 AM jobs)."""
    if not t:
        return ''
    total_seconds = int(t.total_seconds())
    hours = (total_seconds // 3600) % 24
    minutes = (total_seconds % 3600) // 60
    return f'{hours:02d}:{minutes:02d}'


CREW_ROLES = ['floor', 'bathroom', 'duster']


def job_status_badge(status):
    label, color = JOB_STATUS_LABELS.get(status, ('Unknown', '#95a5a6'))
    return f'<span style="background:{color};color:white;padding:3px 10px;border-radius:4px;font-size:12px;font-weight:bold;">{label}</span>'


@app.route('/employee/new', methods=['GET', 'POST'])
@login_required
def employee_new():
    conn = get_db(); cursor = conn.cursor()
    for _col, _ddl in (("pay_rate", "ALTER TABLE candidates ADD COLUMN pay_rate DECIMAL(6,2)"),
                       ("work_state", "ALTER TABLE candidates ADD COLUMN work_state VARCHAR(2)")):
        try:
            cursor.execute("SELECT " + _col + " FROM candidates LIMIT 1")
        except Exception:
            try:
                cursor.execute(_ddl)
            except Exception:
                pass
    conn.commit()
    if request.method == 'POST':
        from_id = (request.form.get('from_candidate_id') or '').strip()
        if from_id:
            st2 = ((request.form.get('work_state') or 'NV').strip().upper()[:2]) or 'NV'
            rate2 = (request.form.get('pay_rate') or '').strip()
            cursor.execute("SELECT id FROM trainees WHERE candidate_id=%s", (from_id,))
            if cursor.fetchone():
                conn.close()
                return redirect('/staff/' + str(from_id))
            cursor.execute("SELECT email FROM candidates WHERE id=%s", (from_id,))
            _cr = cursor.fetchone()
            _em = (_cr["email"] if (_cr and _cr.get("email")) else ("emp" + str(from_id) + "@caseyscleaning.net"))
            while True:
                code = generate_access_code()
                cursor.execute('SELECT 1 FROM trainees WHERE access_code = %s', (code,))
                if not cursor.fetchone():
                    break
            cursor.execute('INSERT INTO trainees (candidate_id, email, access_code) VALUES (%s,%s,%s)',
                           (from_id, _em, code))
            cursor.execute("UPDATE candidates SET status='Active', hired=1, pay_rate=%s, work_state=%s WHERE id=%s",
                           (float(rate2) if rate2 else None, st2, from_id))
            conn.commit(); conn.close()
            return redirect('/staff/' + str(from_id))
        fn = (request.form.get('first_name') or '').strip()
        ln = (request.form.get('last_name') or '').strip()
        em = (request.form.get('email') or '').strip()
        ph = (request.form.get('phone') or '').strip()
        st = ((request.form.get('work_state') or 'NV').strip().upper()[:2]) or 'NV'
        rate = (request.form.get('pay_rate') or '').strip()
        if fn and ln and em:
            cursor.execute(
                "INSERT INTO candidates (first_name, last_name, email, phone, status, hired, applied_date, pay_rate, work_state) VALUES (%s,%s,%s,%s,'Active',1,NOW(),%s,%s)",
                (fn, ln, em, ph, float(rate) if rate else None, st))
            cid = cursor.lastrowid
            while True:
                code = generate_access_code()
                cursor.execute('SELECT 1 FROM trainees WHERE access_code = %s', (code,))
                if not cursor.fetchone():
                    break
            cursor.execute('INSERT INTO trainees (candidate_id, email, access_code) VALUES (%s,%s,%s)',
                           (cid, em, code))
            conn.commit(); conn.close()
            return redirect('/staff/' + str(cid))
        conn.close()
        return redirect('/employee/new')
    cursor.execute("""
        SELECT candidates.id AS id, candidates.first_name AS fn, candidates.last_name AS ln, candidates.status AS status
        FROM candidates
        LEFT JOIN trainees ON trainees.candidate_id = candidates.id
        WHERE trainees.id IS NULL
        ORDER BY candidates.first_name
    """)
    applicants = cursor.fetchall()
    conn.close()
    html = STYLE + admin_nav() + '<h1>Add Employee</h1>'
    if applicants:
        html += '<div class="application" style="max-width:460px;"><h2>Add from an applicant</h2>'
        html += '<p class="form-note">Promote someone who already applied &mdash; their info is on file, just set pay.</p>'
        html += '<form method="POST" action="/employee/new">'
        html += '<p><label>Applicant<br><select name="from_candidate_id" required style="width:100%;padding:8px;">'
        for _a in applicants:
            _stat = (" (" + str(_a["status"]) + ")") if _a.get("status") else ""
            html += '<option value="' + str(_a["id"]) + '">' + str(_a["fn"]) + ' ' + str(_a["ln"]) + _stat + '</option>'
        html += '</select></label></p>'
        html += '<p><label>Work state<br><select name="work_state" style="padding:8px;"><option value="NV">NV (Las Vegas)</option><option value="UT">UT (Salt Lake)</option></select></label></p>'
        html += '<p><label>Hourly pay rate<br>$<input type="number" step="0.01" min="0" name="pay_rate" style="width:120px;padding:8px;"></label></p>'
        html += '<button class="btn btn-success" type="submit">Add to Crew</button>'
        html += '</form></div>'
        html += '<h2 style="margin-top:22px;">Or add someone new</h2>'
    html += '<p class="form-note">Adds someone directly as active crew, for a hire who did not apply online. They appear on Staff, Availability, and Payroll right away.</p>'
    html += '<form method="POST" action="/employee/new" style="max-width:420px;">'
    html += '<p><label>First name *<br><input name="first_name" required style="width:100%;padding:8px;"></label></p>'
    html += '<p><label>Last name *<br><input name="last_name" required style="width:100%;padding:8px;"></label></p>'
    html += '<p><label>Email *<br><input type="email" name="email" required style="width:100%;padding:8px;"></label></p>'
    html += '<p><label>Phone<br><input name="phone" style="width:100%;padding:8px;"></label></p>'
    html += '<p><label>Work state<br><select name="work_state" style="padding:8px;"><option value="NV">NV (Las Vegas)</option><option value="UT">UT (Salt Lake)</option></select></label></p>'
    html += '<p><label>Hourly pay rate<br>$<input type="number" step="0.01" min="0" name="pay_rate" style="width:120px;padding:8px;"></label></p>'
    html += '<button class="btn btn-success" type="submit">Add Employee</button> <a class="btn" href="/staff" style="background:#95a5a6;">Cancel</a>'
    html += '</form>'
    return html


@app.route('/employee/<int:candidate_id>/deactivate', methods=['POST'])
@login_required
def employee_deactivate(candidate_id):
    conn = get_db(); cursor = conn.cursor()
    try:
        cursor.execute("UPDATE candidates SET status='Inactive' WHERE id=%s", (candidate_id,))
        conn.commit()
    except Exception:
        pass
    conn.close()
    return redirect('/staff')


@app.route('/employee/<int:candidate_id>/reactivate', methods=['POST'])
@login_required
def employee_reactivate(candidate_id):
    conn = get_db(); cursor = conn.cursor()
    try:
        cursor.execute("UPDATE candidates SET status='Active' WHERE id=%s", (candidate_id,))
        conn.commit()
    except Exception:
        pass
    conn.close()
    return redirect('/staff/' + str(candidate_id))


@app.route('/employee/<int:candidate_id>/delete', methods=['POST'])
@login_required
def employee_delete(candidate_id):
    conn = get_db(); cursor = conn.cursor()
    try:
        cursor.execute("SELECT id FROM trainees WHERE candidate_id=%s", (candidate_id,))
        _trows = cursor.fetchall()
    except Exception:
        _trows = []
    for _t in _trows:
        for _sql in ("DELETE FROM module_progress WHERE trainee_id=%s",
                     "DELETE FROM trainee_documents WHERE trainee_id=%s"):
            try:
                cursor.execute(_sql, (_t["id"],))
            except Exception:
                pass
    for _sql in ("DELETE FROM time_punches WHERE candidate_id=%s",
                 "DELETE FROM staff_availability WHERE candidate_id=%s",
                 "DELETE FROM phone_interviews WHERE candidate_id=%s",
                 "DELETE FROM trainees WHERE candidate_id=%s",
                 "DELETE FROM candidates WHERE id=%s"):
        try:
            cursor.execute(_sql, (candidate_id,))
        except Exception:
            pass
    conn.commit(); conn.close()
    return redirect('/staff')


@app.route('/employee/<int:candidate_id>/payment', methods=['POST'])
@login_required
def employee_payment(candidate_id):
    conn = get_db(); cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS payroll_payments (
            id INT AUTO_INCREMENT PRIMARY KEY,
            candidate_id INT,
            period_start DATE, period_end DATE,
            amount_paid DECIMAL(9,2), pay_date DATE,
            method VARCHAR(40), proof_url VARCHAR(500), notes VARCHAR(500),
            created_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.commit()
    amount = (request.form.get('amount_paid') or '').strip()
    pay_date = (request.form.get('pay_date') or '').strip() or None
    method = (request.form.get('method') or '').strip()[:40]
    ps = (request.form.get('period_start') or '').strip() or None
    pe = (request.form.get('period_end') or '').strip() or None
    notes = (request.form.get('notes') or '').strip()[:500]
    proof_url = None
    if 'proof' in request.files:
        pf = request.files['proof']
        if pf and pf.filename:
            try:
                _up = cloudinary.uploader.upload(pf, resource_type="auto", folder="payment_proofs")
                proof_url = _up.get('secure_url')
            except Exception:
                proof_url = None
    try:
        cursor.execute(
            "INSERT INTO payroll_payments (candidate_id, period_start, period_end, amount_paid, pay_date, method, proof_url, notes) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
            (candidate_id, ps, pe, float(amount) if amount else None, pay_date, method, proof_url, notes))
        conn.commit()
    except Exception:
        pass
    conn.close()
    return redirect('/staff/' + str(candidate_id))


def get_crew_roster():
    """Real crew roster -- people who've actually been hired and trained,
    not candidates.status (which is set manually and not kept current)."""
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
        SELECT candidates.id, candidates.first_name, candidates.last_name
        FROM trainees
        JOIN candidates ON trainees.candidate_id = candidates.id
        WHERE (candidates.status IS NULL OR candidates.status <> 'Inactive')
        ORDER BY candidates.first_name
    ''')
    roster = cursor.fetchall()
    conn.close()
    return roster


def crew_options(roster, selected_id):
    selected_id = str(selected_id) if selected_id else ''
    opts = '<option value="">-- none --</option>'
    for person in roster:
        sel = 'selected' if str(person['id']) == selected_id else ''
        opts += f'<option value="{person["id"]}" {sel}>{person["first_name"]} {person["last_name"]}</option>'
    return opts


def save_job_crew(cursor, job_id, form):
    cursor.execute('DELETE FROM cleaning_job_crew WHERE cleaning_job_id=%s', (job_id,))
    lead_role = form.get('lead_role', '')
    for role in CREW_ROLES:
        candidate_id = form.get(f'{role}_candidate_id', '')
        if candidate_id:
            is_lead = 1 if lead_role == role else 0
            cursor.execute(
                'INSERT INTO cleaning_job_crew (cleaning_job_id, candidate_id, role, is_lead) VALUES (%s, %s, %s, %s)',
                (job_id, candidate_id, role, is_lead)
            )


def next_recurrence_date(base_date, recurrence_rule):
    '''Given a job's date and its recurrence pattern, return the next occurrence's date.'''
    if recurrence_rule == 'weekly':
        return base_date + timedelta(days=7)
    elif recurrence_rule == 'biweekly':
        return base_date + timedelta(days=14)
    elif recurrence_rule == 'monthly':
        month = base_date.month + 1
        year = base_date.year
        if month > 12:
            month = 1
            year += 1
        day = min(base_date.day, calendar.monthrange(year, month)[1])
        return base_date.replace(year=year, month=month, day=day)
    return None


def create_next_occurrence(cursor, customer_id, scheduled_date_str, scheduled_time, service_type, recurrence_rule, price, form):
    '''Creates the next visit for a recurring job, in Pending Confirmation status,
    carrying forward the same crew -- nothing here books itself; it just waits
    until you've actually confirmed the date with the client.'''
    base_date = datetime.strptime(scheduled_date_str, '%Y-%m-%d').date()
    next_date = next_recurrence_date(base_date, recurrence_rule)
    if not next_date:
        return
    cursor.execute('''INSERT INTO cleaning_jobs
        (customer_id, scheduled_date, scheduled_time, service_type, status, recurrence_rule, price, notes)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)''',
        (customer_id, next_date, scheduled_time, service_type, 'pending_confirmation', recurrence_rule, price, ''))
    new_job_id = cursor.lastrowid
    save_job_crew(cursor, new_job_id, form)


def job_form_html(job, crew_by_role, lead_role, customers, roster, action_url, title, submit_label):
    customer_options = '<option value="">-- Select customer --</option>'
    for c in customers:
        sel = 'selected' if job and str(job['customer_id']) == str(c['id']) else ''
        customer_options += f'<option value="{c["id"]}" {sel}>{c["first_name"]} {c["last_name"]}</option>'

    service_options = '<option value="">-- Select service --</option>'
    for s in SERVICE_TYPES:
        sel = 'selected' if job and job['service_type'] == s else ''
        service_options += f'<option value="{s}" {sel}>{s}</option>'

    status_options = ''
    current_status = job['status'] if job else 'scheduled'
    for val, (label, color) in JOB_STATUS_LABELS.items():
        sel = 'selected' if current_status == val else ''
        status_options += f'<option value="{val}" {sel}>{label}</option>'

    recurrence_options = ''
    current_recurrence = job['recurrence_rule'] if job and job['recurrence_rule'] else 'one_time'
    for val, label in RECURRENCE_LABELS.items():
        sel = 'selected' if current_recurrence == val else ''
        recurrence_options += f'<option value="{val}" {sel}>{label}</option>'

    crew_rows = ''
    for role in CREW_ROLES:
        opts = crew_options(roster, crew_by_role.get(role))
        checked = 'checked' if lead_role == role else ''
        crew_rows += f'''
        <tr>
            <td style="padding:6px 10px;text-transform:capitalize;">{role}</td>
            <td style="padding:6px 10px;"><select name="{role}_candidate_id" style="margin:0;">{opts}</select></td>
            <td style="padding:6px 10px;"><input type="radio" name="lead_role" value="{role}" {checked} style="width:auto;"> Lead</td>
        </tr>
        '''

    scheduled_date = job['scheduled_date'] if job else ''
    scheduled_time = format_job_time(job['scheduled_time']) if job else ''
    price = job['price'] if job and job['price'] is not None else ''
    notes = job['notes'] if job and job['notes'] else ''

    return STYLE + admin_nav() + f'''
    <h1>{title}</h1>
    <form method="POST" action="{action_url}">
        <label>Customer:</label>
        <select name="customer_id" required>{customer_options}</select>
        <label>Date:</label>
        <input type="date" name="scheduled_date" required value="{scheduled_date}">
        <label>Time:</label>
        <input type="time" name="scheduled_time" value="{scheduled_time}">
        <label>Service Type:</label>
        <select name="service_type">{service_options}</select>
        <label>Status:</label>
        <select name="status">{status_options}</select>
        <label>Recurrence:</label>
        <select name="recurrence_rule">{recurrence_options}</select>
        <label>Price (reference only -- estimates come from QuickBooks):</label>
        <input type="number" name="price" step="0.01" value="{price}">
        <label>Crew:</label>
        <table style="margin-bottom:1rem;">{crew_rows}</table>
        <label>Notes:</label>
        <textarea name="notes" rows="3">{notes}</textarea>
        <button class="btn btn-success" type="submit">{submit_label}</button>
        <a class="btn" href="/schedule" style="background:#95a5a6;">Cancel</a>
    </form>
    '''


WIZ_CSS = '<style>.wiz{max-width:560px;margin:60px auto;background:#fff;border-radius:14px;box-shadow:0 4px 24px rgba(0,0,0,.10);padding:40px 36px}.wiz h2{color:#2c3e50;margin-bottom:8px;font-size:1.5em}.wiz p{color:#666;margin-bottom:24px}.step-ind{color:#aaa;font-size:.85em;margin-bottom:18px}.banner{background:#eaf6ff;border-left:4px solid #3498db;padding:10px 16px;border-radius:0 7px 7px 0;margin-bottom:24px;color:#2c3e50;font-weight:600}.wlabel{font-weight:600;color:#2c3e50;display:block;margin-bottom:8px}.winput,.wselect{width:100%;padding:11px 14px;border:1px solid #ddd;border-radius:7px;font-size:1em;margin-bottom:20px;box-sizing:border-box}.wnext{background:#3498db;color:#fff;padding:13px 32px;border:none;border-radius:8px;font-size:1em;font-weight:600;cursor:pointer;width:100%}.wback{color:#888;font-size:.9em;display:block;margin-top:14px;text-align:center;text-decoration:none}.wyes{background:#2ecc71;color:#fff;display:inline-block;padding:14px 32px;border-radius:8px;font-size:1.05em;font-weight:600;text-decoration:none;margin-right:12px}.wno{background:#e74c3c;color:#fff;display:inline-block;padding:14px 32px;border-radius:8px;font-size:1.05em;font-weight:600;text-decoration:none}.tile-grid{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-bottom:20px}.tile{border:2px solid #ddd;border-radius:8px;padding:14px 10px;text-align:center;cursor:pointer;background:#fff;font-size:.95em}.tile input{display:none}.tile.sel{border-color:#3498db;background:#eaf6ff;font-weight:600}.recur-grid{display:grid;grid-template-columns:1fr 1fr 1fr;gap:10px;margin-bottom:20px}.staff-list{display:flex;flex-direction:column;gap:8px;margin-bottom:20px}.sitem{display:flex;align-items:center;gap:10px;padding:10px 14px;border:2px solid #eee;border-radius:8px;cursor:pointer}.sitem:hover{border-color:#3498db;background:#eaf6ff}.sitem input{cursor:pointer;width:18px;height:18px}.ctbl{width:100%;border-collapse:collapse;margin:20px 0}.ctbl td{padding:10px 12px;border-bottom:1px solid #f0f0f0;vertical-align:top}.ctbl td:first-child{font-weight:600;color:#555;width:38%;white-space:nowrap}.ctbl td:last-child{color:#2c3e50}.save-btn{background:#2ecc71;color:#fff;padding:14px 32px;border:none;border-radius:8px;font-size:1.05em;font-weight:600;cursor:pointer;width:100%;margin-top:8px}.or-div{text-align:center;color:#aaa;margin:8px 0 16px;font-size:.9em}</style>'


@app.route('/schedule/add-wizard', methods=['GET'])
def schedule_wizard_start():
    html = STYLE + admin_nav()
    html += WIZ_CSS
    html += (
        '<div class="wiz">'
        '<div class="step-ind">Step 1 of 7</div>'
        '<h2>&#128197; Add an Appointment</h2>'
        '<p>Do you have a client to add to the schedule?</p>'
        '<a href="/schedule/add-wizard/step2" class="wyes">&#10003; Yes, add a client</a>'
        '<a href="/schedule" class="wno">&#10005; No, go back</a>'
        '</div>'
    )
    return html


@app.route('/schedule/add-wizard/step2', methods=['GET'])
def schedule_wizard_step2():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT id, name FROM customers ORDER BY name')
    customers = cursor.fetchall()
    conn.close()
    options = ''.join(
        '<option value="{}">{}</option>'.format(c['id'], c['name'])
        for c in customers
    )
    html = STYLE + admin_nav()
    html += WIZ_CSS
    html += (
        '<div class="wiz">'
        '<div class="step-ind">Step 2 of 7</div>'
        '<h2>&#128100; Who is the client?</h2>'
        '<form method="POST" action="/schedule/add-wizard/step3">'
        '<label class="wlabel">Pick an existing client:</label>'
        '<select name="customer_id" class="wselect" id="esel" '
        'onchange="document.getElementById(\'nname\').value=\'\'">'
        '<option value="">-- Select a client --</option>'
        + options +
        '</select>'
        '<div class="or-div">&mdash; or type a new client name &mdash;</div>'
        '<label class="wlabel">New client name:</label>'
        '<input type="text" name="new_client_name" id="nname" class="winput" '
        'placeholder="e.g. Maria Garcia" '
        'oninput="document.getElementById(\'esel\').value=\'\'">'
        '<button type="submit" class="wnext">Next &rarr;</button>'
        '</form>'
        '<a href="/schedule/add-wizard" class="wback">&#8592; Back</a>'
        '</div>'
    )
    return html


@app.route('/schedule/add-wizard/step3', methods=['POST'])
def schedule_wizard_step3():
    customer_id = request.form.get('customer_id', '').strip()
    new_client_name = request.form.get('new_client_name', '').strip()
    if not customer_id and not new_client_name:
        return '<p style="color:red;padding:20px;">Please select or enter a client name. <a href="/schedule/add-wizard/step2">Back</a></p>'
    prefill_address = ''
    client_display = new_client_name
    if customer_id:
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute('SELECT name, address FROM customers WHERE id=%s', (customer_id,))
        row = cursor.fetchone()
        conn.close()
        if row:
            client_display = row['name']
            prefill_address = row.get('address') or ''
    html = STYLE + admin_nav()
    html += WIZ_CSS
    html += (
        '<div class="wiz">'
        '<div class="step-ind">Step 3 of 7</div>'
        '<div class="banner">&#128100; ' + client_display + '</div>'
        '<h2>&#127968; What is the address?</h2>'
        '<form method="POST" action="/schedule/add-wizard/step4">'
        '<input type="hidden" name="customer_id" value="' + customer_id + '">'
        '<input type="hidden" name="new_client_name" value="' + new_client_name + '">'
        '<label class="wlabel">Service address:</label>'
        '<input type="text" name="address" class="winput" value="' + prefill_address + '" '
        'placeholder="e.g. 123 Main St, Las Vegas, NV 89101" required>'
        '<button type="submit" class="wnext">Next &rarr;</button>'
        '</form>'
        '<a href="/schedule/add-wizard/step2" class="wback">&#8592; Back</a>'
        '</div>'
    )
    return html


@app.route('/schedule/add-wizard/step4', methods=['POST'])
def schedule_wizard_step4():
    customer_id = request.form.get('customer_id', '').strip()
    new_client_name = request.form.get('new_client_name', '').strip()
    address = request.form.get('address', '').strip()
    client_display = new_client_name
    if customer_id:
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute('SELECT name FROM customers WHERE id=%s', (customer_id,))
        row = cursor.fetchone()
        conn.close()
        if row:
            client_display = row['name']
    service_types = [
        ('Standard Clean', '&#127968;'),
        ('Deep Clean', '&#10024;'),
        ('Move-Out Clean', '&#128666;'),
        ('Airbnb/Short-Term Rental', '&#127963;'),
        ('Post-Construction', '&#127959;'),
        ('Office/Commercial', '&#127970;'),
    ]
    tiles = ''
    for stype, icon in service_types:
        tiles += ('<label class="tile" onclick="selTile(this)"><input type="radio" name="service_type" value="' + stype + '" required>' + icon + '<br>' + stype + '</label>')
    html = STYLE + admin_nav()
    html += WIZ_CSS
    html += (
        '<div class="wiz">'
        '<div class="step-ind">Step 4 of 7</div>'
        '<div class="banner">&#128100; ' + client_display + ' &nbsp;&#183;&nbsp; ' + address + '</div>'
        '<h2>&#129529; Type of clean?</h2>'
        '<form method="POST" action="/schedule/add-wizard/step5">'
        '<input type="hidden" name="customer_id" value="' + customer_id + '">'
        '<input type="hidden" name="new_client_name" value="' + new_client_name + '">'
        '<input type="hidden" name="address" value="' + address + '">'
        '<div class="tile-grid">' + tiles + '</div>'
        '<button type="submit" class="wnext">Next &rarr;</button>'
        '</form>'
        '<a href="/schedule/add-wizard/step3" class="wback">&#8592; Back</a>'
        '</div>'
        '<script>function selTile(el){document.querySelectorAll(".tile").forEach(b=>b.classList.remove("sel"));el.classList.add("sel");el.querySelector("input").checked=true;}</script>'
    )
    return html


@app.route('/schedule/add-wizard/step5', methods=['POST'])
def schedule_wizard_step5():
    import datetime
    customer_id = request.form.get('customer_id', '').strip()
    new_client_name = request.form.get('new_client_name', '').strip()
    address = request.form.get('address', '').strip()
    service_type = request.form.get('service_type', '').strip()
    client_display = new_client_name
    if customer_id:
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute('SELECT name FROM customers WHERE id=%s', (customer_id,))
        row = cursor.fetchone()
        conn.close()
        if row:
            client_display = row['name']
    today = datetime.date.today().isoformat()
    recur_tiles = (
        '<label class="tile" onclick="selTile(this)"><input type="radio" name="recurrence" value="once" required>&#128197;<br>One-Time</label>'
        '<label class="tile" onclick="selTile(this)"><input type="radio" name="recurrence" value="biweekly">&#128260;<br>Bi-Weekly</label>'
        '<label class="tile" onclick="selTile(this)"><input type="radio" name="recurrence" value="monthly">&#128197;<br>Monthly</label>'
    )
    html = STYLE + admin_nav()
    html += WIZ_CSS
    html += (
        '<div class="wiz">'
        '<div class="step-ind">Step 5 of 7</div>'
        '<div class="banner">&#128100; ' + client_display + ' &nbsp;&#183;&nbsp; ' + service_type + '</div>'
        '<h2>&#128197; When is the appointment?</h2>'
        '<form method="POST" action="/schedule/add-wizard/step6">'
        '<input type="hidden" name="customer_id" value="' + customer_id + '">'
        '<input type="hidden" name="new_client_name" value="' + new_client_name + '">'
        '<input type="hidden" name="address" value="' + address + '">'
        '<input type="hidden" name="service_type" value="' + service_type + '">'
        '<label class="wlabel">Date:</label>'
        '<input type="date" name="scheduled_date" class="winput" value="' + today + '" required>'
        '<label class="wlabel">Time (optional):</label>'
        '<input type="time" name="scheduled_time" class="winput" value="09:00">'
        '<label class="wlabel">How often?</label>'
        '<div class="recur-grid">' + recur_tiles + '</div>'
        '<button type="submit" class="wnext">Next &rarr;</button>'
        '</form>'
        '<a href="/schedule/add-wizard/step4" class="wback">&#8592; Back</a>'
        '</div>'
        '<script>function selTile(el){document.querySelectorAll(".tile").forEach(b=>b.classList.remove("sel"));el.classList.add("sel");el.querySelector("input").checked=true;}</script>'
    )
    return html


@app.route('/schedule/add-wizard/step6', methods=['POST'])
def schedule_wizard_step6():
    customer_id = request.form.get('customer_id', '').strip()
    new_client_name = request.form.get('new_client_name', '').strip()
    address = request.form.get('address', '').strip()
    service_type = request.form.get('service_type', '').strip()
    scheduled_date = request.form.get('scheduled_date', '').strip()
    scheduled_time = request.form.get('scheduled_time', '').strip()
    recurrence = request.form.get('recurrence', 'once').strip()
    client_display = new_client_name
    if customer_id:
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute('SELECT name FROM customers WHERE id=%s', (customer_id,))
        row = cursor.fetchone()
        conn.close()
        if row:
            client_display = row['name']
    conn = get_db()
    cursor = conn.cursor()
    try:
        cursor.execute('SELECT id, first_name, last_name FROM staff WHERE active=1 ORDER BY first_name')
        staff_rows = cursor.fetchall()
    except Exception:
        try:
            cursor.execute('SELECT id, first_name, last_name FROM staff ORDER BY first_name')
            staff_rows = cursor.fetchall()
        except Exception:
            staff_rows = []
    conn.close()
    recur_label = {'once': 'One-Time', 'biweekly': 'Bi-Weekly', 'monthly': 'Monthly'}.get(recurrence, recurrence)
    hidden = (
        '<input type="hidden" name="customer_id" value="' + customer_id + '">'
        '<input type="hidden" name="new_client_name" value="' + new_client_name + '">'
        '<input type="hidden" name="address" value="' + address + '">'
        '<input type="hidden" name="service_type" value="' + service_type + '">'
        '<input type="hidden" name="scheduled_date" value="' + scheduled_date + '">'
        '<input type="hidden" name="scheduled_time" value="' + scheduled_time + '">'
        '<input type="hidden" name="recurrence" value="' + recurrence + '">'
    )
    if staff_rows:
        staff_html = '<p style="color:#666;margin-bottom:16px;">Select all staff going to this job:</p><div class="staff-list">'
        for s in staff_rows:
            full = s['first_name'] + ' ' + s['last_name']
            staff_html += '<label class="sitem"><input type="checkbox" name="staff_ids" value="' + str(s['id']) + '"> ' + full + '</label>'
        staff_html += '</div>'
    else:
        staff_html = '<p style="color:#999;font-size:.9em;">No staff found — you can assign staff later.</p>'
    html = STYLE + admin_nav()
    html += WIZ_CSS
    html += (
        '<div class="wiz">'
        '<div class="step-ind">Step 6 of 7</div>'
        '<div class="banner">&#128100; ' + client_display + ' &nbsp;&#183;&nbsp; ' + scheduled_date + ' &nbsp;&#183;&nbsp; ' + recur_label + '</div>'
        '<h2>&#128119; Staff assignment</h2>'
        '<form method="POST" action="/schedule/add-wizard/confirm">'
        + hidden + staff_html +
        '<label class="wlabel">Notes (optional):</label>'
        '<input type="text" name="notes" class="winput" placeholder="e.g. Gate code 1234">'
        '<button type="submit" class="wnext">Review &rarr;</button>'
        '</form>'
        '<a href="/schedule/add-wizard/step5" class="wback">&#8592; Back</a>'
        '</div>'
    )
    return html


@app.route('/schedule/add-wizard/confirm', methods=['POST'])
def schedule_wizard_confirm():
    customer_id = request.form.get('customer_id', '').strip()
    new_client_name = request.form.get('new_client_name', '').strip()
    address = request.form.get('address', '').strip()
    service_type = request.form.get('service_type', '').strip()
    scheduled_date = request.form.get('scheduled_date', '').strip()
    scheduled_time = request.form.get('scheduled_time', '').strip()
    recurrence = request.form.get('recurrence', 'once').strip()
    staff_ids = request.form.getlist('staff_ids')
    notes = request.form.get('notes', '').strip()
    client_display = new_client_name
    if customer_id:
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute('SELECT name FROM customers WHERE id=%s', (customer_id,))
        row = cursor.fetchone()
        conn.close()
        if row:
            client_display = row['name']
    staff_names = []
    if staff_ids and staff_ids != ['']:
        conn = get_db()
        cursor = conn.cursor()
        ph = ','.join(['%s'] * len(staff_ids))
        cursor.execute('SELECT first_name, last_name FROM staff WHERE id IN (' + ph + ')', staff_ids)
        staff_names = [r['first_name'] + ' ' + r['last_name'] for r in cursor.fetchall()]
        conn.close()
    recur_label = {'once': 'One-Time', 'biweekly': 'Bi-Weekly', 'monthly': 'Monthly'}.get(recurrence, recurrence)
    hidden = (
        '<input type="hidden" name="customer_id" value="' + customer_id + '">'
        '<input type="hidden" name="new_client_name" value="' + new_client_name + '">'
        '<input type="hidden" name="address" value="' + address + '">'
        '<input type="hidden" name="service_type" value="' + service_type + '">'
        '<input type="hidden" name="scheduled_date" value="' + scheduled_date + '">'
        '<input type="hidden" name="scheduled_time" value="' + scheduled_time + '">'
        '<input type="hidden" name="recurrence" value="' + recurrence + '">'
        '<input type="hidden" name="notes" value="' + notes + '">'
        + ''.join('<input type="hidden" name="staff_ids" value="' + sid + '">' for sid in staff_ids)
    )
    staff_cell = '<br>'.join(staff_names) if staff_names else '(none assigned)'
    html = STYLE + admin_nav()
    html += WIZ_CSS
    html += (
        '<div class="wiz">'
        '<div class="step-ind">Step 7 of 7</div>'
        '<h2>&#9989; Confirm Appointment</h2>'
        '<p>Does everything look right?</p>'
        '<table class="ctbl">'
        '<tr><td>&#128100; Client</td><td>' + client_display + '</td></tr>'
        '<tr><td>&#127968; Address</td><td>' + address + '</td></tr>'
        '<tr><td>&#129529; Clean Type</td><td>' + service_type + '</td></tr>'
        '<tr><td>&#128197; Date</td><td>' + scheduled_date + ' at ' + (scheduled_time or 'TBD') + '</td></tr>'
        '<tr><td>&#128260; Recurrence</td><td>' + recur_label + '</td></tr>'
        '<tr><td>&#128119; Staff</td><td>' + staff_cell + '</td></tr>'
        '<tr><td>&#128221; Notes</td><td>' + (notes or '&mdash;') + '</td></tr>'
        '</table>'
        '<form method="POST" action="/schedule/add-wizard/save">'
        + hidden +
        '<button type="submit" class="save-btn">&#127881; Save to Schedule</button>'
        '</form>'
        '<a href="/schedule/add-wizard/step6" class="wback">&#8592; Edit</a>'
        '</div>'
    )
    return html


@app.route('/schedule/add-wizard/save', methods=['POST'])
def schedule_wizard_save():
    import datetime
    customer_id = request.form.get('customer_id', '').strip()
    new_client_name = request.form.get('new_client_name', '').strip()
    address = request.form.get('address', '').strip()
    service_type = request.form.get('service_type', '').strip()
    scheduled_date = request.form.get('scheduled_date', '').strip()
    scheduled_time = request.form.get('scheduled_time', '').strip() or None
    recurrence = request.form.get('recurrence', 'once').strip()
    staff_ids = request.form.getlist('staff_ids')
    notes = request.form.get('notes', '').strip()
    conn = get_db()
    cursor = conn.cursor()
    if not customer_id and new_client_name:
        cursor.execute('INSERT INTO customers (name, address) VALUES (%s, %s)', (new_client_name, address))
        conn.commit()
        customer_id = cursor.lastrowid
    if not customer_id:
        conn.close()
        return '<p style="color:red;padding:20px;">Error: no client identified. <a href="/schedule/add-wizard">Start over</a></p>'
    recurrence_rule = None
    if recurrence == 'biweekly':
        recurrence_rule = 'FREQ=WEEKLY;INTERVAL=2'
    elif recurrence == 'monthly':
        recurrence_rule = 'FREQ=MONTHLY'
    cursor.execute(
        "INSERT INTO cleaning_jobs (customer_id, scheduled_date, scheduled_time, service_type, status, recurrence_rule, notes) VALUES (%s, %s, %s, %s, 'Scheduled', %s, %s)",
        (customer_id, scheduled_date, scheduled_time, service_type, recurrence_rule, notes)
    )
    conn.commit()
    job_id = cursor.lastrowid
    if staff_ids and staff_ids != ['']:
        for sid in staff_ids:
            if sid:
                try:
                    cursor.execute('INSERT INTO job_assignments (job_id, staff_id) VALUES (%s, %s)', (job_id, sid))
                except Exception:
                    pass
        conn.commit()
    conn.close()
    recur_label = {'once': 'One-Time', 'biweekly': 'Bi-Weekly', 'monthly': 'Monthly'}.get(recurrence, recurrence)
    html = STYLE + admin_nav()
    html += WIZ_CSS
    html += (
        '<div class="wiz" style="text-align:center;margin-top:80px;">'
        '<div style="font-size:3em;margin-bottom:16px;">&#127881;</div>'
        '<h2 style="color:#27ae60;">Appointment Saved!</h2>'
        '<p>&#128100; ' + (new_client_name or 'Client') + '<br>'
        '&#128197; ' + scheduled_date + ' &nbsp;&#183;&nbsp; ' + recur_label + '<br>'
        '&#129529; ' + service_type + '</p>'
        '<a href="/schedule" style="display:inline-block;padding:12px 28px;border-radius:8px;background:#27ae60;color:#fff;font-weight:600;text-decoration:none;margin:6px;">&#128197; View Calendar</a>'
        '<a href="/schedule/add-wizard" style="display:inline-block;padding:12px 28px;border-radius:8px;background:#3498db;color:#fff;font-weight:600;text-decoration:none;margin:6px;">&#43; Add Another</a>'
        '</div>'
    )
    return html


@app.route('/schedule')
@login_required
def schedule_list():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
        SELECT cleaning_jobs.*, customers.first_name as cust_first, customers.last_name as cust_last
        FROM cleaning_jobs
        JOIN customers ON cleaning_jobs.customer_id = customers.id
        WHERE cleaning_jobs.status != 'pending_confirmation'
        ORDER BY cleaning_jobs.scheduled_date ASC, cleaning_jobs.scheduled_time ASC
    ''')
    jobs = cursor.fetchall()
    cursor.execute('''
        SELECT cleaning_job_crew.*, candidates.first_name, candidates.last_name
        FROM cleaning_job_crew
        JOIN candidates ON cleaning_job_crew.candidate_id = candidates.id
    ''')
    crew_rows = cursor.fetchall()
    conn.close()

    crew_by_job = {}
    for row in crew_rows:
        crew_by_job.setdefault(row['cleaning_job_id'], []).append(row)

    html = STYLE + admin_nav() + '<h1>Scheduling</h1>'
    html += '<p><a class="btn btn-success" href="/schedule/new">+ Schedule a Job</a> <a class="btn" href="/schedule/calendar" style="background:#8e44ad;">&#128197; Calendar</a> <a class="btn" href="/schedule/availability" style="background:#16a085;">&#128337; Availability</a> <a class="btn" href="/schedule/timesheets" style="background:#5C3D2E;">Timesheets</a> <a class="btn" href="/payroll" style="background:#c0392b;">&#128176; Payroll</a></p>'

    if not jobs:
        html += '<div class="info"><p>No jobs scheduled yet. You\'ll need at least one customer first -- see <a href="/customers">Customers</a>.</p></div>'
    else:
        for job in jobs:
            crew = crew_by_job.get(job['id'], [])
            if crew:
                parts = []
                for c in crew:
                    role_label = c['role'].title() if c['role'] else 'Crew'
                    lead_tag = ' (Lead)' if c['is_lead'] else ''
                    parts.append(f"{c['first_name']} {c['last_name']} - {role_label}{lead_tag}")
                crew_html = '<p><strong>Crew:</strong> ' + ', '.join(parts) + '</p>'
            else:
                crew_html = '<p><strong>Crew:</strong> Not assigned yet</p>'

            time_str = format_job_time(job['scheduled_time'])
            html += f'''
            <div class="application">
                <h2>{job["cust_first"]} {job["cust_last"]} {job_status_badge(job["status"])}</h2>
                <p><strong>Date:</strong> {job["scheduled_date"]} {time_str} &nbsp;|&nbsp;
                   <strong>Service:</strong> {job["service_type"] or "Not specified"}</p>
                {crew_html}
                {f"<p><strong>Notes:</strong> {job['notes']}</p>" if job["notes"] else ""}
                <a class="btn" href="/schedule/{job["id"]}/edit">Edit</a>
                <a class="btn" href="/schedule/{job["id"]}/photos" style="background:#8e44ad;">Photos</a>
                <form method="POST" action="/schedule/{job["id"]}/delete" onsubmit="return confirm('Delete this job?');"
                      style="display:inline-block;margin-top:10px;box-shadow:none;padding:0;background:none;">
                    <button class="btn btn-danger" type="submit">Delete</button>
                </form>
            </div>
            '''
    return html


@app.route('/schedule/new', methods=['GET', 'POST'])
@login_required
def schedule_new():
    conn = get_db()
    cursor = conn.cursor()

    if request.method == 'POST':
        new_status = request.form.get('status', 'scheduled')
        recurrence_rule = request.form.get('recurrence_rule', 'one_time')
        cursor.execute('''INSERT INTO cleaning_jobs
            (customer_id, scheduled_date, scheduled_time, service_type, status, recurrence_rule, price, notes)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)''',
            (request.form['customer_id'], request.form['scheduled_date'],
             request.form.get('scheduled_time') or None, request.form.get('service_type', ''),
             new_status, recurrence_rule,
             request.form.get('price') or None, request.form.get('notes', '')))
        job_id = cursor.lastrowid
        save_job_crew(cursor, job_id, request.form)
        if new_status == 'completed' and recurrence_rule != 'one_time':
            create_next_occurrence(cursor, request.form['customer_id'], request.form['scheduled_date'],
                                    request.form.get('scheduled_time') or None, request.form.get('service_type', ''),
                                    recurrence_rule, request.form.get('price') or None, request.form)
        conn.commit()
        conn.close()
        return redirect('/schedule')

    cursor.execute('SELECT * FROM customers WHERE active=1 ORDER BY first_name')
    customers = cursor.fetchall()
    conn.close()
    roster = get_crew_roster()

    return job_form_html(None, {}, '', customers, roster, '/schedule/new', 'Schedule a Job', 'Save Job')


@app.route('/schedule/<int:job_id>/edit', methods=['GET', 'POST'])
@login_required
def schedule_edit(job_id):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM cleaning_jobs WHERE id = %s', (job_id,))
    job = cursor.fetchone()
    if not job:
        conn.close()
        return redirect('/schedule')

    if request.method == 'POST':
        old_status = job['status']
        new_status = request.form.get('status', 'scheduled')
        recurrence_rule = request.form.get('recurrence_rule', 'one_time')
        cursor.execute('''UPDATE cleaning_jobs SET customer_id=%s, scheduled_date=%s, scheduled_time=%s,
            service_type=%s, status=%s, recurrence_rule=%s, price=%s, notes=%s WHERE id=%s''',
            (request.form['customer_id'], request.form['scheduled_date'],
             request.form.get('scheduled_time') or None, request.form.get('service_type', ''),
             new_status, recurrence_rule,
             request.form.get('price') or None, request.form.get('notes', ''), job_id))
        save_job_crew(cursor, job_id, request.form)
        if old_status != 'completed' and new_status == 'completed' and recurrence_rule != 'one_time':
            create_next_occurrence(cursor, request.form['customer_id'], request.form['scheduled_date'],
                                    request.form.get('scheduled_time') or None, request.form.get('service_type', ''),
                                    recurrence_rule, request.form.get('price') or None, request.form)
        conn.commit()
        conn.close()
        return redirect('/schedule')

    cursor.execute('SELECT * FROM customers ORDER BY first_name')
    customers = cursor.fetchall()
    cursor.execute('SELECT * FROM cleaning_job_crew WHERE cleaning_job_id=%s', (job_id,))
    crew_rows = cursor.fetchall()
    conn.close()
    roster = get_crew_roster()

    crew_by_role = {row['role']: row['candidate_id'] for row in crew_rows}
    lead_role = next((row['role'] for row in crew_rows if row['is_lead']), '')

    return job_form_html(job, crew_by_role, lead_role, customers, roster,
                          f'/schedule/{job_id}/edit', f'Edit Job: {job["scheduled_date"]}', 'Save Changes')


@app.route('/schedule/<int:job_id>/photos', methods=['GET'])
@login_required
def job_photos_view(job_id):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM cleaning_jobs WHERE id=%s', (job_id,))
    job = cursor.fetchone()
    if not job:
        conn.close()
        return redirect('/schedule')
    cursor.execute('''SELECT * FROM job_photos WHERE cleaning_job_id=%s ORDER BY uploaded_date DESC''', (job_id,))
    photos = cursor.fetchall()
    conn.close()

    photo_html = ''
    for p in photos:
        label_color = '#3498db' if p['photo_type'] == 'before' else '#27ae60'
        label = 'Before' if p['photo_type'] == 'before' else 'After'
        photo_html += f'''
        <div style="display:inline-block;margin:8px;text-align:center;vertical-align:top;">
            <a href="{p["cloudinary_url"]}" target="_blank">
                <img src="{p["cloudinary_url"]}" style="width:180px;height:140px;object-fit:cover;border-radius:8px;border:2px solid {label_color};">
            </a>
            <div style="margin-top:4px;">
                <span style="background:{label_color};color:white;padding:2px 8px;border-radius:4px;font-size:12px;font-weight:bold;">{label}</span>
                <form method="POST" action="/schedule/{job_id}/photos/{p["id"]}/delete"
                      style="display:inline;background:none;box-shadow:none;padding:0;"
                      onsubmit="return confirm('Delete this photo?');">
                    <button type="submit" style="background:none;border:none;color:#c0392b;cursor:pointer;font-size:12px;margin-left:4px;">✕</button>
                </form>
            </div>
        </div>'''

    return STYLE + admin_nav() + f'''
    <h1>Job Photos: {job["scheduled_date"]}</h1>
    <p><a class="btn" href="/schedule/{job_id}/edit">← Back to Job</a></p>
    <h2 style="font-size:1.1rem;margin-top:1.5rem;">Upload New Photo</h2>
    <form method="POST" action="/schedule/{job_id}/photos" enctype="multipart/form-data">
        <label>Photo Type:</label>
        <select name="photo_type">
            <option value="before">Before</option>
            <option value="after">After</option>
        </select>
        <label>Photo:</label>
        <input type="file" name="photo" accept="image/*" required>
        <button class="btn btn-success" type="submit">Upload Photo</button>
    </form>
    <h2 style="font-size:1.1rem;margin-top:2rem;">Photos ({len(photos)})</h2>
    {photo_html if photos else "<p style='color:#888;'>No photos yet for this job.</p>"}
    '''


@app.route('/schedule/<int:job_id>/photos', methods=['POST'])
@login_required
def job_photos_upload(job_id):
    photo_file = request.files.get('photo')
    photo_type = request.form.get('photo_type', 'before')
    if photo_file and photo_file.filename:
        upload_result = cloudinary.uploader.upload(
            photo_file,
            resource_type='image',
            folder='imhotep_job_photos',
            use_filename=True,
            unique_filename=True,
            access_mode='public',
            type='upload'
        )
        photo_url = upload_result.get('secure_url', '')
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute(
            'INSERT INTO job_photos (cleaning_job_id, cloudinary_url, photo_type) VALUES (%s, %s, %s)',
            (job_id, photo_url, photo_type)
        )
        conn.commit()
        conn.close()
    return redirect(f'/schedule/{job_id}/photos')


@app.route('/schedule/<int:job_id>/photos/<int:photo_id>/delete', methods=['POST'])
@login_required
def job_photos_delete(job_id, photo_id):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('DELETE FROM job_photos WHERE id=%s AND cleaning_job_id=%s', (photo_id, job_id))
    conn.commit()
    conn.close()
    return redirect(f'/schedule/{job_id}/photos')


@app.route('/schedule/<int:job_id>/delete', methods=['POST'])
@login_required
def schedule_delete(job_id):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('DELETE FROM cleaning_job_crew WHERE cleaning_job_id=%s', (job_id,))
    cursor.execute('DELETE FROM cleaning_jobs WHERE id=%s', (job_id,))
    conn.commit()
    conn.close()
    return redirect('/schedule')


JOB_STATUS_COLORS = {
    'scheduled':            '#3498db',
    'in_progress':          '#f39c12',
    'completed':            '#27ae60',
    'rescheduled':          '#95a5a6',
    'cancelled':            '#c0392b',
    'pending_confirmation': '#9b59b6',
    'interview':            '#2d6cdf',
}



@app.route('/schedule/calendar')
@login_required
def schedule_calendar():
    import datetime as _dt
    import calendar as _cal
    view = request.args.get('view', 'month')
    today = _dt.date.today()
    year  = int(request.args.get('year',  today.year))
    month = int(request.args.get('month', today.month))
    week_start_str = request.args.get('week_start', '')
    if week_start_str:
        week_start = _dt.date.fromisoformat(week_start_str)
    else:
        week_start = today - _dt.timedelta(days=today.weekday())
    conn = get_db()
    cursor = conn.cursor()
    if view == 'month':
        first_day = _dt.date(year, month, 1)
        last_day  = _dt.date(year, month, _cal.monthrange(year, month)[1])
        cursor.execute(
            "SELECT cleaning_jobs.*, customers.first_name as cust_first, customers.last_name as cust_last"
            " FROM cleaning_jobs JOIN customers ON cleaning_jobs.customer_id = customers.id"
            " WHERE cleaning_jobs.scheduled_date BETWEEN %s AND %s"
            " AND cleaning_jobs.status != 'pending_confirmation'"
            " ORDER BY cleaning_jobs.scheduled_date, cleaning_jobs.scheduled_time",
            (first_day, last_day))
    else:
        week_end = week_start + _dt.timedelta(days=6)
        cursor.execute(
            "SELECT cleaning_jobs.*, customers.first_name as cust_first, customers.last_name as cust_last"
            " FROM cleaning_jobs JOIN customers ON cleaning_jobs.customer_id = customers.id"
            " WHERE cleaning_jobs.scheduled_date BETWEEN %s AND %s"
            " AND cleaning_jobs.status != 'pending_confirmation'"
            " ORDER BY cleaning_jobs.scheduled_date, cleaning_jobs.scheduled_time",
            (week_start, week_end))
    jobs = cursor.fetchall()
    conn.close()
    jobs_by_date = {}
    for j in jobs:
        d = str(j['scheduled_date'])
        jobs_by_date.setdefault(d, []).append(j)
    # --- interviews from calendar_events, painted onto this same grid ---
    _iconn = get_db()
    _icur = _iconn.cursor()
    try:
        _icur.execute("SELECT * FROM calendar_events WHERE kind='interview'")
        _ivs = _icur.fetchall()
    except Exception:
        _ivs = []
    _iconn.close()
    for _iv in _ivs:
        _d = str(_iv['event_date'])
        jobs_by_date.setdefault(_d, []).append({
            'id': 900000 + int(_iv['id']),      # offset so it never collides with a real job id
            'customer_id': None,
            'scheduled_date': _iv['event_date'],
            'scheduled_time': _iv.get('event_time'),
            'service_type': 'Interview',
            'status': 'interview',              # -> blue via JOB_STATUS_COLORS
            'recurrence_rule': 'one_time',
            'price': None,
            'notes': _iv.get('notes'),
            'cust_first': 'Interview:',
            'cust_last': (_iv['title'] or 'Candidate'),
        })
    if view == 'month':
        prev_m = month - 1 if month > 1 else 12
        prev_y = year if month > 1 else year - 1
        next_m = month + 1 if month < 12 else 1
        next_y = year if month < 12 else year + 1
        prev_url = "/schedule/calendar?view=month&year=" + str(prev_y) + "&month=" + str(prev_m)
        next_url = "/schedule/calendar?view=month&year=" + str(next_y) + "&month=" + str(next_m)
        title = _cal.month_name[month] + " " + str(year)
    else:
        prev_ws = (week_start - _dt.timedelta(days=7)).isoformat()
        next_ws = (week_start + _dt.timedelta(days=7)).isoformat()
        prev_url = "/schedule/calendar?view=week&week_start=" + prev_ws
        next_url = "/schedule/calendar?view=week&week_start=" + next_ws
        title = "Week of " + week_start.strftime("%b %d, %Y")
    month_url = "/schedule/calendar?view=month&year=" + str(year) + "&month=" + str(month)
    week_url  = "/schedule/calendar?view=week&week_start=" + week_start.isoformat()
    month_active = "active" if view == "month" else ""
    week_active  = "active" if view == "week"  else ""
    html = STYLE + admin_nav()
    html += "<style>.cal-nav{display:flex;gap:8px;align-items:center;margin-bottom:1rem;}"
    html += ".cal-nav a{padding:6px 14px;background:#5C3D2E;color:#FFF9F0;border-radius:6px;text-decoration:none;font-size:13px;font-weight:700;}"
    html += ".view-toggle{display:flex;gap:6px;}"
    html += ".view-toggle a{padding:6px 14px;border-radius:6px;text-decoration:none;font-size:13px;font-weight:700;border:2px solid #5C3D2E;color:#5C3D2E;}"
    html += ".view-toggle a.active{background:#5C3D2E;color:#FFF9F0;}"
    html += ".month-grid{display:grid;grid-template-columns:repeat(7,1fr);gap:1px;background:#ddd;border-radius:8px;overflow:hidden;}"
    html += ".month-day-header{background:#5C3D2E;color:#FFF9F0;text-align:center;padding:8px;font-size:12px;font-weight:700;}"
    html += ".month-day{background:#fff;min-height:90px;padding:4px;}"
    html += ".month-day.today-cell{background:#fdf6ec;}"
    html += ".day-num{font-size:12px;font-weight:700;color:#5C3D2E;margin-bottom:4px;}"
    html += ".cal-job{font-size:11px;padding:2px 5px;border-radius:3px;margin-bottom:2px;color:white;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;display:block;text-decoration:none;}"
    html += ".week-grid{display:grid;grid-template-columns:60px repeat(7,1fr);gap:1px;background:#ddd;border-radius:8px;overflow:hidden;}"
    html += ".week-day-header{background:#5C3D2E;color:#FFF9F0;text-align:center;padding:10px 4px;font-size:12px;font-weight:700;}"
    html += ".week-time{background:#f5f5f5;text-align:right;padding:4px 6px;font-size:10px;color:#888;}"
    html += ".week-cell{background:#fff;min-height:50px;padding:2px;}"
    html += ".week-cell.today-cell{background:#fdf6ec;}</style>"
    html += "<div style='display:flex;align-items:center;justify-content:space-between;margin-bottom:1rem;'>"
    html += "<h1 style='margin:0;'>Calendar</h1>"
    html += "<div class='view-toggle'>"
    html += "<a href='" + month_url + "' class='" + month_active + "'>Month</a>"
    html += "<a href='" + week_url  + "' class='" + week_active  + "'>Week</a>"
    html += "</div></div>"
    html += "<div class='cal-nav'>"
    html += "<a href='" + prev_url + "'>&larr; Prev</a>"
    html += "<strong style='font-size:1.1rem;'>" + title + "</strong>"
    html += "<a href='" + next_url + "'>Next &rarr;</a>"
    html += "<a href='/schedule/add-wizard' style='margin-left:12px;background:#27ae60;'>+ New Job</a>"
    html += "</div>"
    if view == 'month':
        html += "<div class='month-grid'>"
        for dn in ['Mon','Tue','Wed','Thu','Fri','Sat','Sun']:
            html += "<div class='month-day-header'>" + dn + "</div>"
        first_weekday = _dt.date(year, month, 1).weekday()
        for _ in range(first_weekday):
            html += "<div class='month-day' style='background:#f9f9f9;'></div>"
        num_days = _cal.monthrange(year, month)[1]
        for day in range(1, num_days + 1):
            d = _dt.date(year, month, day)
            extra = " today-cell" if d == today else ""
            html += "<div class='month-day" + extra + "'><div class='day-num'>" + str(day) + "</div>"
            for j in jobs_by_date.get(str(d), []):
                color = JOB_STATUS_COLORS.get(j["status"], "#95a5a6")
                t = format_job_time(j["scheduled_time"]) if j["scheduled_time"] else ""
                label = (t + " " if t else "") + j["cust_first"] + " " + j["cust_last"]
                html += "<a class='cal-job' href='/schedule/" + str(j["id"]) + "/edit' style='background:" + color + ";' title='" + label + "'>" + label + "</a>"
            html += "</div>"
        remainder = (7 - (first_weekday + num_days) % 7) % 7
        for _ in range(remainder):
            html += "<div class='month-day' style='background:#f9f9f9;'></div>"
        html += "</div>"
    else:
        days = [week_start + _dt.timedelta(days=i) for i in range(7)]
        html += "<div class='week-grid'>"
        html += "<div class='week-day-header'></div>"
        for d in days:
            bg = "background:#D4A843;color:#fff;" if d == today else ""
            html += "<div class='week-day-header' style='" + bg + "'>" + d.strftime("%a") + "<br><span style='font-size:14px;'>" + str(d.day) + "</span></div>"
        for hour in range(7, 21):
            label = ("12" if hour == 12 else str(hour % 12)) + ("am" if hour < 12 else "pm")
            html += "<div class='week-time'>" + label + "</div>"
            for d in days:
                extra = " today-cell" if d == today else ""
                html += "<div class='week-cell" + extra + "'>"
                for j in jobs_by_date.get(str(d), []):
                    jt = j["scheduled_time"]
                    show = False
                    if jt:
                        job_hour = (int(jt.total_seconds()) // 3600) % 24
                        show = (job_hour == hour)
                    elif hour == 8:
                        show = True
                    if show:
                        color = JOB_STATUS_COLORS.get(j["status"], "#95a5a6")
                        lbl = j["cust_first"] + " " + j["cust_last"]
                        html += "<a class='cal-job' href='/schedule/" + str(j["id"]) + "/edit' style='background:" + color + ";'>" + lbl + "</a>"
                html += "</div>"
        html += "</div>"
    html += "<div style='margin-top:1rem;display:flex;flex-wrap:wrap;gap:8px;'>"
    for st, color in JOB_STATUS_COLORS.items():
        if st == "pending_confirmation":
            continue
        lbl = st.replace("_", " ").title()
        html += "<span style='background:" + color + ";color:white;padding:3px 10px;border-radius:4px;font-size:12px;font-weight:bold;'>" + lbl + "</span>"
    html += "</div>"
    return html


AVAIL_COLORS = ['#2980b9', '#c0392b', '#27ae60', '#8e44ad', '#e67e22', '#16a085', '#d35400', '#2c3e50']


def _fmt_time(t):
    try:
        parts = str(t).split(':')
        h = int(parts[0]); m = int(parts[1])
        ap = 'AM' if h < 12 else 'PM'
        h12 = h % 12
        if h12 == 0:
            h12 = 12
        return "%d:%02d %s" % (h12, m, ap)
    except Exception:
        return str(t)


@app.route('/schedule/availability', methods=['GET', 'POST'])
@login_required
def schedule_availability():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS staff_availability (
            id INT AUTO_INCREMENT PRIMARY KEY,
            candidate_id INT NOT NULL,
            day_of_week INT NOT NULL,
            start_time VARCHAR(5) NOT NULL,
            end_time VARCHAR(5) NOT NULL,
            created_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.commit()

    if request.method == 'POST':
        cid = request.form.get('candidate_id', '')
        days = request.form.getlist('day_of_week')
        st = request.form.get('start_time', '')
        et = request.form.get('end_time', '')
        if cid and days and st and et and et > st:
            for d in days:
                try:
                    cursor.execute(
                        "INSERT INTO staff_availability (candidate_id, day_of_week, start_time, end_time) VALUES (%s,%s,%s,%s)",
                        (int(cid), int(d), st, et))
                except Exception:
                    pass
            conn.commit()
        conn.close()
        return redirect('/schedule/availability')

    roster = get_crew_roster()
    color_of = {}
    for i, r in enumerate(roster):
        color_of[r["id"]] = AVAIL_COLORS[i % len(AVAIL_COLORS)]

    cursor.execute("""
        SELECT staff_availability.*, candidates.first_name, candidates.last_name
        FROM staff_availability
        JOIN candidates ON staff_availability.candidate_id = candidates.id
        ORDER BY staff_availability.day_of_week, staff_availability.start_time
    """)
    avail = cursor.fetchall()
    conn.close()

    day_names = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
    by_day = {i: [] for i in range(7)}
    for a in avail:
        by_day[int(a["day_of_week"])].append(a)

    html = STYLE + admin_nav() + '<h1>Staff Availability</h1>'
    html += "<script>function delAvail(){return confirm('Remove this availability?');}</script>"
    html += ('<div style="margin:10px 0 18px;padding:14px;background:#f4f6f8;border-radius:8px;">'
             '<p style="margin:0 0 8px;font-weight:600;">What do you want to do?</p>'
             '<a class="btn" href="#addform" style="background:#16a085;">&#128337; Add Employee Availability</a> '
             '<a class="btn btn-success" href="/schedule/new">+ Schedule a Job</a> '
             '<a class="btn" href="/schedule/calendar" style="background:#8e44ad;">&#128197; Jobs Calendar</a>'
             '</div>')

    if roster:
        html += '<p style="margin:6px 0 12px;">'
        for r in roster:
            html += ('<span style="display:inline-block;margin-right:12px;font-size:13px;">'
                     '<span style="display:inline-block;width:12px;height:12px;border-radius:3px;background:'
                     + color_of[r["id"]] + ';vertical-align:middle;margin-right:5px;"></span>'
                     + r["first_name"] + ' ' + r["last_name"] + '</span>')
        html += '</p>'

    html += '<div style="overflow-x:auto;"><table style="width:100%;border-collapse:collapse;min-width:760px;">'
    html += '<tr>'
    for dn in day_names:
        html += '<th style="border:1px solid #ddd;padding:6px;background:#2c3e50;color:#fff;font-size:13px;width:14.2%;">' + dn + '</th>'
    html += '</tr><tr style="vertical-align:top;">'
    for i in range(7):
        html += '<td style="border:1px solid #ddd;padding:6px;height:130px;">'
        if by_day[i]:
            for a in by_day[i]:
                _c = color_of.get(a["candidate_id"], '#7f8c8d')
                html += (f'<div style="background:{_c};color:#fff;border-radius:5px;padding:4px 6px;margin-bottom:5px;font-size:12px;">'
                         f'<strong>{a["first_name"]}</strong><br>{_fmt_time(a["start_time"])}&ndash;{_fmt_time(a["end_time"])} '
                         f'<form method="POST" action="/schedule/availability/{a["id"]}/delete" style="display:inline;padding:0;background:none;box-shadow:none;" onsubmit="return delAvail();">'
                         f'<button type="submit" style="background:none;border:none;color:#fff;cursor:pointer;font-size:13px;padding:0;margin-left:4px;">&times;</button>'
                         f'</form></div>')
        else:
            html += '<span style="color:#bbb;font-size:12px;">&mdash;</span>'
        html += '</td>'
    html += '</tr></table></div>'

    html += '<div class="application" id="addform" style="margin-top:18px;"><h2>Add Employee Availability</h2>'
    if not roster:
        html += '<p style="color:#999;">No trained crew yet. Hire and train someone first, and they will show up here.</p>'
    else:
        html += '<form method="POST" action="/schedule/availability">'
        html += '<p><strong>Employee:</strong><br><select name="candidate_id" required style="padding:8px;border-radius:5px;border:1px solid #ccc;min-width:220px;">'
        for r in roster:
            html += '<option value="' + str(r["id"]) + '">' + r["first_name"] + ' ' + r["last_name"] + '</option>'
        html += '</select></p>'
        html += '<p><strong>Day(s):</strong><br>'
        for i, dn in enumerate(day_names):
            html += ('<label style="display:inline-block;margin-right:12px;font-weight:normal;">'
                     '<input type="checkbox" name="day_of_week" value="' + str(i) + '"> ' + dn[:3] + '</label>')
        html += '</p>'
        html += ('<p><strong>Time:</strong><br>'
                 '<label>From <input type="time" name="start_time" required></label> &nbsp; '
                 '<label>To <input type="time" name="end_time" required></label></p>')
        html += '<button class="btn btn-success" type="submit">Save Availability</button>'
        html += '</form>'
    html += '</div>'
    return html


@app.route('/schedule/availability/<int:av_id>/delete', methods=['POST'])
@login_required
def schedule_availability_delete(av_id):
    conn = get_db()
    cursor = conn.cursor()
    try:
        cursor.execute("DELETE FROM staff_availability WHERE id = %s", (av_id,))
        conn.commit()
    except Exception:
        pass
    conn.close()
    return redirect('/schedule/availability')


def _payroll_compute(punches, state, rate):
    """punches: list of (clock_in dt, clock_out dt). Returns (reg, ot, dt, gross)."""
    import datetime as _dt
    from collections import defaultdict
    day_hours = defaultdict(float)
    for cin, cout in punches:
        if cin and cout:
            day_hours[cin.date()] += (cout - cin).total_seconds() / 3600.0
    under18 = (rate is None) or (float(rate) < 18.0)
    day_split = {}
    for d, h in day_hours.items():
        if state == 'NV' and under18:
            reg = min(h, 8.0)
            ot = max(0.0, min(h, 12.0) - 8.0)
            dtt = max(0.0, h - 12.0)
        else:
            reg, ot, dtt = h, 0.0, 0.0
        day_split[d] = [reg, ot, dtt]
    total_reg = 0.0
    total_ot = 0.0
    total_dt = 0.0
    for d in day_split:
        total_ot += day_split[d][1]
        total_dt += day_split[d][2]
    week_reg = defaultdict(float)
    for d in day_split:
        wk = d - _dt.timedelta(days=d.weekday())
        week_reg[wk] += day_split[d][0]
    for wk in week_reg:
        wreg = week_reg[wk]
        if wreg > 40.0:
            total_reg += 40.0
            total_ot += (wreg - 40.0)
        else:
            total_reg += wreg
    r = float(rate) if rate is not None else 0.0
    gross = total_reg * r + total_ot * r * 1.5 + total_dt * r * 2.0
    return round(total_reg, 2), round(total_ot, 2), round(total_dt, 2), round(gross, 2)


def _payroll_roster():
    conn = get_db()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT pay_rate FROM candidates LIMIT 1")
    except Exception:
        try:
            cursor.execute("ALTER TABLE candidates ADD COLUMN pay_rate DECIMAL(6,2)")
        except Exception:
            pass
    try:
        cursor.execute("SELECT work_state FROM candidates LIMIT 1")
    except Exception:
        try:
            cursor.execute("ALTER TABLE candidates ADD COLUMN work_state VARCHAR(2)")
        except Exception:
            pass
    conn.commit()
    cursor.execute("""
        SELECT candidates.id, candidates.first_name, candidates.last_name,
               candidates.pay_rate, candidates.work_state
        FROM trainees JOIN candidates ON trainees.candidate_id = candidates.id
        ORDER BY candidates.first_name
    """)
    roster = cursor.fetchall()
    conn.close()
    return roster


def _payroll_period(args):
    import datetime as _dt
    today = _dt.date.today()
    try:
        end = _dt.date.fromisoformat(args.get("end", ""))
    except Exception:
        end = today
    try:
        start = _dt.date.fromisoformat(args.get("start", ""))
    except Exception:
        start = end - _dt.timedelta(days=13)
    return start, end


@app.route('/payroll', methods=['GET', 'POST'])
@login_required
def payroll():
    import datetime as _dt
    if request.method == 'POST' and request.form.get('action') == 'save_rates':
        conn = get_db(); cursor = conn.cursor()
        for r in _payroll_roster():
            rid = r["id"]
            rate = (request.form.get("rate_%d" % rid, "") or "").strip()
            st = ((request.form.get("state_%d" % rid, "NV") or "NV").strip().upper()[:2]) or "NV"
            try:
                cursor.execute("UPDATE candidates SET pay_rate=%s, work_state=%s WHERE id=%s",
                               (float(rate) if rate else None, st, rid))
            except Exception:
                pass
        conn.commit(); conn.close()
        qs = ""
        if request.form.get("start") and request.form.get("end"):
            qs = "?start=" + request.form.get("start") + "&end=" + request.form.get("end")
        return redirect("/payroll" + qs)

    start, end = _payroll_period(request.args)
    roster = _payroll_roster()
    conn = get_db(); cursor = conn.cursor()
    rows = []
    tot_reg = tot_ot = tot_dt = tot_gross = 0.0
    open_flags = []
    for r in roster:
        cursor.execute(
            "SELECT clock_in, clock_out FROM time_punches WHERE candidate_id=%s AND clock_out IS NOT NULL AND DATE(clock_in) BETWEEN %s AND %s",
            (r["id"], start, end))
        punches = [(p["clock_in"], p["clock_out"]) for p in cursor.fetchall()]
        st = (r["work_state"] or "NV")
        reg, ot, dtt, gross = _payroll_compute(punches, st, r["pay_rate"])
        rows.append((r, st, reg, ot, dtt, gross))
        tot_reg += reg; tot_ot += ot; tot_dt += dtt; tot_gross += gross
        cursor.execute(
            "SELECT COUNT(*) AS c FROM time_punches WHERE candidate_id=%s AND clock_out IS NULL AND DATE(clock_in) BETWEEN %s AND %s",
            (r["id"], start, end))
        oc = cursor.fetchone()
        if oc and oc["c"]:
            open_flags.append(r["first_name"] + " " + r["last_name"])
    conn.close()

    today = _dt.date.today()
    this_mon = today - _dt.timedelta(days=today.weekday())
    last_mon = this_mon - _dt.timedelta(days=7)
    def _preset(label, s, e):
        return ('<a class="btn" href="/payroll?start=' + s.isoformat() + '&end=' + e.isoformat()
                + '" style="font-size:12px;padding:4px 10px;background:#7f8c8d;">' + label + '</a> ')

    html = STYLE + admin_nav() + '<h1>Payroll</h1>'
    html += '<p style="color:#666;margin-top:-6px;">Gross pay from clocked hours. This is not tax withholding &mdash; hand the totals to your payroll processor.</p>'
    html += '<p>' + _preset("This week", this_mon, today)
    html += _preset("Last week", last_mon, last_mon + _dt.timedelta(days=6))
    html += _preset("Last 2 weeks", today - _dt.timedelta(days=13), today) + '</p>'
    html += ('<form method="GET" action="/payroll" style="margin:8px 0 16px;">'
             '<label>From <input type="date" name="start" value="' + start.isoformat() + '"></label> '
             '<label>To <input type="date" name="end" value="' + end.isoformat() + '"></label> '
             '<button class="btn" type="submit">Show</button></form>')
    html += '<h3 style="margin:6px 0;">Period: ' + start.isoformat() + ' to ' + end.isoformat() + '</h3>'

    if open_flags:
        html += ('<div style="background:#fdecea;border-left:4px solid #e74c3c;padding:8px 12px;margin:8px 0;font-size:13px;">'
                 '<strong>Still clocked in (not counted):</strong> ' + ", ".join(open_flags)
                 + '. Excluded until they clock out.</div>')

    if not roster:
        html += '<p style="color:#999;">No trained crew yet.</p>'
        return html

    html += '<table style="width:100%;border-collapse:collapse;margin-bottom:10px;">'
    html += ('<tr style="background:#2c3e50;color:#fff;font-size:13px;">'
             '<th style="padding:8px;text-align:left;">Employee</th><th style="padding:8px;">State</th>'
             '<th style="padding:8px;">Rate</th><th style="padding:8px;">Reg hrs</th>'
             '<th style="padding:8px;">OT 1.5x</th><th style="padding:8px;">DT 2x</th>'
             '<th style="padding:8px;">Gross</th></tr>')
    for (r, st, reg, ot, dtt, gross) in rows:
        rate_disp = ("$%.2f" % float(r["pay_rate"])) if r["pay_rate"] is not None else '<span style="color:#e74c3c;">set rate</span>'
        html += ('<tr style="border-bottom:1px solid #eee;font-size:13px;">'
                 '<td style="padding:8px;">' + r["first_name"] + " " + r["last_name"] + '</td>'
                 '<td style="padding:8px;text-align:center;">' + st + '</td>'
                 '<td style="padding:8px;text-align:right;">' + rate_disp + '</td>'
                 '<td style="padding:8px;text-align:right;">' + ("%.2f" % reg) + '</td>'
                 '<td style="padding:8px;text-align:right;">' + ("%.2f" % ot) + '</td>'
                 '<td style="padding:8px;text-align:right;">' + ("%.2f" % dtt) + '</td>'
                 '<td style="padding:8px;text-align:right;font-weight:bold;">$' + ("%.2f" % gross) + '</td></tr>')
    html += ('<tr style="background:#f4f6f8;font-weight:bold;font-size:13px;">'
             '<td style="padding:8px;" colspan="3">Total</td>'
             '<td style="padding:8px;text-align:right;">' + ("%.2f" % tot_reg) + '</td>'
             '<td style="padding:8px;text-align:right;">' + ("%.2f" % tot_ot) + '</td>'
             '<td style="padding:8px;text-align:right;">' + ("%.2f" % tot_dt) + '</td>'
             '<td style="padding:8px;text-align:right;">$' + ("%.2f" % tot_gross) + '</td></tr>')
    html += '</table>'
    html += "<script>function prSave(){return confirm('Save this pay period as a permanent record?');}</script>"
    html += ('<p><a class="btn" href="/payroll/export?start=' + start.isoformat() + '&end=' + end.isoformat()
             + '" style="background:#16a085;">&#128190; Download CSV</a> '
             '<form method="POST" action="/payroll/save" style="display:inline;background:none;box-shadow:none;padding:0;" onsubmit="return prSave();">'
             '<input type="hidden" name="start" value="' + start.isoformat() + '">'
             '<input type="hidden" name="end" value="' + end.isoformat() + '">'
             '<button type="submit" class="btn btn-success">&#128190; Save This Run</button></form> '
             '<a class="btn" href="/payroll/history" style="background:#34495e;">&#128203; Run History</a></p>')

    html += '<div class="application" style="margin-top:18px;"><h2>Pay Rates</h2>'
    html += '<p style="color:#666;font-size:13px;">Set the hourly rate and work state for each person. Vegas = NV (daily overtime past 8 hrs), Salt Lake = UT (weekly overtime past 40 only).</p>'
    html += '<form method="POST" action="/payroll">'
    html += '<input type="hidden" name="action" value="save_rates">'
    html += '<input type="hidden" name="start" value="' + start.isoformat() + '">'
    html += '<input type="hidden" name="end" value="' + end.isoformat() + '">'
    html += '<table style="border-collapse:collapse;">'
    for r in roster:
        cur_rate = ("%.2f" % float(r["pay_rate"])) if r["pay_rate"] is not None else ""
        cur_state = (r["work_state"] or "NV")
        nv_sel = " selected" if cur_state == "NV" else ""
        ut_sel = " selected" if cur_state == "UT" else ""
        html += ('<tr><td style="padding:5px 10px 5px 0;">' + r["first_name"] + " " + r["last_name"] + '</td>'
                 '<td style="padding:5px;">$<input type="number" step="0.01" min="0" name="rate_' + str(r["id"]) + '" value="' + cur_rate + '" style="width:80px;padding:5px;"></td>'
                 '<td style="padding:5px;"><select name="state_' + str(r["id"]) + '" style="padding:5px;">'
                 '<option value="NV"' + nv_sel + '>NV (Las Vegas)</option>'
                 '<option value="UT"' + ut_sel + '>UT (Salt Lake)</option>'
                 '</select></td></tr>')
    html += '</table>'
    html += '<button class="btn btn-success" type="submit" style="margin-top:8px;">Save Rates</button>'
    html += '</form></div>'
    return html


@app.route('/payroll/export')
@login_required
def payroll_export():
    import io, csv
    start, end = _payroll_period(request.args)
    roster = _payroll_roster()
    conn = get_db(); cursor = conn.cursor()
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["Employee", "State", "Rate", "Reg Hours", "OT Hours 1.5x", "DT Hours 2x", "Gross Pay", "Period Start", "Period End"])
    for r in roster:
        cursor.execute(
            "SELECT clock_in, clock_out FROM time_punches WHERE candidate_id=%s AND clock_out IS NOT NULL AND DATE(clock_in) BETWEEN %s AND %s",
            (r["id"], start, end))
        punches = [(p["clock_in"], p["clock_out"]) for p in cursor.fetchall()]
        st = (r["work_state"] or "NV")
        reg, ot, dtt, gross = _payroll_compute(punches, st, r["pay_rate"])
        rate_val = ("%.2f" % float(r["pay_rate"])) if r["pay_rate"] is not None else ""
        w.writerow([r["first_name"] + " " + r["last_name"], st, rate_val,
                    "%.2f" % reg, "%.2f" % ot, "%.2f" % dtt, "%.2f" % gross,
                    start.isoformat(), end.isoformat()])
    conn.close()
    fname = "payroll_" + start.isoformat() + "_to_" + end.isoformat() + ".csv"
    return (out.getvalue(), 200, {"Content-Type": "text/csv",
            "Content-Disposition": 'attachment; filename="' + fname + '"'})


@app.route('/payroll/save', methods=['POST'])
@login_required
def payroll_save():
    import datetime as _dt
    start, end = _payroll_period(request.form)
    conn = get_db(); cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS payroll_runs (
            id INT AUTO_INCREMENT PRIMARY KEY,
            batch_id VARCHAR(30),
            period_start DATE, period_end DATE,
            candidate_id INT, employee_name VARCHAR(200), work_state VARCHAR(2),
            pay_rate DECIMAL(6,2), reg_hours DECIMAL(7,2), ot_hours DECIMAL(7,2),
            dt_hours DECIMAL(7,2), gross_pay DECIMAL(9,2),
            saved_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.commit()
    batch = _dt.datetime.now().strftime('%Y%m%d%H%M%S')
    for r in _payroll_roster():
        cursor.execute(
            "SELECT clock_in, clock_out FROM time_punches WHERE candidate_id=%s AND clock_out IS NOT NULL AND DATE(clock_in) BETWEEN %s AND %s",
            (r["id"], start, end))
        punches = [(p["clock_in"], p["clock_out"]) for p in cursor.fetchall()]
        st = (r["work_state"] or "NV")
        reg, ot, dtt, gross = _payroll_compute(punches, st, r["pay_rate"])
        if reg == 0 and ot == 0 and dtt == 0 and gross == 0:
            continue
        cursor.execute(
            "INSERT INTO payroll_runs (batch_id, period_start, period_end, candidate_id, employee_name, work_state, pay_rate, reg_hours, ot_hours, dt_hours, gross_pay) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (batch, start, end, r["id"], (r["first_name"] + " " + r["last_name"]), st,
             r["pay_rate"], reg, ot, dtt, gross))
    conn.commit(); conn.close()
    return redirect('/payroll/history')


@app.route('/payroll/history')
@login_required
def payroll_history():
    conn = get_db(); cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS payroll_runs (
            id INT AUTO_INCREMENT PRIMARY KEY,
            batch_id VARCHAR(30),
            period_start DATE, period_end DATE,
            candidate_id INT, employee_name VARCHAR(200), work_state VARCHAR(2),
            pay_rate DECIMAL(6,2), reg_hours DECIMAL(7,2), ot_hours DECIMAL(7,2),
            dt_hours DECIMAL(7,2), gross_pay DECIMAL(9,2),
            saved_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.commit()
    cursor.execute("SELECT * FROM payroll_runs ORDER BY saved_date DESC, id DESC")
    rows = cursor.fetchall()
    conn.close()
    from collections import OrderedDict
    batches = OrderedDict()
    for r in rows:
        batches.setdefault(r["batch_id"], []).append(r)
    html = STYLE + admin_nav() + '<h1>Payroll History</h1>'
    html += "<script>function delRun(){return confirm('Delete this saved run? The record will be gone.');}</script>"
    html += '<p><a class="btn" href="/payroll" style="background:#7f8c8d;">&larr; Back to Payroll</a></p>'
    if not batches:
        html += '<p style="color:#999;">No saved runs yet. On the Payroll page, pick a period and click "Save This Run."</p>'
        return html
    for bid in batches:
        lines = batches[bid]
        period = str(lines[0]["period_start"]) + " to " + str(lines[0]["period_end"])
        saved = str(lines[0]["saved_date"])[:16]
        total = sum(float(x["gross_pay"] or 0) for x in lines)
        html += '<div class="application" style="margin-bottom:14px;">'
        html += '<h2 style="margin:0 0 4px;">Pay period: ' + period + '</h2>'
        html += '<p class="form-note" style="margin:0 0 8px;">Saved ' + saved + ' &middot; ' + str(len(lines)) + ' paid &middot; total <strong>$' + ('%.2f' % total) + '</strong></p>'
        html += '<table style="width:100%;border-collapse:collapse;font-size:13px;">'
        html += '<tr style="background:#ecf0f1;"><th style="padding:6px;text-align:left;">Employee</th><th>St</th><th>Rate</th><th>Reg</th><th>OT</th><th>DT</th><th>Gross</th></tr>'
        for x in lines:
            rate = ('$%.2f' % float(x["pay_rate"])) if x["pay_rate"] is not None else '-'
            html += ('<tr style="border-bottom:1px solid #eee;"><td style="padding:6px;">' + str(x["employee_name"]) + '</td>'
                     '<td style="text-align:center;">' + str(x["work_state"] or '') + '</td>'
                     '<td style="text-align:right;">' + rate + '</td>'
                     '<td style="text-align:right;">' + ('%.2f' % float(x["reg_hours"] or 0)) + '</td>'
                     '<td style="text-align:right;">' + ('%.2f' % float(x["ot_hours"] or 0)) + '</td>'
                     '<td style="text-align:right;">' + ('%.2f' % float(x["dt_hours"] or 0)) + '</td>'
                     '<td style="text-align:right;font-weight:bold;">$' + ('%.2f' % float(x["gross_pay"] or 0)) + '</td></tr>')
        html += '</table>'
        html += ('<form method="POST" action="/payroll/history/' + str(bid) + '/delete" style="display:inline;background:none;box-shadow:none;padding:0;" onsubmit="return delRun();">'
                 '<button type="submit" class="btn" style="font-size:12px;background:#c0392b;margin-top:8px;">Delete this run</button></form>')
        html += '</div>'
    return html


@app.route('/payroll/history/<batch_id>/delete', methods=['POST'])
@login_required
def payroll_history_delete(batch_id):
    conn = get_db(); cursor = conn.cursor()
    try:
        cursor.execute("DELETE FROM payroll_runs WHERE batch_id=%s", (batch_id,))
        conn.commit()
    except Exception:
        pass
    conn.close()
    return redirect('/payroll/history')


@app.route('/schedule/timesheets')
@login_required
def schedule_timesheets():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT time_punches.*, candidates.first_name, candidates.last_name,"
        " cleaning_jobs.scheduled_date, cleaning_jobs.service_type,"
        " customers.first_name as cust_first, customers.last_name as cust_last"
        " FROM time_punches"
        " JOIN candidates ON time_punches.candidate_id = candidates.id"
        " LEFT JOIN cleaning_jobs ON time_punches.cleaning_job_id = cleaning_jobs.id"
        " LEFT JOIN customers ON cleaning_jobs.customer_id = customers.id"
        " ORDER BY time_punches.clock_in DESC LIMIT 100")
    punches = cursor.fetchall()
    conn.close()
    html = STYLE + admin_nav() + "<h1>Timesheets</h1>"
    html += "<p><a class='btn' href='/schedule'>&larr; Back to Schedule</a></p>"
    if not punches:
        html += "<div class='info'><p>No time punches yet.</p></div>"
        return html
    html += "<style>.ts-table{width:100%;border-collapse:collapse;margin-top:1rem;}.ts-table th{background:#5C3D2E;color:#FFF9F0;padding:10px 12px;text-align:left;font-size:13px;}.ts-table td{padding:10px 12px;border-bottom:1px solid #eee;font-size:13px;vertical-align:middle;}.ts-table tr:hover td{background:#fdf6ec;}</style>"
    html += "<table class='ts-table'><tr><th>Staff</th><th>Job</th><th>Clock In</th><th>Clock Out</th><th>Hours</th><th>Location</th></tr>"
    for p in punches:
        name = p["first_name"] + " " + p["last_name"]
        job_label = (p["cust_first"] + " " + p["cust_last"] + " (" + str(p["scheduled_date"]) + ")") if p.get("cust_first") else "General"
        cin  = str(p["clock_in"])[:16] if p["clock_in"] else "—"
        cout = str(p["clock_out"])[:16] if p["clock_out"] else "Still clocked in"
        if p["clock_in"] and p["clock_out"]:
            diff = (p["clock_out"] - p["clock_in"]).total_seconds()
            hrs = int(diff // 3600)
            mins = int((diff % 3600) // 60)
            hours_str = str(hrs) + "h " + str(mins) + "m"
        else:
            hours_str = "—"
        if p["clock_in_lat"] and p["clock_in_lng"]:
            map_url = "https://maps.google.com/?q=" + str(p["clock_in_lat"]) + "," + str(p["clock_in_lng"])
            location = "<a href='" + map_url + "' target='_blank' style='color:#3498db;'>View Map</a>"
        else:
            location = "—"
        html += "<tr><td>" + name + "</td><td>" + job_label + "</td><td>" + cin + "</td><td>" + cout + "</td><td>" + hours_str + "</td><td>" + location + "</td></tr>"
    html += "</table>"
    return html


@app.route('/timeclock/clockin', methods=['POST'])
def timeclock_clockin():
    trainee_id = session.get('trainee_id')
    if not trainee_id:
        return redirect('/trainee-login')
    job_id = request.form.get('job_id') or None
    lat = request.form.get('lat') or None
    lng = request.form.get('lng') or None
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT candidate_id FROM trainees WHERE id=%s', (trainee_id,))
    t = cursor.fetchone()
    if t:
        cursor.execute('SELECT id FROM time_punches WHERE candidate_id=%s AND clock_out IS NULL', (t['candidate_id'],))
        if not cursor.fetchone():
            cursor.execute(
                'INSERT INTO time_punches (candidate_id, cleaning_job_id, clock_in, clock_in_lat, clock_in_lng) VALUES (%s, %s, NOW(), %s, %s)',
                (t['candidate_id'], job_id, lat, lng))
            conn.commit()
    conn.close()
    return redirect('/timeclock')


@app.route('/timeclock/clockout', methods=['POST'])
def timeclock_clockout():
    trainee_id = session.get('trainee_id')
    if not trainee_id:
        return redirect('/trainee-login')
    lat = request.form.get('lat') or None
    lng = request.form.get('lng') or None
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT candidate_id FROM trainees WHERE id=%s', (trainee_id,))
    t = cursor.fetchone()
    if t:
        cursor.execute(
            'UPDATE time_punches SET clock_out=NOW(), clock_out_lat=%s, clock_out_lng=%s WHERE candidate_id=%s AND clock_out IS NULL',
            (lat, lng, t['candidate_id']))
        conn.commit()
    conn.close()
    return redirect('/timeclock')


@app.route('/timeclock')
def timeclock_portal():
    trainee_id = session.get('trainee_id')
    if not trainee_id:
        return redirect('/trainee-login')
    import datetime as _dt
    today = _dt.date.today()
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(
        'SELECT candidates.id as cand_id, candidates.first_name FROM trainees'
        ' JOIN candidates ON trainees.candidate_id = candidates.id WHERE trainees.id=%s',
        (trainee_id,))
    cand = cursor.fetchone()
    cand_id = cand['cand_id'] if cand else None
    today_jobs = []
    active_punch = None
    if cand_id:
        cursor.execute(
            'SELECT cleaning_jobs.id, cleaning_jobs.scheduled_time, cleaning_jobs.service_type,'
            ' customers.first_name as cust_first, customers.last_name as cust_last'
            ' FROM cleaning_job_crew'
            ' JOIN cleaning_jobs ON cleaning_job_crew.cleaning_job_id = cleaning_jobs.id'
            ' JOIN customers ON cleaning_jobs.customer_id = customers.id'
            ' WHERE cleaning_job_crew.candidate_id=%s AND cleaning_jobs.scheduled_date=%s'
            " AND cleaning_jobs.status IN ('scheduled','in_progress')",
            (cand_id, today))
        today_jobs = cursor.fetchall()
        cursor.execute('SELECT * FROM time_punches WHERE candidate_id=%s AND clock_out IS NULL', (cand_id,))
        active_punch = cursor.fetchone()
    conn.close()
    tc_parts = []
    tc_parts.append(STYLE + trainee_nav())
    tc_parts.append('<h1>Time Clock</h1>')
    tc_parts.append('<script>'
                    'var _lat="",_lng="";'
                    'if(navigator.geolocation){'
                    'navigator.geolocation.getCurrentPosition('
                    'function(p){_lat=p.coords.latitude;_lng=p.coords.longitude;'
                    'document.getElementById("tc-status").textContent="Location ready."},'
                    'function(){document.getElementById("tc-status").textContent="Location unavailable."}'
                    ')}'
                    'function injectGPS(la,ln){'
                    'document.getElementById(la).value=_lat;'
                    'document.getElementById(ln).value=_lng;'
                    '}'
                    '</script>')
    tc_parts.append('<p id="tc-status" style="color:#888;font-size:13px;">Getting location...</p>')
    if active_punch:
        cin = str(active_punch['clock_in'])[:16]
        tc_parts.append('<div class="success">'
                        '<p><strong>Clocked in since:</strong> ' + cin + '</p>'
                        '<form method="POST" action="/timeclock/clockout"'
                        ' style="background:none;box-shadow:none;padding:0;">'
                        '<input type="hidden" name="lat" id="out-lat">'
                        '<input type="hidden" name="lng" id="out-lng">'
                        '<button class="btn" type="submit" style="background:#c0392b;"'
                        ' onclick="injectGPS(&apos;out-lat&apos;,&apos;out-lng&apos;)">'
                        'Clock Out</button></form></div>')
    elif today_jobs:
        tc_parts.append('<p>Select your job to clock in:</p>')
        for j in today_jobs:
            t = format_job_time(j['scheduled_time']) if j['scheduled_time'] else ''
            label = (t + ' - ' if t else '') + j['cust_first'] + ' ' + j['cust_last']
            jid = str(j['id'])
            la = 'lat-' + jid
            ln = 'lng-' + jid
            oc = 'injectGPS(&apos;' + la + '&apos;,&apos;' + ln + '&apos;)'
            tc_parts.append(
                '<div class="application">'
                '<p><strong>' + label + '</strong></p>'
                '<p>' + (j['service_type'] or '') + '</p>'
                '<form method="POST" action="/timeclock/clockin"'
                ' style="background:none;box-shadow:none;padding:0;">'
                '<input type="hidden" name="job_id" value="' + jid + '">'
                '<input type="hidden" name="lat" id="' + la + '">'
                '<input type="hidden" name="lng" id="' + ln + '">'
                '<button class="btn btn-success" type="submit"'
                ' onclick="' + oc + '">Clock In</button>'
                '</form></div>'
            )
    else:
        tc_parts.append('<div class="info"><p>No jobs assigned for today.</p></div>')
    tc_parts.append('<p style="margin-top:1rem;"><a class="btn" href="/trainee/documents"'
                    ' style="background:#95a5a6;">Back to Portal</a></p>')
    return ''.join(tc_parts)

COMPLIANCE_CATEGORIES = ['Insurance', 'Tax Filing', 'License', 'Registration', 'Payroll', 'Other']
COMPLIANCE_RECURRENCE = {'one_time': 'One-Time', 'monthly': 'Monthly', 'quarterly': 'Quarterly', 'annual': 'Annual'}
COMPLIANCE_STATUS = {
    'current':   ('Current',   '#27ae60'),
    'due_soon':  ('Due Soon',  '#f39c12'),
    'overdue':   ('Overdue',   '#c0392b'),
    'completed': ('Completed', '#3498db'),
}
MARKETS = ['Las Vegas', 'Salt Lake City', 'Both']


def compliance_status_badge(status, due_date=None):
    import datetime as _dt
    if due_date and status != 'completed':
        days = (due_date - _dt.date.today()).days
        if days < 0:
            status = 'overdue'
        elif days <= 30:
            status = 'due_soon'
        else:
            status = 'current'
    label, color = COMPLIANCE_STATUS.get(status, ('Unknown', '#95a5a6'))
    return f'<span style="background:{color};color:white;padding:3px 10px;border-radius:4px;font-size:12px;font-weight:bold;">{label}</span>'


def advance_compliance_date(due_date, recurrence):
    import calendar as _cal
    import datetime as _dt
    if recurrence == 'monthly':
        m, y = due_date.month + 1, due_date.year
        if m > 12: m, y = 1, y + 1
        return due_date.replace(year=y, month=m, day=min(due_date.day, _cal.monthrange(y, m)[1]))
    elif recurrence == 'quarterly':
        m, y = due_date.month + 3, due_date.year
        while m > 12: m, y = m - 12, y + 1
        return due_date.replace(year=y, month=m, day=min(due_date.day, _cal.monthrange(y, m)[1]))
    elif recurrence == 'annual':
        try:
            return due_date.replace(year=due_date.year + 1)
        except ValueError:
            return due_date.replace(year=due_date.year + 1, day=28)
    return None


@app.route('/compliance')
@login_required
def compliance_list():
    import datetime as _dt
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM compliance_items ORDER BY due_date ASC')
    items = cursor.fetchall()
    conn.close()
    today = _dt.date.today()
    html = STYLE + admin_nav() + """<style>
    .comp-table{width:100%;border-collapse:collapse;margin-top:1rem;}
    .comp-table th{background:#5C3D2E;color:#FFF9F0;padding:10px 14px;text-align:left;font-size:13px;}
    .comp-table td{padding:10px 14px;border-bottom:1px solid #eee;font-size:14px;vertical-align:middle;}
    .comp-table tr:hover td{background:#fdf6ec;}
    </style>"""
    html += '<h1>Compliance</h1><p><a class="btn btn-success" href="/compliance/new">+ Add Item</a></p>'
    if not items:
        html += '<div class="info"><p>No compliance items yet.</p></div>'
    else:
        html += '<table class="comp-table"><tr><th>Category</th><th>Description</th><th>Market</th><th>Due Date</th><th>Recurrence</th><th>Status</th><th>Notes</th><th></th></tr>'
        for item in items:
            days = (item['due_date'] - today).days
            badge = compliance_status_badge(item['status'], item['due_date'])
            days_str = f'({abs(days)}d overdue)' if days < 0 else f'({days}d)' if days <= 30 else ''
            rec_label = COMPLIANCE_RECURRENCE.get(item['recurrence'], item['recurrence'])
            notes_short = (item['notes'] or '')[:50]
            html += f'''<tr>
                <td>{item["category"]}</td>
                <td><strong>{item["description"]}</strong></td>
                <td>{item["market"]}</td>
                <td>{item["due_date"]} <span style="font-size:12px;color:#888;">{days_str}</span></td>
                <td>{rec_label}</td>
                <td>{badge}</td>
                <td style="font-size:12px;color:#666;">{notes_short}</td>
                <td><a class="btn" href="/compliance/{item["id"]}/edit">Edit</a></td>
            </tr>'''
        html += '</table>'
    return html


@app.route('/compliance/seed-utah', methods=['GET'])
@login_required
def compliance_seed_utah():
    conn = get_db()
    cursor = conn.cursor()
    items = [
        ('Registration', 'Utah Dept of Commerce - Business Registration', 'Salt Lake City', '2026-12-31', 'one_time', 'pending', 'corporations.utah.gov | 801-530-4849'),
        ('Tax Filing', 'Utah State Tax Commission - Account and Sales Tax Number', 'Salt Lake City', '2026-12-31', 'one_time', 'pending', 'tax.utah.gov | 801-297-2200'),
        ('License', 'SLC Business License - 451 S State St Room 225', 'Salt Lake City', '2026-12-31', 'annual', 'pending', 'slc.gov/finance/business-licensing | 801-535-6644'),
        ('Other', 'Utah Unemployment Insurance', 'Salt Lake City', '2026-12-31', 'one_time', 'pending', 'jobs.utah.gov/ui/employer | 801-526-9235'),
    ]
    for i in items:
        cursor.execute('INSERT INTO compliance_items (category,description,market,due_date,recurrence,status,notes) VALUES (%s,%s,%s,%s,%s,%s,%s)', i)
    conn.commit()
    conn.close()
    return redirect('/compliance')

@app.route('/compliance/new', methods=['GET', 'POST'])
@login_required
def compliance_new():
    if request.method == 'POST':
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute('''INSERT INTO compliance_items
            (category, description, market, due_date, recurrence, status, notes)
            VALUES (%s, %s, %s, %s, %s, %s, %s)''',
            (request.form['category'], request.form['description'],
             request.form.get('market', 'Las Vegas'), request.form['due_date'],
             request.form.get('recurrence', 'one_time'), 'current',
             request.form.get('notes', '')))
        conn.commit()
        conn.close()
        return redirect('/compliance')
    cat_opts = ''.join(f'<option value="{c}">{c}</option>' for c in COMPLIANCE_CATEGORIES)
    rec_opts = ''.join(f'<option value="{v}">{l}</option>' for v, l in COMPLIANCE_RECURRENCE.items())
    mkt_opts = ''.join(f'<option value="{m}">{m}</option>' for m in MARKETS)
    return STYLE + admin_nav() + f'''
    <h1>Add Compliance Item</h1>
    <form method="POST">
        <label>Category:</label><select name="category">{cat_opts}</select>
        <label>Description:</label>
        <input type="text" name="description" required placeholder="e.g. Workers Comp Insurance monthly payment">
        <label>Market:</label><select name="market">{mkt_opts}</select>
        <label>Due Date:</label><input type="date" name="due_date" required>
        <label>Recurrence:</label><select name="recurrence">{rec_opts}</select>
        <label>Notes (carrier, policy number, contact, etc.):</label>
        <textarea name="notes" rows="3"></textarea>
        <button class="btn btn-success" type="submit">Save Item</button>
        <a class="btn" href="/compliance" style="background:#95a5a6;">Cancel</a>
    </form>'''


@app.route('/compliance/<int:item_id>/edit', methods=['GET', 'POST'])
@login_required
def compliance_edit(item_id):
    import datetime as _dt
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM compliance_items WHERE id=%s', (item_id,))
    item = cursor.fetchone()
    if not item:
        conn.close()
        return redirect('/compliance')
    if request.method == 'POST':
        action = request.form.get('action', 'save')
        new_due = request.form['due_date']
        recurrence = request.form.get('recurrence', 'one_time')
        if action == 'complete' and recurrence != 'one_time':
            base = _dt.datetime.strptime(new_due, '%Y-%m-%d').date()
            nxt = advance_compliance_date(base, recurrence)
            if nxt:
                new_due = nxt.strftime('%Y-%m-%d')
        cursor.execute('''UPDATE compliance_items SET category=%s, description=%s, market=%s,
            due_date=%s, recurrence=%s, status=%s, notes=%s WHERE id=%s''',
            (request.form['category'], request.form['description'],
             request.form.get('market', 'Las Vegas'), new_due,
             recurrence, 'current', request.form.get('notes', ''), item_id))
        conn.commit()
        conn.close()
        return redirect('/compliance')
    conn.close()
    cat_opts = ''.join(f'<option value="{c}" {"selected" if c == item["category"] else ""}>{c}</option>' for c in COMPLIANCE_CATEGORIES)
    rec_opts = ''.join(f'<option value="{v}" {"selected" if v == item["recurrence"] else ""}>{l}</option>' for v, l in COMPLIANCE_RECURRENCE.items())
    mkt_opts = ''.join(f'<option value="{m}" {"selected" if m == item["market"] else ""}>{m}</option>' for m in MARKETS)
    return STYLE + admin_nav() + f'''
    <h1>Edit: {item["description"]}</h1>
    <form method="POST">
        <label>Category:</label><select name="category">{cat_opts}</select>
        <label>Description:</label>
        <input type="text" name="description" required value="{item["description"]}">
        <label>Market:</label><select name="market">{mkt_opts}</select>
        <label>Due Date:</label><input type="date" name="due_date" required value="{item["due_date"]}">
        <label>Recurrence:</label><select name="recurrence">{rec_opts}</select>
        <label>Notes:</label>
        <textarea name="notes" rows="3">{item["notes"] or ""}</textarea>
        <button class="btn btn-success" type="submit" name="action" value="save">Save Changes</button>
        <button class="btn" type="submit" name="action" value="complete"
            style="background:#27ae60;"
            onclick="return confirm('Mark as filed/paid and advance to next due date?')">
            &#10003; Mark Filed / Paid
        </button>
        <a class="btn" href="/compliance" style="background:#95a5a6;">Cancel</a>
    </form>'''


# ── Document Library Routes ───────────────────────────────────────────────────

@app.route('/admin/documents')
@login_required
def admin_documents():
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT * FROM documents ORDER BY title")
    docs = cur.fetchall()
    return render_template('admin_documents.html', documents=docs)


@app.route('/admin/documents/add', methods=['GET', 'POST'])
def admin_add_document():
    if not session.get('logged_in'):
        return redirect('/login')
    if request.method == 'POST':
        title = request.form.get('title', '').strip()
        doc_type = request.form.get('doc_type', 'signable')
        drive_link = request.form.get('drive_link', '').strip()
        description = request.form.get('description', '').strip()
        file_url = ''
        uploaded_file = request.files.get('document_file')
        if uploaded_file and uploaded_file.filename:
            upload_result = cloudinary.uploader.upload(
                uploaded_file,
                resource_type='image',
                folder='imhotep_docs',
                use_filename=True,
                unique_filename=True,
                access_mode='public',
                type='upload'
            )
            file_url = upload_result.get('secure_url', '')
        conn = get_db()
        cur = conn.cursor()
        category = request.form.get('category', 'onboarding')
        cur.execute(
            "INSERT INTO documents (title, doc_type, drive_link, file_url, description, active, category) VALUES (%s, %s, %s, %s, %s, %s, %s)",
            (title, doc_type, drive_link, file_url, description, 1, category)
        )
        conn.commit()
        return redirect('/admin/documents')
    return render_template('admin_document_form.html', doc=None)


@app.route('/admin/documents/delete/<int:doc_id>')
def delete_document(doc_id):
    if not session.get('logged_in'):
        return redirect('/login')

    conn = get_db()
    cur = conn.cursor()
    cur.execute("DELETE FROM documents WHERE id=%s", (doc_id,))
    conn.commit()
    return redirect('/admin/documents')


@app.route('/admin/documents/edit/<int:doc_id>', methods=['GET', 'POST'])
def admin_edit_document(doc_id):
    if not session.get('logged_in'):
        return redirect('/login')
    conn = get_db()
    cur = conn.cursor()
    if request.method == 'POST':
        title = request.form.get('title', '').strip()
        doc_type = request.form.get('doc_type', 'signable')
        drive_link = request.form.get('drive_link', '').strip()
        description = request.form.get('description', '').strip()
        active = 1 if request.form.get('active') else 0
        uploaded_file = request.files.get('document_file')
        file_url = request.form.get('existing_file_url', '')
        if uploaded_file and uploaded_file.filename:
            upload_result = cloudinary.uploader.upload(
                uploaded_file,
                resource_type='image',
                folder='imhotep_docs',
                use_filename=True,
                unique_filename=True,
                access_mode='public',
                type='upload'
            )
            file_url = upload_result.get('secure_url', '')
        category = request.form.get('category', 'onboarding')
        cur.execute(
            "UPDATE documents SET title=%s, doc_type=%s, drive_link=%s, file_url=%s, description=%s, active=%s, category=%s WHERE id=%s",
            (title, doc_type, drive_link, file_url, description, active, category, doc_id)
        )
        conn.commit()
        return redirect('/admin/documents')
    cur.execute("SELECT * FROM documents WHERE id=%s", (doc_id,))
    doc = cur.fetchone()
    return render_template('admin_document_form.html', doc=doc)


@app.route('/admin/documents/assign/<int:trainee_id>', methods=['GET', 'POST'])
def admin_assign_documents(trainee_id):
    if not session.get('logged_in'):
        return redirect('/login')
    conn = get_db()
    cur = conn.cursor()
    if request.method == 'POST':
        selected_ids = request.form.getlist('document_ids')
        # Remove unselected assignments that are still pending
        cur.execute(
            "DELETE FROM trainee_documents WHERE trainee_id=%s AND status='pending' AND document_id NOT IN ({})".format(
                ','.join(['%s'] * len(selected_ids)) if selected_ids else '0'
            ),
            [trainee_id] + [int(i) for i in selected_ids] if selected_ids else [trainee_id]
        )
        for doc_id in selected_ids:
            cur.execute(
                "INSERT IGNORE INTO trainee_documents (trainee_id, document_id) VALUES (%s, %s)",
                (trainee_id, int(doc_id))
            )
        conn.commit()
        return redirect(url_for('trainee_detail', trainee_id=trainee_id))
    cur.execute("SELECT * FROM trainees WHERE id=%s", (trainee_id,))
    trainee = cur.fetchone()
    cur.execute("SELECT * FROM documents WHERE active=1 ORDER BY title")
    all_docs = cur.fetchall()
    cur.execute("SELECT document_id FROM trainee_documents WHERE trainee_id=%s", (trainee_id,))
    assigned_ids = {row['document_id'] for row in cur.fetchall()}
    return render_template('admin_assign_documents.html', trainee=trainee, documents=all_docs, assigned_ids=assigned_ids)


@app.route('/admin/documents/verify/<int:assignment_id>', methods=['POST'])
def admin_verify_document(assignment_id):
    if not session.get('logged_in'):
        return redirect('/login')
    return redirect(url_for('trainee_detail', trainee_id=row['trainee_id']))
    cur = conn.cursor()
    verified_by = session.get('username', 'Admin')
    cur.execute(
        "UPDATE trainee_documents SET status='verified', verified_by=%s, verified_date=NOW() WHERE id=%s",
        (verified_by, assignment_id)
    )
    conn.commit()
    cur.execute("SELECT trainee_id FROM trainee_documents WHERE id=%s", (assignment_id,))
    row = cur.fetchone()
    return redirect(url_for('trainees_list'))


def _add_timeclock_links(page_html):
    """Add My Training + Time Clock links next to the My Documents link.

    The trainee documents templates have their own hardcoded menu that is
    missing the Time Clock link, which strands staff who need to clock in.
    Rather than editing the template, we inject the links into the rendered
    HTML right before it is sent to the browser.
    """
    try:
        training_link = '<a href="/training">My Training</a>'
        clock_link = '<a href="/timeclock">&#9200; Time Clock</a>'
        if 'href="/timeclock"' in page_html:
            return page_html  # already has it, nothing to do

        needle = '<a href="/trainee/documents">My Documents</a>'
        if needle in page_html:
            replacement = training_link + needle + clock_link
            return page_html.replace(needle, replacement, 1)

        # fall back: some templates may write the link slightly differently
        alt = "<a href='/trainee/documents'>My Documents</a>"
        if alt in page_html:
            replacement = training_link + alt + clock_link
            return page_html.replace(alt, replacement, 1)

        return page_html
    except Exception:
        return page_html


@app.route('/trainee/documents')
def trainee_documents():
    if not session.get('trainee_id'):
        return redirect('/trainee-login')
    trainee_id = session.get('trainee_id')
    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
        SELECT td.id as assignment_id, d.title, d.doc_type, d.drive_link, d.file_url, d.description,
               td.status, td.signed_date, td.verified_date, td.verified_by
        FROM trainee_documents td
        JOIN documents d ON td.document_id = d.id
        WHERE td.trainee_id = %s AND (d.category IS NULL OR d.category = 'onboarding')
        ORDER BY d.title
    """, (trainee_id,))
    docs = cur.fetchall()
    conn.close()
    return _add_timeclock_links(render_template('trainee_documents.html', documents=docs))


@app.route('/trainee/documents/sign/<int:assignment_id>', methods=['GET', 'POST'])
def trainee_sign_document(assignment_id):
    if not session.get('trainee_id'):
        return redirect('/trainee-login')
    conn = get_db()
    cur = conn.cursor()
    if request.method == 'POST':
        signature_data = request.form.get('signature_data', '')
        cur.execute(
            "UPDATE trainee_documents SET status='signed', signature_data=%s, signed_date=NOW() WHERE id=%s",
            (signature_data, assignment_id)
        )
        conn.commit()
        return redirect('/trainee/documents')
    cur.execute("""
        SELECT td.*, d.title, d.drive_link, d.file_url, d.description
        FROM trainee_documents td
        JOIN documents d ON td.document_id = d.id
        WHERE td.id=%s
    """, (assignment_id,))
    assignment = cur.fetchone()
    return _add_timeclock_links(render_template('trainee_sign_document.html', assignment=assignment))

# ── End Document Library Routes ───────────────────────────────────────────────




@app.route('/leads/<int:lead_id>/convert', methods=['POST'])
def convert_lead(lead_id):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM leads WHERE id = %s', (lead_id,))
    row = cursor.fetchone()
    if row is None:
        conn.close()
        return redirect('/leads')
    if isinstance(row, dict):
        lead = row
    else:
        cols = [d[0] for d in cursor.description]
        lead = dict(zip(cols, row))

    # Name: handle either a single 'name' column or first/last columns
    full_name = (lead.get('name') or
                 ((lead.get('first_name') or '') + ' ' + (lead.get('last_name') or '')).strip())
    parts = (full_name or 'Unknown').split(' ', 1)
    first_name = parts[0]
    last_name = parts[1] if len(parts) > 1 else ''

    phone = (lead.get('phone') or '').strip()
    email = (lead.get('email') or '').strip()
    address = (lead.get('address') or '').strip()
    lead_source_id = lead.get('lead_source_id') or lead.get('source_id') or None

    # Duplicate guard: same phone = same customer
    existing = None
    if phone:
        cursor.execute('SELECT id FROM customers WHERE phone = %s', (phone,))
        existing = cursor.fetchone()

    if existing is None:
        cursor.execute("""INSERT INTO customers
            (first_name, last_name, phone, email, address, active, lead_source_id)
            VALUES (%s, %s, %s, %s, %s, %s, %s)""",
            (first_name, last_name, phone, email, address, 1, lead_source_id))

    # Mark the lead as done so pipeline counts stay honest
    if 'status' in lead:
        cursor.execute('UPDATE leads SET status = %s WHERE id = %s', ('done', lead_id))

    conn.commit()
    conn.close()
    return redirect('/customers')

# --- short source-tagged ad links (auto-generated) ---
_SHORT_SOURCES = {
    'fb': 'facebook',
    'nd': 'nextdoor',
    'gg': 'google',
    'cl': 'craigslist',
    'yelp': 'yelp',
    'ig': 'instagram',
    'tt': 'tiktok',
    'tb': 'thumbtack',
}

def _short_link_redirect():
    from flask import request as _rq, redirect as _rd
    _code = _rq.path.strip('/').lower()
    _src = _SHORT_SOURCES.get(_code, 'direct')
    return _rd('/quote?utm_source=' + _src, code=302)

for _sc, _ss in _SHORT_SOURCES.items():
    if not any(_r.rule == '/' + _sc for _r in app.url_map.iter_rules()):
        app.add_url_rule('/' + _sc, 'shortlink_' + _sc, _short_link_redirect)
# --- end short ad links ---

# --- city + source short ad links (auto-generated) ---
_SHORT_CITY_SOURCES = {
    'lv-fb':   ('lv',  'facebook'),
    'slc-fb':  ('slc', 'facebook'),
    'lv-fbg':  ('lv',  'fbgroup'),
    'slc-fbg': ('slc', 'fbgroup'),
    'lv-nd':   ('lv',  'nextdoor'),
    'slc-nd':  ('slc', 'nextdoor'),
    'lv-gg':   ('lv',  'google'),
    'slc-gg':  ('slc', 'google'),
}

def _short_city_link_redirect():
    from flask import request as _rq, redirect as _rd
    _code = _rq.path.strip('/').lower()
    _pair = _SHORT_CITY_SOURCES.get(_code)
    if not _pair:
        return _rd('/quote', code=302)
    _city, _src = _pair
    return _rd('/quote?city=' + _city + '&utm_source=' + _src, code=302)

for _sc2 in _SHORT_CITY_SOURCES:
    if not any(_r.rule == '/' + _sc2 for _r in app.url_map.iter_rules()):
        app.add_url_rule('/' + _sc2, 'citylink_' + _sc2.replace('-', '_'), _short_city_link_redirect)
# --- end city + source short ad links ---

# ---------------------------------------------------------------------------
# RND_MODULE_V1 -- Research & Development  (RND_PYRAMID_V1 applied)  (RND_DICTFIX_V1 applied)
# Small problems take the decision path, large ones take the research path.
# Admin-only (session['logged_in']) + RND_CODE passcode. 404 to everyone else.
# ---------------------------------------------------------------------------
import os as _rnd_os
import html as _rnd_html
from datetime import datetime as _rnd_dt

_RND_DECISION_STEPS = [
    "Identify the problem",
    "Generate alternatives",
    "Evaluate and select",
    "Implement",
    "Evaluate the result",
]

_RND_RESEARCH_STEPS = [
    "Define the problem",
    "Literature review",
    "Design / hypothesis",
    "Collect data",
    "Analyze data",
    "Conclusions and recommendations",
    "Implement",
    "Evaluate the result",
]

_RND_DOMAINS = ["marketing", "hiring", "pricing", "labor", "ops", "finance", "product"]
_RND_READY = {"done": False}
_RND_404 = ("<h1>Not Found</h1><p>The requested URL was not found on the server.</p>", 404)


def _rnd_conn():
    return get_db()


def _rnd_style():
    return globals().get("STYLE", "")


def _rnd_nav():
    fn = globals().get("admin_nav")
    try:
        return fn() if callable(fn) else ""
    except Exception:
        return ""


def _rnd_is_admin():
    return bool(session.get("logged_in"))


def _rnd_unlocked():
    return bool(session.get("rnd_ok"))


def _rnd_esc(v):
    return _rnd_html.escape("" if v is None else str(v))


def _rnd_init():
    if _RND_READY["done"]:
        return
    conn = _rnd_conn()
    cur = conn.cursor()
    cur.execute("""CREATE TABLE IF NOT EXISTS rnd_problems (
        id INT AUTO_INCREMENT PRIMARY KEY,
        title VARCHAR(255) NOT NULL,
        statement TEXT,
        domain VARCHAR(50),
        reversible TINYINT(1) DEFAULT 0,
        recurring TINYINT(1) DEFAULT 0,
        data_on_hand TINYINT(1) DEFAULT 0,
        cost_bounded TINYINT(1) DEFAULT 0,
        path VARCHAR(20),
        path_override TINYINT(1) DEFAULT 0,
        status VARCHAR(20) DEFAULT 'open',
        current_step INT DEFAULT 1,
        opened_at DATETIME,
        closed_at DATETIME,
        decision_made TEXT,
        predicted TEXT,
        metric VARCHAR(100),
        baseline DECIMAL(12,2),
        review_date DATE,
        actual DECIMAL(12,2),
        outcome VARCHAR(20),
        lesson TEXT
    )""")
    cur.execute("""CREATE TABLE IF NOT EXISTS rnd_steps (
        id INT AUTO_INCREMENT PRIMARY KEY,
        problem_id INT NOT NULL,
        step_no INT,
        step_name VARCHAR(100),
        content TEXT,
        completed TINYINT(1) DEFAULT 0,
        completed_at DATETIME,
        INDEX (problem_id)
    )""")
    cur.execute("""CREATE TABLE IF NOT EXISTS rnd_config (
        k VARCHAR(50) PRIMARY KEY,
        v VARCHAR(255)
    )""")
    try:
        cur.execute("INSERT IGNORE INTO rnd_config (k, v) VALUES ('passcode', %s)",
                    ("6968",))
    except Exception:
        pass
    for _c in ("what_is", "what_should_be"):
        try:
            cur.execute("SELECT " + _c + " FROM rnd_problems LIMIT 1")
        except Exception:
            try:
                cur.execute("ALTER TABLE rnd_problems ADD COLUMN " + _c + " TEXT")
            except Exception:
                pass
    conn.commit()
    cur.close()
    conn.close()
    _RND_READY["done"] = True


def _rnd_triage(reversible, recurring, data_on_hand, cost_bounded):
    """Four yeses -> decision path. Any no -> research path."""
    return "decision" if all([reversible, recurring, data_on_hand, cost_bounded]) else "research"


def _rnd_chk(name, label):
    return ('<label style="display:block;margin:4px 0">'
            '<input type="checkbox" name="' + name + '" value="1"> ' + label + '</label>')


def _rnd_gate_page():
    b = ['<h1>R&amp;D</h1>',
         '<p>This area requires the R&amp;D passcode.</p>',
         '<form method="POST" action="/rnd/unlock" style="max-width:340px">',
         '<p><input type="password" name="code" autofocus '
         'style="width:100%;padding:10px" placeholder="Passcode"></p>',
         '<p><button type="submit" class="btn">Enter</button></p>',
         '</form>']
    if request.args.get("bad"):
        b.insert(2, '<p style="color:#b00"><b>Incorrect passcode.</b></p>')
    return _rnd_style() + _rnd_nav() + ''.join(b)


def _rnd_get_code():
    """Passcode from rnd_config; falls back to the RND_CODE env var."""
    _rnd_init()
    val = None
    try:
        conn = _rnd_conn()
        cur = conn.cursor()
        cur.execute("SELECT v FROM rnd_config WHERE k='passcode'")
        row = cur.fetchone()
        cur.close()
        conn.close()
        if row:
            try:
                val = row["v"]
            except Exception:
                val = list(row.values())[0]
    except Exception:
        val = None
    if val:
        return str(val).strip()
    return _rnd_os.environ.get("RND_CODE", "")


def _rnd_setcode():
    if not _rnd_is_admin():
        return _RND_404
    if not _rnd_unlocked():
        return redirect("/rnd")
    _rnd_init()
    newcode = (request.form.get("newcode") or "").strip()
    if not newcode:
        return redirect("/rnd?badnew=1")
    conn = _rnd_conn()
    cur = conn.cursor()
    cur.execute("REPLACE INTO rnd_config (k, v) VALUES ('passcode', %s)", (newcode,))
    conn.commit()
    cur.close()
    conn.close()
    return redirect("/rnd?changed=1")


def _rnd_unlock():
    if not _rnd_is_admin():
        return _RND_404
    expected = _rnd_get_code()
    supplied = (request.form.get("code") or "").strip()
    if expected and supplied == expected:
        session["rnd_ok"] = True
        return redirect("/rnd")
    return redirect("/rnd?bad=1")


def _rnd_list(pf=None):
    if not _rnd_is_admin():
        return _RND_404
    if not _rnd_unlocked():
        return _rnd_gate_page()
    pf = pf or {}
    _rnd_init()
    conn = _rnd_conn()
    cur = conn.cursor()
    cur.execute("""SELECT id, title, domain, path, status, current_step, outcome
                   FROM rnd_problems ORDER BY (status='closed'), id DESC""")
    rows = cur.fetchall()
    cur.close()
    conn.close()

    body = ['<h1>R&amp;D</h1>',
            '<p style="color:#666">Small problems take the decision path. '
            'Large ones take the research path.</p>']
    if not rows:
        body.append('<p class="empty-msg">No problems logged yet.</p>')
    else:
        body.append('<table cellpadding="8" cellspacing="0" '
                    'style="border-collapse:collapse;width:100%">')
        body.append('<tr style="text-align:left;border-bottom:2px solid #ddd">'
                    '<th>#</th><th>Problem</th><th>Domain</th><th>Path</th>'
                    '<th>Status</th><th>Outcome</th></tr>')
        for r in rows:
            pid, title, domain, path, status, step, outcome = (
                r['id'], r['title'], r['domain'], r['path'],
                r['status'], r['current_step'], r['outcome'])
            color = '#2d6cdf' if path == 'decision' else '#7a4bd0'
            badge = ('<span style="background:' + color + ';color:#fff;padding:2px 8px;'
                     'border-radius:10px;font-size:12px">' + _rnd_esc(path) + '</span>')
            body.append('<tr style="border-bottom:1px solid #eee">'
                        '<td>' + str(pid) + '</td>'
                        '<td><a href="/rnd/' + str(pid) + '">' + _rnd_esc(title) + '</a></td>'
                        '<td>' + _rnd_esc(domain) + '</td>'
                        '<td>' + badge + '</td>'
                        '<td>' + _rnd_esc(status) + ' (step ' + str(step) + ')</td>'
                        '<td>' + _rnd_esc(outcome or '-') + '</td></tr>')
        body.append('</table>')

    _pf_dom = pf.get("domain", "")
    opts = ''.join('<option value="' + d + '"' + (' selected' if d == _pf_dom else '') + '>' + d + '</option>' for d in _RND_DOMAINS)
    body.append('<h2 style="margin-top:32px">Log a new problem</h2>')
    if pf.get("notice"):
        body.append('<p style="background:#eef4ff;border:1px solid #cdddff;'
                    'padding:10px;border-radius:6px;max-width:640px">'
                    + _rnd_esc(pf.get("notice", "")) + '</p>')
    body.append('<form method="POST" action="/rnd/new" style="max-width:640px">')
    body.append('<p><input name="title" placeholder="Problem in one line" '
                'value="' + _rnd_esc(pf.get("title", "")) + '" '
                'style="width:100%;padding:8px" required></p>')
    body.append('<p style="color:#666;margin:6px 0 0">The problem is the gap: '
                '<b>what is</b> vs <b>what should be</b>.</p>')
    body.append('<p><textarea name="what_is" rows="2" style="width:100%;padding:8px" '
                'placeholder="What is &mdash; the reality right now">'
                + _rnd_esc(pf.get("what_is", "")) + '</textarea></p>')
    body.append('<p><textarea name="what_should_be" rows="2" style="width:100%;padding:8px" '
                'placeholder="What should be &mdash; where it should be">'
                + _rnd_esc(pf.get("what_should_be", "")) + '</textarea></p>')
    body.append('<p style="color:#666;margin:14px 0 0"><b>Worked-out analysis</b> <span style="color:#999">(optional &mdash; the problem, the alternatives, and the recommended step)</span></p>')
    body.append('<p><textarea name="analysis" rows="8" style="width:100%;padding:8px" placeholder="Type your analysis here, or leave it for the Work it out button to draft.">' + _rnd_esc(pf.get("analysis", "")) + '</textarea></p>')
    body.append('<p>Domain: <select name="domain">' + opts + '</select></p>')
    body.append('<fieldset style="border:1px solid #ddd;padding:12px">'
                '<legend><b>How big is this?</b></legend>')
    _pf_size = pf.get("size", "small")
    body.append('<label style="display:block;margin:4px 0">'
                '<input type="radio" name="size" value="small"'
                + (' checked' if _pf_size != "big" else '') + '> '
                'Small &mdash; a quick decision (decision path)</label>')
    body.append('<label style="display:block;margin:4px 0">'
                '<input type="radio" name="size" value="big"'
                + (' checked' if _pf_size == "big" else '') + '> '
                'Big &mdash; needs research (research path)</label>')
    body.append('</fieldset>')
    body.append('<p><label>Number to watch (the one number that tells you it got better)<br>'
                '<input name="metric" placeholder="e.g. new customers per month" '
                'value="' + _rnd_esc(pf.get("metric", "")) + '" style="width:100%;padding:8px"></label></p>')
    body.append('<p><label>Where it is today (a number)<br>'
                '<input name="baseline" placeholder="e.g. 0" '
                'value="' + _rnd_esc(pf.get("baseline", "")) + '" style="width:100%;padding:8px"></label></p>')
    body.append('<p><label>Where I think it will go<br>'
                '<input name="predicted" placeholder="e.g. more than 0" '
                'value="' + _rnd_esc(pf.get("predicted", "")) + '" style="width:100%;padding:8px"></label></p>')
    body.append('<p><label>When I will check <input type="date" name="review_date"></label></p>')
    body.append('<p><button type="submit" formaction="/rnd/workout" formnovalidate '
                'class="btn" style="background:#7a4bd0">Work it out</button> '
                '<button type="submit" class="btn">Log problem</button></p></form>')
    body.append('<h2 style="margin-top:36px">Passcode</h2>')
    if request.args.get("changed"):
        body.append('<p style="color:#127a2e"><b>Passcode changed.</b></p>')
    if request.args.get("badnew"):
        body.append('<p style="color:#b00"><b>Passcode cannot be blank.</b></p>')
    body.append('<p style="color:#666">Shared by everyone who uses this area. '
                'Changing it takes effect immediately.</p>')
    body.append('<form method="POST" action="/rnd/setcode" style="max-width:340px">')
    body.append('<p><input name="newcode" placeholder="New passcode" '
                'style="width:100%;padding:8px"></p>')
    body.append('<p><button type="submit" class="btn">Change passcode</button></p></form>')
    return _rnd_style() + _rnd_nav() + ''.join(body)


def _rnd_new():
    if not _rnd_is_admin():
        return _RND_404
    if not _rnd_unlocked():
        return redirect("/rnd")
    _rnd_init()
    f = request.form
    rev = rec = dat = cost = 0
    path = "decision" if (f.get("size") or "small") == "small" else "research"
    steps = (["Identify the problem", "Find alternatives",
              "Hypothesize the solution", "Implement"]
             if path == "decision"
             else ["Define the problem", "Literature review", "Data analysis",
                   "Solve the problem", "Implementation"])
    _what_is = (f.get("what_is") or "").strip()
    _what_should = (f.get("what_should_be") or "").strip()

    try:
        baseline = float(f.get("baseline")) if f.get("baseline") else None
    except ValueError:
        baseline = None

    conn = _rnd_conn()
    cur = conn.cursor()
    _stmt = f.get("statement", "")
    if _what_is or _what_should:
        _stmt = "Now: " + _what_is + "   \u2192   Should be: " + _what_should
    cur.execute("""INSERT INTO rnd_problems
        (title, statement, domain, reversible, recurring, data_on_hand, cost_bounded,
         path, status, current_step, opened_at, predicted, metric, baseline, review_date,
         what_is, what_should_be)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'open',1,%s,%s,%s,%s,%s,%s,%s)""",
        (f.get("title", "").strip(), _stmt, f.get("domain", ""),
         rev, rec, dat, cost, path, _rnd_dt.now(),
         f.get("predicted", ""), f.get("metric", ""), baseline,
         f.get("review_date") or None, _what_is, _what_should))
    pid = cur.lastrowid
    for i, name in enumerate(steps, start=1):
        cur.execute("INSERT INTO rnd_steps (problem_id, step_no, step_name) VALUES (%s,%s,%s)",
                    (pid, i, name))
    conn.commit()
    cur.close()
    conn.close()
    return redirect("/rnd/" + str(pid))


# --- RND_AI: "Work it out" via the Anthropic API (piece 2) -----------------
import json as _rnd_json
import urllib.request as _rnd_urlreq
import urllib.error as _rnd_urlerr

_RND_AI_MODEL = "claude-sonnet-5"   # cheaper: claude-haiku-4-5-20251001  |  deeper: claude-opus-5


def _rnd_ai_workout(what_is, what_should_be, title, domain):
    key = _rnd_os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        return None, "No API key on the server (ANTHROPIC_API_KEY is not set in Render)."
    prompt = (
        "You are advising the owner of a small business. They work a problem as the GAP "
        "between what is and what should be. Give a practical, concrete worked-out analysis.\n\n"
        "Problem title: " + (title or "(none given)") + "\n"
        "Domain: " + (domain or "(none given)") + "\n"
        "WHAT IS (reality now): " + (what_is or "(blank)") + "\n"
        "WHAT SHOULD BE (the goal): " + (what_should_be or "(blank)") + "\n\n"
        "Write plain text with exactly these four numbered headers:\n"
        "1. The problem\n2. Alternatives\n3. Recommended next step\n4. How to implement\n\n"
        "Be specific to this business. Keep it tight, no fluff. Do not use markdown "
        "symbols like # or *; just the numbered headers and short paragraphs or dashes."
    )
    payload = {
        "model": _RND_AI_MODEL,
        "max_tokens": 1500,
        "messages": [{"role": "user", "content": prompt}],
    }
    data = _rnd_json.dumps(payload).encode("utf-8")
    req = _rnd_urlreq.Request(
        "https://api.anthropic.com/v1/messages",
        data=data,
        headers={
            "content-type": "application/json",
            "x-api-key": key,
            "anthropic-version": "2023-06-01",
        },
        method="POST",
    )
    try:
        with _rnd_urlreq.urlopen(req, timeout=60) as resp:
            raw = resp.read().decode("utf-8")
        obj = _rnd_json.loads(raw)
        parts = [b.get("text", "") for b in obj.get("content", []) if b.get("type") == "text"]
        text = "\n".join(p for p in parts if p).strip()
        return (text, None) if text else (None, "The API responded but returned no text.")
    except _rnd_urlerr.HTTPError as e:
        try:
            detail = e.read().decode("utf-8")[:300]
        except Exception:
            detail = ""
        return None, "API error " + str(e.code) + ": " + detail
    except Exception as e:
        return None, "Could not reach the API: " + str(e)


def _rnd_workout():
    if not _rnd_is_admin():
        return _RND_404
    if not _rnd_unlocked():
        return redirect("/rnd")
    f = request.form
    what_is = (f.get("what_is") or "").strip()
    what_should = (f.get("what_should_be") or "").strip()
    title = (f.get("title") or "").strip()
    domain = f.get("domain") or ""
    pf = {
        "title": title, "what_is": what_is, "what_should_be": what_should,
        "domain": domain, "size": f.get("size") or "small",
        "metric": f.get("metric") or "", "baseline": f.get("baseline") or "",
        "predicted": f.get("predicted") or "",
    }
    if not what_is and not what_should:
        pf["notice"] = "Fill in What is and What should be first, then click Work it out."
        return _rnd_list(pf)
    text, err = _rnd_ai_workout(what_is, what_should, title, domain)
    if err:
        pf["notice"] = "Work it out couldn't run: " + err
    else:
        pf["analysis"] = text
        pf["notice"] = "Draft ready below \u2014 review and edit it, then click Log problem to save."
    return _rnd_list(pf)


# --- RND_PROMPTS_V1: generic guiding questions per step --------------------
_RND_PROMPTS = {
    # decision path (small)
    "Identify the problem": [
        "What is the gap -- what IS, minus what SHOULD BE?",
        "Is this urgent, or does it just feel urgent?",
        "What does it cost to leave it alone?",
    ],
    "Find alternatives": [
        "List at least three options, including 'do nothing'.",
        "What is the fast/cheap option and the thorough one?",
        "What has worked on a similar problem before?",
    ],
    "Hypothesize the solution": [
        "Which option do you think closes the gap, and why?",
        "What do you expect to happen if you do it?",
        "What would tell you the guess was wrong?",
    ],
    "Implement": [
        "What are the first three concrete steps, and who does each?",
        "What is the deadline and the budget?",
        "How will you know it is actually done?",
    ],
    # research path (big)
    "Define the problem": [
        "State the gap in one sentence -- what is vs what should be.",
        "Who is affected, and what happens if you do nothing?",
        "What would a good answer let you do that you cannot now?",
    ],
    "Literature review": [
        "What do you already know, and how do you know it?",
        "Who has faced this before -- competitors, past jobs, norms?",
        "What sources or numbers can you pull instead of guessing?",
    ],
    "Data analysis": [
        "What does the data actually say -- not what you hoped?",
        "Does it support or kill your best guess?",
        "What surprised you, and what still does not add up?",
    ],
    "Solve the problem": [
        "Given the data, what is the answer in one sentence?",
        "What is the cost, the risk, and the expected payoff?",
        "What would make you reverse this?",
    ],
    "Implementation": [
        "What are the first three concrete steps, and who does each?",
        "What is the deadline and the budget?",
        "How will you know it worked -- what is the metric?",
    ],
}


def _rnd_prompt_html(step_name):
    qs = _RND_PROMPTS.get(step_name)
    if not qs:
        return ""
    items = "".join("<li>" + _rnd_esc(q) + "</li>" for q in qs)
    return ('<ul style="margin:6px 0 8px 0;padding-left:20px;color:#666;'
            'font-size:13px">' + items + "</ul>")
# --- end RND_PROMPTS_V1 ----------------------------------------------------


def _rnd_gap_html(wi, ws, title):
    e = _rnd_esc

    def _row(sign, label, val, tag):
        return ('<div style="margin:2px 0">'
                '<span style="display:inline-block;width:1.4em;font-weight:bold">' + sign + '</span>'
                '<b>' + label + ':</b> ' + e(val) +
                ' <span style="color:#999">(' + tag + ')</span></div>')

    return ('<div style="font-family:Consolas,Menlo,monospace;background:#f6f6f6;'
            'padding:14px;margin:10px 0;line-height:1.6">'
            + _row('', 'What is', wi, 'minuend')
            + _row('&minus;', 'What should be', ws, 'subtrahend')
            + '<hr style="border:none;border-top:2px solid #333;margin:6px 0">'
            + _row('=', 'The problem', title, 'difference')
            + '</div>')


def _rnd_detail(pid):
    if not _rnd_is_admin():
        return _RND_404
    if not _rnd_unlocked():
        return redirect("/rnd")
    _rnd_init()
    conn = _rnd_conn()
    cur = conn.cursor()
    cur.execute("""SELECT id,title,statement,domain,path,status,current_step,
                          predicted,metric,baseline,review_date,actual,outcome,lesson,
                          what_is,what_should_be
                   FROM rnd_problems WHERE id=%s""", (pid,))
    p = cur.fetchone()
    if not p:
        cur.close()
        conn.close()
        return _RND_404
    cur.execute("""SELECT step_no, step_name, content, completed
                   FROM rnd_steps WHERE problem_id=%s ORDER BY step_no""", (pid,))
    steps = cur.fetchall()
    cur.close()
    conn.close()

    kind = ("Decision path &mdash; small problem" if p['path'] == "decision"
            else "Research path &mdash; large problem")
    b = ['<p><a href="/rnd">&larr; All problems</a></p>',
         '<h1>' + _rnd_esc(p['title']) + '</h1>',
         '<p><b>' + kind + '</b> &nbsp;|&nbsp; ' + _rnd_esc(p['domain']) +
         ' &nbsp;|&nbsp; ' + _rnd_esc(p['status']) + '</p>']
    if p.get('what_is') or p.get('what_should_be'):
        b.append(_rnd_gap_html(p['what_is'], p['what_should_be'], p['title']))
    elif p['statement']:
        b.append('<p style="background:#f6f6f6;padding:12px">' + _rnd_esc(p['statement']) + '</p>')
    if p['metric']:
        b.append('<p><b>Watching:</b> ' + _rnd_esc(p['metric']) + ' &nbsp; today: ' +
                 _rnd_esc(p['baseline']) + ' &nbsp; check on ' + _rnd_esc(p['review_date']) + '</p>')
    if p['predicted']:
        b.append('<p><b>Expected:</b> ' + _rnd_esc(p['predicted']) + '</p>')

    b.append('<p><a class="btn" href="/rnd/' + str(pid) + '/report" target="_blank">View / print report</a></p>')
    b.append('<h2>Steps</h2>')
    for s in steps:
        no, name, content, done = (s['step_no'], s['step_name'],
                                   s['content'], s['completed'])
        bg = '#f0fbf2' if done else '#fff'
        b.append('<div style="border:1px solid #ddd;background:' + bg +
                 ';padding:12px;margin:10px 0">')
        b.append('<b>' + str(no) + '. ' + ('&#10004; ' if done else '') +
                 _rnd_esc(name) + '</b>')
        b.append(_rnd_prompt_html(name))
        b.append('<form method="POST" action="/rnd/' + str(pid) + '/step">')
        b.append('<input type="hidden" name="step_no" value="' + str(no) + '">')
        b.append('<textarea name="content" rows="3" style="width:100%;padding:8px">' +
                 _rnd_esc(content) + '</textarea>')
        b.append('<label style="display:inline-block;margin:6px 12px 0 0">'
                 '<input type="checkbox" name="completed" value="1"' +
                 (' checked' if done else '') + '> complete</label>')
        b.append('<button type="submit" class="btn">Save</button></form></div>')

    b.append('<h2>Outcome</h2>')
    if p['outcome']:
        b.append('<p><b>' + _rnd_esc(p['outcome']) + '</b> &mdash; actual ' + _rnd_esc(p['actual']) + '</p>')
        b.append('<p>' + _rnd_esc(p['lesson']) + '</p>')
    else:
        b.append('<form method="POST" action="/rnd/' + str(pid) + '/close" '
                 'style="max-width:640px">')
        b.append('<p><input name="actual" placeholder="Actual value of the metric" '
                 'style="width:100%;padding:8px"></p>')
        b.append('<p><select name="outcome">'
                 '<option value="worked">worked</option>'
                 '<option value="failed">failed</option>'
                 '<option value="inconclusive">inconclusive</option></select></p>')
        b.append('<p><textarea name="lesson" rows="3" style="width:100%;padding:8px" '
                 'placeholder="What I learned"></textarea></p>')
        b.append('<p><button type="submit" class="btn">Close problem</button></p></form>')
    return _rnd_style() + _rnd_nav() + ''.join(b)


def _rnd_step(pid):
    if not _rnd_is_admin():
        return _RND_404
    if not _rnd_unlocked():
        return redirect("/rnd")
    _rnd_init()
    f = request.form
    done = 1 if f.get("completed") else 0
    try:
        no = int(f.get("step_no", 1))
    except ValueError:
        no = 1
    conn = _rnd_conn()
    cur = conn.cursor()
    cur.execute("""UPDATE rnd_steps SET content=%s, completed=%s, completed_at=%s
                   WHERE problem_id=%s AND step_no=%s""",
                (f.get("content", ""), done, _rnd_dt.now() if done else None, pid, no))
    cur.execute("""SELECT COALESCE(MIN(step_no), 0) FROM rnd_steps
                   WHERE problem_id=%s AND completed=0""", (pid,))
    row = cur.fetchone()
    _minv = list(row.values())[0] if row else None
    nxt = _minv if _minv else no
    cur.execute("UPDATE rnd_problems SET current_step=%s, status='active' WHERE id=%s",
                (nxt, pid))
    conn.commit()
    cur.close()
    conn.close()
    return redirect("/rnd/" + str(pid))


def _rnd_close(pid):
    if not _rnd_is_admin():
        return _RND_404
    if not _rnd_unlocked():
        return redirect("/rnd")
    _rnd_init()
    f = request.form
    try:
        actual = float(f.get("actual")) if f.get("actual") else None
    except ValueError:
        actual = None
    conn = _rnd_conn()
    cur = conn.cursor()
    cur.execute("""UPDATE rnd_problems SET actual=%s, outcome=%s, lesson=%s,
                          status='closed', closed_at=%s WHERE id=%s""",
                (actual, f.get("outcome", ""), f.get("lesson", ""), _rnd_dt.now(), pid))
    conn.commit()
    cur.close()
    conn.close()
    return redirect("/rnd/" + str(pid))


# --- nav injection: wrap admin_nav instead of editing its internals -----------
if callable(globals().get("admin_nav")):
    _rnd_prev_admin_nav = admin_nav

    def admin_nav(*a, **kw):
        try:
            out = _rnd_prev_admin_nav(*a, **kw)
        except Exception:
            raise
        try:
            if not session.get("logged_in"):
                return out
            if 'href="/rnd"' in out:
                return out
            link = ('<a href="/rnd" style="padding:0 10px">'
                    '<svg width="17" height="13" viewBox="0 0 16 12" '
                    'style="vertical-align:middle">'
                    '<polygon points="7,1 9,1 9,3 10.5,3 10.5,5 12,5 12,7 '
                    '13.5,7 13.5,9 15,9 15,11 1,11 1,9 2.5,9 2.5,7 4,7 '
                    '4,5 5.5,5 5.5,3 7,3" fill="currentColor"/>'
                    '</svg></a>')
            if "</nav>" in out:
                return out.replace("</nav>", link + "</nav>", 1)
            return out + link
        except Exception:
            return out


def _rnd_report(pid):
    if not _rnd_is_admin():
        return _RND_404
    if not _rnd_unlocked():
        return redirect("/rnd")
    _rnd_init()
    conn = _rnd_conn()
    cur = conn.cursor()
    cur.execute("""SELECT id,title,statement,domain,path,status,
                          predicted,metric,baseline,review_date,actual,outcome,lesson,
                          what_is,what_should_be,opened_at,closed_at
                   FROM rnd_problems WHERE id=%s""", (pid,))
    p = cur.fetchone()
    if not p:
        cur.close()
        conn.close()
        return _RND_404
    cur.execute("""SELECT step_no, step_name, content, completed
                   FROM rnd_steps WHERE problem_id=%s ORDER BY step_no""", (pid,))
    steps = cur.fetchall()
    cur.close()
    conn.close()

    e = _rnd_esc
    kind = ("Decision path (small problem)" if p['path'] == "decision"
            else "Research path (large problem)")
    r = ['<div style="max-width:760px;margin:0 auto;font-family:Georgia,serif;line-height:1.55">']
    r.append('<p class="noprint"><a href="/rnd/' + str(pid) + '">&larr; Back</a>'
             ' &nbsp;&nbsp; <a href="#" onclick="window.print();return false">Print / Save PDF</a></p>')
    r.append('<h1 style="margin-bottom:2px">' + e(p['title']) + '</h1>')
    r.append('<p style="color:#666;margin-top:0">' + kind + ' &nbsp;|&nbsp; ' +
             e(p['domain']) + ' &nbsp;|&nbsp; ' + e(p['status']) + '</p>')
    if p['opened_at'] or p['closed_at']:
        r.append('<p style="color:#888;font-size:14px">Opened ' + e(p['opened_at']) +
                 (' &nbsp; Closed ' + e(p['closed_at']) if p['closed_at'] else '') + '</p>')
    r.append('<hr>')

    r.append('<h3>The problem (the gap)</h3>')
    if p['what_is'] or p['what_should_be']:
        r.append(_rnd_gap_html(p['what_is'], p['what_should_be'], p['title']))
    elif p['statement']:
        r.append('<p>' + e(p['statement']) + '</p>')

    if p['metric'] or p['predicted']:
        r.append('<h3>What we were watching</h3>')
        if p['metric']:
            r.append('<p><b>Number watched:</b> ' + e(p['metric']) + ' &nbsp; today: ' +
                     e(p['baseline']) + ' &nbsp; check on ' + e(p['review_date']) + '</p>')
        if p['predicted']:
            r.append('<p><b>Expected:</b> ' + e(p['predicted']) + '</p>')

    r.append('<h3>How it was worked</h3>')
    for s in steps:
        mark = '&#10004; ' if s['completed'] else ''
        note = (e(s['content']).replace(chr(10), '<br>') if s['content']
                else '<i style="color:#999">(no notes)</i>')
        r.append('<p style="margin:12px 0"><b>' + str(s['step_no']) + '. ' + mark +
                 e(s['step_name']) + '</b><br>' + note + '</p>')

    r.append('<h3>Outcome</h3>')
    if p['outcome']:
        r.append('<p><b>Result:</b> ' + e(p['outcome']) +
                 (' &nbsp; actual ' + e(p['actual']) if p['actual'] is not None else '') + '</p>')
        if p['predicted'] and p['actual'] is not None:
            r.append('<p><b>Predicted vs actual:</b> ' + e(p['predicted']) +
                     ' &rarr; ' + e(p['actual']) + '</p>')
        if p['lesson']:
            r.append('<p><b>Lesson:</b> ' + e(p['lesson']) + '</p>')
    else:
        r.append('<p><i>Still open &mdash; no outcome recorded yet.</i></p>')

    r.append('</div>')
    r.append('<style>@media print{.noprint{display:none}}</style>')
    return _rnd_style() + ''.join(r)


for _rnd_rule, _rnd_ep, _rnd_fn, _rnd_m in [
    ("/rnd", "rnd_list", _rnd_list, ["GET"]),
    ("/rnd/unlock", "rnd_unlock", _rnd_unlock, ["POST"]),
    ("/rnd/setcode", "rnd_setcode", _rnd_setcode, ["POST"]),
    ("/rnd/new", "rnd_new", _rnd_new, ["POST"]),
    ("/rnd/workout", "rnd_workout", _rnd_workout, ["POST"]),
    ("/rnd/<int:pid>", "rnd_detail", _rnd_detail, ["GET"]),
    ("/rnd/<int:pid>/step", "rnd_step", _rnd_step, ["POST"]),
    ("/rnd/<int:pid>/close", "rnd_close", _rnd_close, ["POST"]),
    ("/rnd/<int:pid>/report", "rnd_report", _rnd_report, ["GET"]),
]:
    if not any(str(r.rule) == _rnd_rule for r in app.url_map.iter_rules()):
        app.add_url_rule(_rnd_rule, _rnd_ep, _rnd_fn, methods=_rnd_m)
# ------------------------------------------------------- end RND_MODULE_V1









# --- ADD_SNAPCHAT_X_V1: /sc and /x source-tagged short links ---------------
def _snapx_make(_src):
    def _r():
        return redirect('/quote?utm_source=' + _src)
    return _r

for _snapx_slug, _snapx_src in (('sc', 'snapchat'), ('x', 'x')):
    _snapx_ep = 'snapx_' + _snapx_slug
    if not any(str(_r.rule) == '/' + _snapx_slug for _r in app.url_map.iter_rules()):
        app.add_url_rule('/' + _snapx_slug, _snapx_ep, _snapx_make(_snapx_src))
# --- end ADD_SNAPCHAT_X_V1 -------------------------------------------------



# ---------------------------------------------------------------------------
# CALENDAR_V1 -- manual unified calendar for interviews + jobs
# ---------------------------------------------------------------------------
import calendar as _calv_cal
import html as _calv_html
from datetime import date as _calv_date, datetime as _calv_dt

_CALV_READY = {"done": False}


def _calv_conn():
    return get_db()


def _calv_style():
    return globals().get("STYLE", "")


def _calv_nav():
    fn = globals().get("admin_nav")
    try:
        return fn() if callable(fn) else ""
    except Exception:
        return ""


def _calv_esc(v):
    return _calv_html.escape("" if v is None else str(v))


def _calv_init():
    if _CALV_READY["done"]:
        return
    conn = _calv_conn()
    cur = conn.cursor()
    cur.execute("""CREATE TABLE IF NOT EXISTS calendar_events (
        id INT AUTO_INCREMENT PRIMARY KEY,
        kind VARCHAR(20),
        title VARCHAR(255),
        event_date DATE,
        event_time VARCHAR(20),
        notes TEXT,
        created_at DATETIME
    )""")
    conn.commit()
    cur.close()
    conn.close()
    _CALV_READY["done"] = True


def _calv_guard():
    return bool(session.get("logged_in"))


def _calv_month_events(year, month):
    _calv_init()
    conn = _calv_conn()
    cur = conn.cursor()
    cur.execute("""SELECT id, kind, title, event_date, event_time, notes
                   FROM calendar_events
                   WHERE YEAR(event_date)=%s AND MONTH(event_date)=%s
                   ORDER BY event_date, event_time""", (year, month))
    rows = cur.fetchall()
    cur.close()
    conn.close()
    by_day = {}
    for r in rows:
        d = r["event_date"]
        try:
            day = d.day
        except AttributeError:
            # string date YYYY-MM-DD
            day = int(str(d)[8:10])
        by_day.setdefault(day, []).append(r)
    return by_day


def _calv_calendar():
    if not _calv_guard():
        return redirect("/login")
    today = _calv_date.today()
    try:
        year = int(request.args.get("y", today.year))
        month = int(request.args.get("m", today.month))
    except (TypeError, ValueError):
        year, month = today.year, today.month
    if month < 1:
        month, year = 12, year - 1
    if month > 12:
        month, year = 1, year + 1

    by_day = _calv_month_events(year, month)
    cal = _calv_cal.Calendar(firstweekday=6)  # Sunday first
    weeks = cal.monthdayscalendar(year, month)
    month_name = _calv_cal.month_name[month]

    prev_m, prev_y = (month - 1, year) if month > 1 else (12, year - 1)
    next_m, next_y = (month + 1, year) if month < 12 else (1, year + 1)

    b = [_calv_style(), _calv_nav()]
    b.append('<h1>Calendar</h1>')
    b.append('<div style="margin-bottom:12px">'
             '<a class="btn" href="/calendar?y=%d&m=%d">&larr; Prev</a> '
             '<b style="margin:0 14px;font-size:18px">%s %d</b> '
             '<a class="btn" href="/calendar?y=%d&m=%d">Next &rarr;</a> '
             '<a class="btn" href="/calendar" style="margin-left:14px">Today</a>'
             '</div>' % (prev_y, prev_m, month_name, year, next_y, next_m))

    # add-event form
    b.append('<form method="POST" action="/calendar/add" '
             'style="margin-bottom:16px;padding:12px;border:1px solid #ddd;'
             'max-width:720px">')
    b.append('<b>Add event</b><br>')
    b.append('<select name="kind" style="padding:6px;margin:6px 6px 6px 0">'
             '<option value="interview">Interview</option>'
             '<option value="job">Job</option></select>')
    b.append('<input name="title" placeholder="Title" required '
             'style="padding:6px;margin:6px 6px 6px 0">')
    b.append('<input type="date" name="event_date" required '
             'style="padding:6px;margin:6px 6px 6px 0" value="%d-%02d-01">' % (year, month))
    b.append('<input type="time" name="event_time" '
             'style="padding:6px;margin:6px 6px 6px 0">')
    b.append('<input name="notes" placeholder="Notes" '
             'style="padding:6px;margin:6px 6px 6px 0;width:200px">')
    b.append('<button type="submit" class="btn">Add</button>')
    b.append('</form>')

    # legend
    b.append('<p style="font-size:13px">'
             '<span style="background:#2d6cdf;color:#fff;padding:2px 8px;'
             'border-radius:4px">Interview</span> &nbsp; '
             '<span style="background:#27ae60;color:#fff;padding:2px 8px;'
             'border-radius:4px">Job</span></p>')

    # grid
    b.append('<table style="width:100%;border-collapse:collapse;table-layout:fixed">')
    b.append('<tr>' + "".join(
        '<th style="border:1px solid #ddd;padding:6px;background:#f4f4f4">' + d + '</th>'
        for d in ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]) + '</tr>')
    for week in weeks:
        b.append('<tr>')
        for day in week:
            if day == 0:
                b.append('<td style="border:1px solid #eee;height:96px;'
                         'background:#fafafa;vertical-align:top"></td>')
                continue
            is_today = (day == today.day and month == today.month and year == today.year)
            daybg = "#fffbe6" if is_today else "#fff"
            cell = ['<td style="border:1px solid #ddd;height:96px;vertical-align:top;'
                    'background:%s;padding:3px;font-size:12px">' % daybg]
            cell.append('<div style="color:#888;font-weight:bold">%d</div>' % day)
            for ev in by_day.get(day, []):
                color = "#2d6cdf" if ev["kind"] == "interview" else "#27ae60"
                t = (_calv_esc(ev["event_time"]) + " ") if ev["event_time"] else ""
                cell.append(
                    '<a href="/calendar/edit/%d" '
                    'style="display:block;background:%s;color:#fff;'
                    'border-radius:3px;padding:1px 4px;margin:2px 0;'
                    'text-decoration:none;overflow:hidden;white-space:nowrap;'
                    'text-overflow:ellipsis" title="%s">%s%s</a>' % (
                        ev["id"], color,
                        _calv_esc((ev["title"] or "") + " " + (ev["notes"] or "")),
                        t, _calv_esc(ev["title"])))
            cell.append('</td>')
            b.append("".join(cell))
        b.append('</tr>')
    b.append('</table>')
    return "".join(b)


def _calv_add():
    if not _calv_guard():
        return redirect("/login")
    _calv_init()
    f = request.form
    conn = _calv_conn()
    cur = conn.cursor()
    cur.execute("""INSERT INTO calendar_events
        (kind, title, event_date, event_time, notes, created_at)
        VALUES (%s,%s,%s,%s,%s,%s)""",
        (f.get("kind", "job"), f.get("title", "").strip(),
         f.get("event_date") or None, f.get("event_time") or "",
         f.get("notes", ""), _calv_dt.now()))
    conn.commit()
    cur.close()
    conn.close()
    ed = f.get("event_date") or ""
    q = ""
    if len(ed) >= 7:
        q = "?y=%s&m=%s" % (ed[0:4], int(ed[5:7]))
    return redirect("/calendar" + q)


def _calv_edit(eid):
    if not _calv_guard():
        return redirect("/login")
    _calv_init()
    conn = _calv_conn()
    cur = conn.cursor()
    if request.method == "POST":
        f = request.form
        cur.execute("""UPDATE calendar_events
            SET kind=%s, title=%s, event_date=%s, event_time=%s, notes=%s
            WHERE id=%s""",
            (f.get("kind", "job"), f.get("title", "").strip(),
             f.get("event_date") or None, f.get("event_time") or "",
             f.get("notes", ""), eid))
        conn.commit()
        cur.close()
        conn.close()
        ed = request.form.get("event_date") or ""
        q = ""
        if len(ed) >= 7:
            q = "?y=%s&m=%s" % (ed[0:4], int(ed[5:7]))
        return redirect("/calendar" + q)
    cur.execute("""SELECT id, kind, title, event_date, event_time, notes
                   FROM calendar_events WHERE id=%s""", (eid,))
    ev = cur.fetchone()
    cur.close()
    conn.close()
    if not ev:
        return redirect("/calendar")
    ed = ev["event_date"]
    try:
        ed = ed.strftime("%Y-%m-%d")
    except AttributeError:
        ed = str(ed)[:10]
    b = [_calv_style(), _calv_nav(), '<h1>Edit event</h1>']
    b.append('<form method="POST" action="/calendar/edit/%d" style="max-width:420px">' % eid)
    sel_i = " selected" if ev["kind"] == "interview" else ""
    sel_j = " selected" if ev["kind"] == "job" else ""
    b.append('<p><select name="kind" style="padding:6px">'
             '<option value="interview"%s>Interview</option>'
             '<option value="job"%s>Job</option></select></p>' % (sel_i, sel_j))
    b.append('<p><input name="title" value="%s" style="width:100%%;padding:6px" required></p>'
             % _calv_esc(ev["title"]))
    b.append('<p><input type="date" name="event_date" value="%s" style="padding:6px"></p>' % ed)
    b.append('<p><input type="time" name="event_time" value="%s" style="padding:6px"></p>'
             % _calv_esc(ev["event_time"]))
    b.append('<p><textarea name="notes" style="width:100%%;padding:6px" rows="3">%s</textarea></p>'
             % _calv_esc(ev["notes"]))
    b.append('<p><button type="submit" class="btn">Save</button> '
             '<a class="btn" href="/calendar">Cancel</a></p>')
    b.append('</form>')
    b.append('<form method="POST" action="/calendar/delete/%d" '
             'onsubmit="return confirm(\'Delete this event?\')">' % eid)
    b.append('<button type="submit" class="btn" style="background:#c0392b">'
             'Delete</button></form>')
    return "".join(b)


def _calv_delete(eid):
    if not _calv_guard():
        return redirect("/login")
    _calv_init()
    conn = _calv_conn()
    cur = conn.cursor()
    cur.execute("DELETE FROM calendar_events WHERE id=%s", (eid,))
    conn.commit()
    cur.close()
    conn.close()
    return redirect("/calendar")


for _calv_rule, _calv_ep, _calv_fn, _calv_m in [
    ("/calendar", "calv_calendar", _calv_calendar, ["GET"]),
    ("/calendar/add", "calv_add", _calv_add, ["POST"]),
    ("/calendar/edit/<int:eid>", "calv_edit", _calv_edit, ["GET", "POST"]),
    ("/calendar/delete/<int:eid>", "calv_delete", _calv_delete, ["POST"]),
]:
    if not any(str(_r.rule) == _calv_rule for _r in app.url_map.iter_rules()):
        app.add_url_rule(_calv_rule, _calv_ep, _calv_fn, methods=_calv_m)
# ------------------------------------------------------- end CALENDAR_V1



# ---------------------------------------------------------------------------
# IV_TO_CAL_V1 -- mirror a saved interview date onto the Imhotep calendar
# ---------------------------------------------------------------------------
def _iv_cal_sync(candidate_id, name, date_str):
    """Create/update a blue 'Interview: <name>' event for this candidate.
    No-op if date_str is falsy. Matched by [iv:<id>] tag in notes so re-saving
    updates instead of duplicating."""
    if not date_str:
        return
    try:
        conn = get_db()
        cur = conn.cursor()
        cur.execute("""CREATE TABLE IF NOT EXISTS calendar_events (
            id INT AUTO_INCREMENT PRIMARY KEY,
            kind VARCHAR(20),
            title VARCHAR(255),
            event_date DATE,
            event_time VARCHAR(20),
            notes TEXT,
            created_at DATETIME
        )""")
        tag = "[iv:" + str(candidate_id) + "]"
        title = "Interview: " + (name or ("Candidate " + str(candidate_id)))
        cur.execute("SELECT id FROM calendar_events WHERE notes LIKE %s LIMIT 1",
                    ("%" + tag + "%",))
        row = cur.fetchone()
        if row:
            try:
                _eid = row["id"]
            except Exception:
                _eid = list(row.values())[0]
            cur.execute("""UPDATE calendar_events
                SET title=%s, event_date=%s WHERE id=%s""",
                (title, date_str, _eid))
        else:
            import datetime as _iv_dt
            cur.execute("""INSERT INTO calendar_events
                (kind, title, event_date, event_time, notes, created_at)
                VALUES ('interview', %s, %s, '', %s, %s)""",
                (title, date_str, tag, _iv_dt.datetime.now()))
        conn.commit()
        cur.close()
        conn.close()
    except Exception:
        # never let a calendar hiccup break saving the interview
        pass
# ------------------------------------------------------- end IV_TO_CAL_V1




# === RESET_ANALYTICS_V1 (temporary admin decode+reset tool -- remove after use) ===
from flask import session as _ra_session, request as _ra_request, Response as _ra_Response

def _ra_val(row, key, idx):
    # App uses pymysql DictCursor (rows are dicts keyed by column name); stay
    # defensive so this also works if a plain-tuple cursor is ever used.
    if isinstance(row, dict):
        return row.get(key)
    try:
        return row[idx]
    except Exception:
        return None

def _reset_analytics_view():
    # 404 (not 403) for non-admins so the route's existence never leaks.
    if not _ra_session.get('logged_in'):
        return _ra_Response('Not found', status=404)

    db = get_db()
    cur = db.cursor()

    if _ra_request.method == 'POST' and _ra_request.form.get('confirm') == 'WIPE':
        results = []
        for _tbl in ('quote_events', 'leads', 'page_counters'):
            try:
                cur.execute('DELETE FROM ' + _tbl)
                results.append((_tbl, cur.rowcount))
            except Exception as _e:
                results.append((_tbl, 'ERROR: ' + str(_e)))
        db.commit()
        _rows = ''.join('<li><b>%s</b>: %s rows deleted</li>' % (t, n) for t, n in results)
        return ('<h2>Reset complete</h2><ul>%s</ul>'
                '<p><a href="/dashboard">Back to dashboard</a></p>') % _rows

    # ---- GET: read-only decode report ----
    cols = []
    schema_html = ''
    try:
        cur.execute('DESCRIBE quote_events')
        for r in cur.fetchall():
            f = _ra_val(r, 'Field', 0); t = _ra_val(r, 'Type', 1)
            cols.append(f)
            schema_html += '<li>%s <span style="color:#888">%s</span></li>' % (f, t)
    except Exception as _e:
        schema_html = '<li>ERROR reading schema: %s</li>' % _e

    breakdown_html = ''
    try:
        cur.execute("SELECT source AS s, COUNT(*) AS n FROM quote_events "
                    "GROUP BY source ORDER BY n DESC")
        for r in cur.fetchall():
            breakdown_html += '<tr><td>%s</td><td>%s</td></tr>' % (
                _ra_val(r, 's', 0), _ra_val(r, 'n', 1))
    except Exception as _e:
        breakdown_html = '<tr><td colspan="2">ERROR: %s</td></tr>' % _e

    ref_col = None
    for _cand in ('referer', 'referrer', 'http_referer', 'ref',
                  'referrer_url', 'landing', 'landing_page', 'path', 'url', 'page'):
        if _cand in cols:
            ref_col = _cand
            break

    decode_html = ''
    if ref_col:
        try:
            cur.execute("SELECT `%s` AS v, COUNT(*) AS n FROM quote_events "
                        "WHERE source='direct' GROUP BY `%s` ORDER BY n DESC" % (ref_col, ref_col))
            drows = cur.fetchall()
            if drows:
                decode_html = ('<p>Splitting <b>direct</b> by <b>%s</b>:</p>'
                               '<table border="1" cellpadding="4"><tr><th>%s</th><th>count</th></tr>'
                               % (ref_col, ref_col))
                for r in drows:
                    v = _ra_val(r, 'v', 0)
                    v = v if (v not in (None, '')) else '(empty)'
                    decode_html += '<tr><td>%s</td><td>%s</td></tr>' % (v, _ra_val(r, 'n', 1))
                decode_html += '</table>'
            else:
                decode_html = '<p>No direct rows to decode.</p>'
        except Exception as _e:
            decode_html = '<p>ERROR decoding: %s</p>' % _e
    else:
        try:
            cur.execute("SELECT * FROM quote_events WHERE source='direct' LIMIT 25")
            sample = cur.fetchall()
            if sample and isinstance(sample[0], dict):
                heads = list(sample[0].keys())
                decode_html = ('<p><b>No referrer/landing column exists</b>, so the '
                               '&quot;direct&quot; rows cannot be split retroactively -- they '
                               'only recorded the source word. Raw sample (up to 25) of what '
                               'WAS stored per direct row:</p>'
                               '<table border="1" cellpadding="4"><tr>'
                               + ''.join('<th>%s</th>' % h for h in heads) + '</tr>')
                for r in sample:
                    decode_html += '<tr>' + ''.join('<td>%s</td>' % r.get(h) for h in heads) + '</tr>'
                decode_html += '</table>'
            elif sample:
                decode_html = '<p>Direct rows exist but cursor is not dict-based; columns: %s</p>' % ', '.join(cols)
            else:
                decode_html = '<p>No direct rows found.</p>'
        except Exception as _e:
            decode_html = '<p>ERROR sampling: %s</p>' % _e

    return ('<div style="font-family:system-ui,Arial,sans-serif;max-width:44em;margin:1em">'
            '<h2>Quote-events: decode &amp; reset</h2>'
            '<h3>quote_events columns</h3><ul>%s</ul>'
            '<h3>Views by source</h3>'
            '<table border="1" cellpadding="4"><tr><th>source</th><th>views</th></tr>%s</table>'
            '<h3>Decoding &quot;direct&quot;</h3>%s'
            '<hr style="margin:1.5em 0">'
            '<h3 style="color:#b00000">Reset (destructive)</h3>'
            '<p style="color:#b00000">Deletes <b>every</b> row from <b>quote_events</b> '
            '(views + funnel) and <b>leads</b> (all CRM leads). Cannot be undone.</p>'
            '<form method="post"><p>Type <b>WIPE</b> to confirm:</p>'
            '<input name="confirm" autocomplete="off" style="font-size:16px;padding:6px"> '
            '<button type="submit" style="font-size:16px;padding:6px 14px">Delete everything</button>'
            '</form><p><a href="/dashboard">Cancel</a></p></div>') % (
                schema_html, breakdown_html, decode_html)

try:
    app.add_url_rule('/admin/reset-analytics', 'reset_analytics_view',
                     _reset_analytics_view, methods=['GET', 'POST'])
except Exception:
    pass
# === END RESET_ANALYTICS_V1 ===



# --- DOZENS_GROUP_V1: NAME THE GROUP game backend ----------------------
def _dozens_db_init():
    try:
        conn = get_db(); cur = conn.cursor()
        cur.execute("CREATE TABLE IF NOT EXISTS dozens_scores "
                    "(id INT AUTO_INCREMENT PRIMARY KEY, name VARCHAR(80), "
                    " score INT, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)")
        cur.execute("CREATE TABLE IF NOT EXISTS dozens_stats "
                    "(k VARCHAR(40) PRIMARY KEY, v INT)")
        cur.execute("INSERT IGNORE INTO dozens_stats (k, v) VALUES ('games_played', 0)")
        conn.commit()
    except Exception as e:
        print("dozens init:", repr(e))


def _dozens_get_top():
    from flask import jsonify
    top = None; played = 0
    try:
        _dozens_db_init()
        conn = get_db(); cur = conn.cursor()
        cur.execute("SELECT name, score FROM dozens_scores "
                    "ORDER BY score DESC, id ASC LIMIT 1")
        row = cur.fetchone()
        if row:
            top = {"name": row["name"], "score": row["score"]}
        cur.execute("SELECT v FROM dozens_stats WHERE k='games_played'")
        r2 = cur.fetchone()
        if r2:
            played = r2["v"]
    except Exception as e:
        print("dozens top:", repr(e))
    return jsonify({"top": top, "played": played})


# NOTIFY_OWNER_NEW_LEAD_V1 - reusable owner alert for any real-inquiry door
def notify_owner_new_lead(first_name="", last_name="", phone="", email="",
                          source="", city="", notes=""):
    """Email the owner the instant a real inquiry lands, so they call back fast.
    Fires only when there is a phone or email to reach the person.
    Fail-safe: never raises - a mail hiccup must not block the lead from saving."""
    if not (phone or email):
        return False
    import os, smtplib
    from email.mime.text import MIMEText
    api_key     = os.environ.get("RESEND_API_KEY")
    owner_email = os.environ.get("GMAIL_USER") or os.environ.get("OWNER_EMAIL")
    from_addr   = os.environ.get("MAIL_FROM", "quotes@caseyscleaning.net")
    if not api_key or not owner_email:
        return False
    name = (first_name + " " + last_name).strip() or "New lead"
    body = "\n".join(["New lead - call them back ASAP.", "",
        "Name:   " + name,
        "Phone:  " + (phone or "-"),
        "Email:  " + (email or "-"),
        "Source: " + (source or "unknown"),
    ] + (["City:   " + city] if city else [])
      + (["Notes:  " + notes] if notes else []))
    try:
        msg = MIMEText(body)
        msg["Subject"]  = "New lead: " + name + " (" + (source or "web") + ")"
        msg["From"]     = from_addr
        msg["To"]       = owner_email
        msg["Reply-To"] = email or from_addr
        s = smtplib.SMTP("smtp.resend.com", 587, timeout=15)
        s.starttls(); s.login("resend", api_key)
        s.sendmail(from_addr, [owner_email], msg.as_string()); s.quit()
        return True
    except Exception as e:
        print("LEAD ALERT FAILED:", repr(e), flush=True)
        return False

def _dozens_save_lead(name, contact):  # DOZENS_SAVE_LEAD_V2
    # Schema-adaptive for real: reads the leads table's actual columns AND which
    # ones are required (NOT NULL, no default), so the insert can't be rejected
    # for a missing field. Maps the player's name into first_name/last_name.
    conn = get_db(); cur = conn.cursor()
    cur.execute("DESCRIBE leads")
    cols = set(); required = []
    for c in cur.fetchall():
        if isinstance(c, dict):
            field = c.get("Field"); ctype = c.get("Type", "")
            null = c.get("Null"); default = c.get("Default"); extra = c.get("Extra", "")
        else:
            vals = (list(c) + [None] * 6)[:6]
            field, ctype, null, _key, default, extra = vals
        if not field:
            continue
        cols.add(field)
        if null == "NO" and default is None and "auto_increment" not in str(extra or "").lower():
            required.append((field, str(ctype or "")))

    email = ""; phone = ""
    digits = sum(ch.isdigit() for ch in contact)
    if "@" in contact:
        email = contact
    elif digits >= 7:
        phone = contact
    else:
        email = contact  # fallback so the contact is never lost

    full = (name or "").strip() or "Name the Group player"
    first, _, last = full.partition(" ")

    row = {}
    if "name" in cols:       row["name"] = full
    if "first_name" in cols: row["first_name"] = first
    if "last_name" in cols:  row["last_name"] = last
    if "email" in cols:      row["email"] = email
    if "phone" in cols:      row["phone"] = phone
    for sc in ("source", "src", "lead_source"):
        if sc in cols:
            row[sc] = "the-dozens"; break
    if "city" in cols:   row["city"] = ""
    if "status" in cols: row["status"] = "New"
    note = "From Name the Group game. Contact: " + contact
    if "notes" in cols:     row["notes"] = note
    elif "message" in cols: row["message"] = note

    # Fill any REQUIRED column we haven't set, so a NOT NULL field can't reject
    # the whole insert. Numeric types get 0, everything else an empty string.
    for field, ctype in required:
        if field not in row:
            t = ctype.lower()
            row[field] = 0 if any(k in t for k in ("int", "decimal", "float", "double")) else ""

    if not row:
        return
    fields = ", ".join("`" + k + "`" for k in row)
    marks  = ", ".join(["%s"] * len(row))
    cur.execute("INSERT INTO leads (" + fields + ") VALUES (" + marks + ")", list(row.values()))
    conn.commit()

def _dozens_start():
    from flask import request, jsonify
    data = request.get_json(silent=True) or request.form
    name = (data.get("name") or "").strip()[:80]
    needs = str(data.get("needs_cleaning") or "").lower() in ("1", "true", "yes", "y", "on")
    contact = (data.get("contact") or "").strip()[:200]
    try:
        _dozens_db_init()
        conn = get_db(); cur = conn.cursor()
        cur.execute("UPDATE dozens_stats SET v = v + 1 WHERE k='games_played'")
        conn.commit()
    except Exception as e:
        print("dozens start:", repr(e))
    if needs and contact:
        try:
            _dozens_save_lead(name, contact)
            notify_owner_new_lead(first_name=name, email=(contact if "@" in contact else ""), phone=("" if "@" in contact else contact), source="the-dozens")
        except Exception as e:
            print("dozens lead:", repr(e))
    return jsonify({"ok": True})


def _dozens_score():
    from flask import request
    data = request.get_json(silent=True) or request.form
    name = (data.get("name") or "").strip()[:80] or "Anonymous"
    try:
        score = int(data.get("score") or 0)
    except Exception:
        score = 0
    if score < 0:
        score = 0
    try:
        _dozens_db_init()
        if score > 0:
            conn = get_db(); cur = conn.cursor()
            cur.execute("INSERT INTO dozens_scores (name, score) VALUES (%s, %s)",
                        (name, score))
            conn.commit()
    except Exception as e:
        print("dozens score:", repr(e))
    return _dozens_get_top()


def _dozens_register():
    have = set()
    try:
        have = {r.rule for r in app.url_map.iter_rules()}
    except Exception:
        pass
    if "/dozens/top" not in have:
        app.add_url_rule("/dozens/top", "dozens_top", _dozens_get_top, methods=["GET"])
    if "/dozens/start" not in have:
        app.add_url_rule("/dozens/start", "dozens_start", _dozens_start, methods=["POST"])
    if "/dozens/score" not in have:
        app.add_url_rule("/dozens/score", "dozens_score", _dozens_score, methods=["POST"])


_dozens_register()
# --- end DOZENS_GROUP_V1 ----------------------------------------------



# === MARKETING STUDIO (MKT_STUDIO_V1) — added by patch_marketing_studio_piece1.py ===
from flask import session as _mkt_session, abort as _mkt_abort

_MKT_CHANNELS = ["Google Search Ads", "Facebook", "Nextdoor", "Craigslist",
                 "Instagram", "Yelp", "Thumbtack", "X",
                 "Property-manager email", "Review request"]
_MKT_CITIES = ["Las Vegas", "Salt Lake City"]
_MKT_FOCUS  = ["Residential (standard)", "Deep clean", "Move-out / turnover",
               "Airbnb / short-term", "Commercial / office"]

def _mkt_opts(items):
    return "".join("<option>%s</option>" % it for it in items)

def _mkt_page(result_html=""):
    nav = admin_nav()
    return ("""<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Marketing Studio</title>
<style>
 body{font-family:system-ui,Arial,sans-serif;background:#faf7f2;margin:0;color:#222}
 .wrap{max-width:760px;margin:0 auto;padding:20px}
 h1{color:#5C3D2E;margin-bottom:4px}
 .card{background:#fff;border-radius:10px;padding:20px;margin:16px 0;box-shadow:0 1px 3px rgba(0,0,0,.08)}
 label{display:block;font-weight:600;margin:12px 0 4px}
 select,textarea{width:100%;padding:10px;border:1px solid #ccc;border-radius:6px;font-size:15px;box-sizing:border-box}
 textarea{min-height:80px}
 .btn{margin-top:16px;background:#5C3D2E;color:#fff;border:0;border-radius:6px;padding:12px 20px;font-size:16px;cursor:pointer}
 .btn[disabled]{opacity:.5;cursor:not-allowed}
 .muted{color:#888;font-size:13px}
 .result{white-space:pre-wrap;min-height:60px}
</style></head><body>
""" + nav + """
<div class="wrap">
 <h1>Marketing Studio</h1>
 <p class="muted">Generate ready-to-post content to get Casey&#39;s in front of customers, by channel.</p>
 <form class="card" method="post" action="/marketing/generate">
  <label>Channel</label>
  <select name="channel">""" + _mkt_opts(_MKT_CHANNELS) + """</select>
  <label>City</label>
  <select name="city">""" + _mkt_opts(_MKT_CITIES) + """</select>
  <label>Service focus</label>
  <select name="focus">""" + _mkt_opts(_MKT_FOCUS) + """</select>
  <label>Angle or notes <span class="muted">(optional)</span></label>
  <textarea name="angle" placeholder="e.g. veteran-owned, background-checked, recurring-plan savings"></textarea>
  <button class="btn" type="submit">Generate copy</button>
 </form>
 <div class="card">
  <label>Result</label>
  <div class="result muted">""" + (result_html or "Your generated copy will appear here.") + """</div>
 </div>
</div></body></html>""")

def _mkt_studio():
    if not _mkt_session.get("logged_in"):
        _mkt_abort(404)
    return _mkt_page()

app.add_url_rule("/marketing", "marketing", _mkt_studio)

from flask import request as _mkt_request

def _mkt_esc(s):
    return str(s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

def _mkt_ai_generate(channel, city, focus, angle):
    key = _rnd_os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        return None, "No API key on the server (ANTHROPIC_API_KEY is not set in Render)."
    prompt = (
        "You are a marketing copywriter for Casey's Cleaning Company, a house-cleaning business. "
        "Write ready-to-post marketing copy for the channel below.\n\n"
        "Business facts to weave in naturally (do not list them robotically):\n"
        "- Veteran-owned, bonded and insured, background-checked crew\n"
        "- Serving " + (city or "the local area") + "\n"
        "- New customers get $25 off their first clean\n"
        "- Free 60-second online quote at caseyscleaning.net\n\n"
        "Channel: " + (channel or "general") + "\n"
        "Service focus: " + (focus or "general cleaning") + "\n"
        "Extra angle or notes from the owner: " + (angle or "(none)") + "\n\n"
        "Match the format and length that performs on that channel:\n"
        "- Google Search Ads: give 3 headlines (max 30 characters each) and 2 descriptions (max 90 characters each), labeled.\n"
        "- Facebook or Instagram: a short engaging post with 1-2 emojis; for Instagram add a few relevant hashtags.\n"
        "- Nextdoor: a warm, neighborly post, no hard selling.\n"
        "- Craigslist: a clear title line plus a short body.\n"
        "- Otherwise: a concise, compelling post.\n\n"
        "Write only the finished copy, ready to paste. Plain text, no markdown symbols like # or *."
    )
    payload = {"model": _RND_AI_MODEL, "max_tokens": 900,
               "messages": [{"role": "user", "content": prompt}]}
    data = _rnd_json.dumps(payload).encode("utf-8")
    req = _rnd_urlreq.Request(
        "https://api.anthropic.com/v1/messages", data=data,
        headers={"content-type": "application/json", "x-api-key": key,
                 "anthropic-version": "2023-06-01"}, method="POST")
    try:
        with _rnd_urlreq.urlopen(req, timeout=60) as resp:
            raw = resp.read().decode("utf-8")
        obj = _rnd_json.loads(raw)
        parts = [b.get("text", "") for b in obj.get("content", []) if b.get("type") == "text"]
        text = "\n".join(p for p in parts if p).strip()
        return (text, None) if text else (None, "The API responded but returned no text.")
    except _rnd_urlerr.HTTPError as e:
        try:
            detail = e.read().decode("utf-8")[:300]
        except Exception:
            detail = ""
        return None, "API error " + str(e.code) + ": " + detail
    except Exception as e:
        return None, "Could not reach the API: " + str(e)

def _mkt_generate():
    if not _mkt_session.get("logged_in"):
        _mkt_abort(404)
    channel = (_mkt_request.form.get("channel") or "").strip()
    city = (_mkt_request.form.get("city") or "").strip()
    focus = (_mkt_request.form.get("focus") or "").strip()
    angle = (_mkt_request.form.get("angle") or "").strip()
    text, err = _mkt_ai_generate(channel, city, focus, angle)
    if err:
        body = '<span style="color:#c0392b;">' + _mkt_esc(err) + '</span>'
    else:
        body = '<span style="color:#222;">' + _mkt_esc(text) + '</span>'
    return _mkt_page(result_html=body)

app.add_url_rule("/marketing/generate", "marketing_generate", _mkt_generate, methods=["POST"])


# inject a "Marketing" link into the admin nav, for logged-in admins only
_mkt_orig_admin_nav = admin_nav
def admin_nav(*_a, **_k):
    _html = _mkt_orig_admin_nav(*_a, **_k)
    try:
        if _mkt_session.get("logged_in") and 'href="/marketing"' not in _html:
            _link = ' <a href="/marketing">Marketing</a>'
            if "</nav>" in _html:
                _html = _html.replace("</nav>", _link + "</nav>", 1)
            else:
                _html = _html + _link
    except Exception:
        pass
    return _html
# === END MARKETING STUDIO (MKT_STUDIO_V1) ===



# ARCHIVE_OLD_APPLICANTS_V1
@app.route('/admin/archive-applicants', methods=['GET','POST'])
def archive_applicants():
    if not session.get('logged_in'):
        return redirect('/login')
    db = get_db()
    cur = db.cursor()
    keep = ('Active','Training')
    fmt  = ','.join(['%s']*len(keep))
    if request.method == 'POST' and request.form.get('confirm') == 'ARCHIVE':
        cur.execute(f"UPDATE candidates SET status='Archived' WHERE status NOT IN ({fmt})", keep)
        db.commit()
        count = cur.rowcount
        return f'<h2 style="font-family:sans-serif">Done! {count} applicants archived.</h2><p style="font-family:sans-serif">Staff and Trainees untouched.</p><a href="/applications">Go to Applications</a>'
    cur.execute(f"SELECT COUNT(*) as n FROM candidates WHERE status NOT IN ({fmt})", keep)
    row = cur.fetchone()
    count = row['n']
    return f'''<div style="font-family:sans-serif;max-width:500px;margin:60px auto;padding:30px;border:1px solid #ccc;border-radius:10px">
    <h2>Archive Old Applicants</h2>
    <p><strong>{count} applicants</strong> will be archived.</p>
    <p>Staff and Trainees (Active, Scheduling, Training, Onboarding, Hired) will NOT be touched.</p>
    <form method="POST"><p>Type <strong>ARCHIVE</strong> to confirm:</p>
    <input name="confirm" style="padding:8px;font-size:16px;width:200px"><br><br>
    <button type="submit" style="background:#c0392b;color:white;padding:10px 24px;border:none;border-radius:6px;font-size:16px;cursor:pointer">Archive Now</button>
    </form><br><a href="/applications">Cancel</a></div>'''
app.add_url_rule('/admin/archive-applicants','archive_applicants',archive_applicants,methods=['GET','POST'])

# DIALZARA_HOOK_V2 - receive call data from Dialzara, save cleaning leads, alert owner
def _hook_find(obj, key):
    # Find the first non-empty value for `key` anywhere in a nested dict/list,
    # so we don't depend on how Dialzara wraps the fields - we just locate them.
    if isinstance(obj, dict):
        if key in obj and obj[key] not in (None, ""):
            return obj[key]
        for v in obj.values():
            r = _hook_find(v, key)
            if r is not None:
                return r
    elif isinstance(obj, list):
        for v in obj:
            r = _hook_find(v, key)
            if r is not None:
                return r
    return None


def _insert_lead_adaptive(name="", phone="", email="", source="", service_type="", notes="", city=""):
    # Schema-adaptive insert: writes only columns that exist, fills any required
    # (NOT NULL, no default) column so the insert can't be rejected.
    conn = get_db(); cur = conn.cursor()
    cur.execute("DESCRIBE leads")
    cols = set(); required = []
    for c in cur.fetchall():
        if isinstance(c, dict):
            field = c.get("Field"); ctype = c.get("Type", "")
            null = c.get("Null"); default = c.get("Default"); extra = c.get("Extra", "")
        else:
            vals = (list(c) + [None] * 6)[:6]
            field, ctype, null, _key, default, extra = vals
        if not field:
            continue
        cols.add(field)
        if null == "NO" and default is None and "auto_increment" not in str(extra or "").lower():
            required.append((field, str(ctype or "")))
    full = (name or "").strip()
    first, _, last = full.partition(" ")
    row = {}
    if "name" in cols and full:                  row["name"] = full
    if "first_name" in cols:                     row["first_name"] = first
    if "last_name" in cols:                      row["last_name"] = last
    if "email" in cols:                          row["email"] = email
    if "phone" in cols:                          row["phone"] = phone
    if "service_type" in cols and service_type:  row["service_type"] = service_type
    for sc in ("source", "src", "lead_source"):
        if sc in cols:
            row[sc] = source or "web"; break
    if "city" in cols:   row["city"] = city
    if "status" in cols: row["status"] = "New"
    if "notes" in cols:     row["notes"] = notes
    elif "message" in cols: row["message"] = notes
    for field, ctype in required:
        if field not in row:
            t = ctype.lower()
            row[field] = 0 if any(k in t for k in ("int", "decimal", "float", "double")) else ""
    if not row:
        return
    fields = ", ".join("`" + k + "`" for k in row)
    marks  = ", ".join(["%s"] * len(row))
    cur.execute("INSERT INTO leads (" + fields + ") VALUES (" + marks + ")", list(row.values()))
    conn.commit()


def _dialzara_hook(token):
    from flask import request, jsonify
    import os, json
    expected = os.environ.get("DIALZARA_HOOK_TOKEN")
    if not expected or token != expected:
        return ("", 404)  # wrong/absent token -> pretend the route doesn't exist
    data = request.get_json(silent=True)
    if data is None:
        try:
            data = json.loads(request.get_data(as_text=True) or "{}")
        except Exception:
            data = request.form.to_dict() if request.form else {}
    # Structured field first, Dialzara's native field as a fallback, so a value
    # lands even when one source is empty.
    name    = str(_hook_find(data, "caller_name") or "").strip()
    phone   = str(_hook_find(data, "caller_phone") or _hook_find(data, "callerIdPhone") or "").strip()
    stype   = str(_hook_find(data, "service_type") or _hook_find(data, "serviceType") or "").strip()
    summary = str(_hook_find(data, "call_summary") or _hook_find(data, "summary") or "").strip()
    intent  = str(_hook_find(data, "is_cleaning_inquiry") or "").strip().lower()
    # Two-gate design: Dialzara's "Only send when" filter is the front gate; here
    # we block anything explicitly flagged NOT a cleaning inquiry, and require a
    # callback number. Ambiguous/blank is allowed through (don't drop a real lead).
    not_cleaning = intent in ("no", "n", "false", "0", "spam")
    if phone and not not_cleaning:
        note = "From phone call (Dialzara)." + ((" " + summary) if summary else "")
        try:
            _insert_lead_adaptive(name=name, phone=phone, source="dialzara",
                                  service_type=stype, notes=note)
        except Exception as e:
            print("dialzara lead save:", repr(e), flush=True)
        try:
            notify_owner_new_lead(first_name=name, phone=phone,
                                  source="dialzara", notes=summary)
        except Exception as e:
            print("dialzara alert:", repr(e), flush=True)
        return jsonify({"ok": True, "lead": True})
    return jsonify({"ok": True, "lead": False, "reason": "not a cleaning inquiry or no phone"})


app.add_url_rule("/hook/call/<token>", "dialzara_hook", _dialzara_hook, methods=["POST"])




# === CUSTOMER_BRIEFING_V1 (admin-only, read-only customer lookup) ===
def _cbrief_esc(v):
    import html as _h
    if v is None:
        return ""
    return _h.escape(str(v))

def _cbrief_page():
    from flask import request, session, abort
    if not session.get('logged_in'):
        abort(404)

    q = (request.args.get('q') or '').strip()
    out = []
    out.append("<!doctype html><meta charset='utf-8'>")
    out.append("<meta name='viewport' content='width=device-width, initial-scale=1'>")
    out.append("<title>Customer Briefing</title>")
    out.append("<style>"
               "body{font-family:-apple-system,Segoe UI,Arial,sans-serif;max-width:760px;"
               "margin:0 auto;padding:16px;color:#1f2d4a}"
               "h1{font-size:20px}"
               "h2{font-size:16px;margin-top:22px;border-bottom:1px solid #d9cfc2;padding-bottom:4px}"
               "input[type=text]{padding:10px;font-size:16px;width:66%;border:1px solid #c0603a;border-radius:8px}"
               "button{padding:10px 16px;font-size:16px;background:#c0603a;color:#fff;border:0;border-radius:8px}"
               "table{border-collapse:collapse;width:100%;margin:8px 0}"
               "td{border:1px solid #e3dccf;padding:6px 8px;vertical-align:top;font-size:14px}"
               "td.k{background:#faf7f2;font-weight:600;white-space:nowrap;width:38%}"
               ".job{border:1px solid #e3dccf;border-radius:8px;padding:10px;margin:10px 0}"
               ".muted{color:#6b6b6b}"
               "@media print{form,.noprint{display:none}}"
               "</style>")
    out.append("<h1>Customer Briefing <span class='muted noprint'>(admin)</span></h1>")
    out.append("<form method='get' class='noprint'>"
               "<input type='text' name='q' placeholder='Customer name' value='" + _cbrief_esc(q) + "' autofocus> "
               "<button>Search</button></form>")

    if not q:
        out.append("<p class='muted'>Type a customer name and search.</p>")
        return "\n".join(out)

    conn = get_db()
    cur = conn.cursor()

    # --- discover the customers schema (DictCursor -> rows keyed by column name) ---
    cols = []
    try:
        cur.execute("DESCRIBE customers")
        for r in cur.fetchall():
            cols.append({'name': r['Field'], 'type': str(r['Type'])})
    except Exception as e:
        out.append("<p>Could not read the <code>customers</code> table: " + _cbrief_esc(e) + "</p>")
        return "\n".join(out)

    text_cols = [c['name'] for c in cols
                 if any(t in c['type'].lower() for t in ('char', 'text'))]

    if text_cols:
        where = " OR ".join("`" + c + "` LIKE %s" for c in text_cols)
        params = tuple(["%" + q + "%"] * len(text_cols))
        cur.execute("SELECT * FROM customers WHERE " + where + " LIMIT 25", params)
    else:
        cur.execute("SELECT * FROM customers LIMIT 25")
    customers = cur.fetchall()

    if not customers:
        out.append("<p>No customer found matching <b>" + _cbrief_esc(q) + "</b>.</p>")
        return "\n".join(out)

    id_col = 'id' if any(c['name'] == 'id' for c in cols) else (cols[0]['name'] if cols else 'id')

    out.append("<button class='noprint' onclick='window.print()' "
               "style='float:right;background:#1f2d4a'>Print</button>")

    for cust in customers:
        name_bits = [str(cust.get(k)) for k in
                     ('name', 'full_name', 'cust_first', 'first_name', 'cust_last', 'last_name')
                     if cust.get(k)]
        header = " ".join(name_bits) if name_bits else ("Customer #" + str(cust.get(id_col, '')))
        out.append("<h2>" + _cbrief_esc(header) + "</h2>")
        out.append("<table>")
        for c in cols:
            k = c['name']
            out.append("<tr><td class='k'>" + _cbrief_esc(k) + "</td><td>" + _cbrief_esc(cust.get(k)) + "</td></tr>")
        out.append("</table>")

        cid = cust.get(id_col)
        out.append("<h2>Past jobs</h2>")
        try:
            cur.execute("SELECT * FROM cleaning_jobs WHERE customer_id=%s ORDER BY scheduled_date DESC", (cid,))
            jobs = cur.fetchall()
            if not jobs:
                out.append("<p class='muted'>No job history recorded for this customer.</p>")
            else:
                for j in jobs:
                    out.append("<div class='job'>")
                    for jk in ('scheduled_date', 'scheduled_time', 'service_type',
                               'status', 'price', 'recurrence_rule', 'notes'):
                        if jk in j:
                            out.append("<div><b>" + _cbrief_esc(jk) + ":</b> " + _cbrief_esc(j.get(jk)) + "</div>")
                    out.append("</div>")
        except Exception as e:
            out.append("<p class='muted'>Job history unavailable: " + _cbrief_esc(e) + "</p>")

    return "\n".join(out)

try:
    app.add_url_rule('/admin/customer-briefing', 'cbrief_page', _cbrief_page)
except Exception:
    pass
# === /CUSTOMER_BRIEFING_V1 ===



# === CBRIEF_NAV_V1 (clickable Customer Briefing button in admin nav) ===
try:
    _cbrief_prev_admin_nav = admin_nav  # capture current admin_nav (may already be wrapped)

    def admin_nav(*_a, **_k):
        _html = _cbrief_prev_admin_nav(*_a, **_k)
        try:
            from flask import session
            if (session.get('logged_in')
                    and isinstance(_html, str)
                    and '/admin/customer-briefing' not in _html):
                _btn = ("<a href='/admin/customer-briefing' "
                        "style='display:inline-block;margin-left:8px;padding:6px 12px;"
                        "background:#c0603a;color:#fff;text-decoration:none;"
                        "border-radius:6px;font-size:14px;'>Customer Briefing</a>")
                _html = _html + _btn
        except Exception:
            pass
        return _html
except Exception:
    pass
# === /CBRIEF_NAV_V1 ===

@app.route('/admin/cleanup', methods=['GET', 'POST'])
@login_required
def admin_cleanup():
    conn = get_db()
    cursor = conn.cursor()

    if request.method == 'POST':
        keep_ids = request.form.getlist('keep')
        keep_ids = [int(i) for i in keep_ids]

        # Get all candidate IDs
        cursor.execute('SELECT id FROM candidates')
        all_ids = [r['id'] for r in cursor.fetchall()]
        delete_ids = [i for i in all_ids if i not in keep_ids]

        for cid in delete_ids:
            # Get trainee id if exists
            cursor.execute('SELECT id FROM trainees WHERE candidate_id = %s', (cid,))
            trainee = cursor.fetchone()
            if trainee:
                tid = trainee['id']
                cursor.execute('DELETE FROM onboarding_signatures WHERE trainee_id = %s', (tid,))
                cursor.execute('DELETE FROM trainee_documents WHERE trainee_id = %s', (tid,))
                cursor.execute('DELETE FROM trainees WHERE id = %s', (tid,))
            cursor.execute('DELETE FROM module_progress WHERE candidate_id = %s', (cid,))
            cursor.execute('DELETE FROM candidates WHERE id = %s', (cid,))

        conn.commit()
        conn.close()

        deleted = len(delete_ids)
        html = STYLE + admin_nav()
        html += f'''
        <h1>Cleanup Complete</h1>
        <p style="color:green;font-size:18px;">Deleted {deleted} candidate(s) and all related records.</p>
        <p><a href="/staff" class="btn btn-primary">Go to Staff</a>
           <a href="/applications" class="btn btn-secondary" style="margin-left:10px;">Go to Applications</a></p>
        '''
        return html

    # GET — show all candidates with checkboxes
    cursor.execute('''
        SELECT candidates.id, candidates.first_name, candidates.last_name,
               candidates.status, candidates.email,
               trainees.id as trainee_id, trainees.hired_date
        FROM candidates
        LEFT JOIN trainees ON trainees.candidate_id = candidates.id
        ORDER BY candidates.last_name, candidates.first_name
    ''')
    candidates_list = cursor.fetchall()
    conn.close()

    # Default keepers — Dejannae Felton, Vanessa Davis, Elizabeth Brijmohan, Nathan Pinkney
    keeper_names = ['dejannae felton', 'vanessa davis', 'elizabeth brijmohan', 'nathan pinkney']

    rows = ''
    for c in candidates_list:
        full = f"{c['first_name']} {c['last_name']}".lower()
        is_keeper = any(k in full for k in keeper_names)
        checked = 'checked' if is_keeper else ''
        trainee_badge = '<span style="background:#27ae60;color:#fff;padding:2px 8px;border-radius:4px;font-size:12px;margin-left:8px;">Trainee</span>' if c['trainee_id'] else ''
        rows += f'''
        <tr>
          <td><input type="checkbox" name="keep" value="{c['id']}" {checked}></td>
          <td>{c['first_name']} {c['last_name']}{trainee_badge}</td>
          <td>{c['email'] or ''}</td>
          <td>{c['status'] or ''}</td>
          <td>{str(c['hired_date'])[:10] if c['hired_date'] else '—'}</td>
        </tr>
        '''

    html = STYLE + admin_nav()
    html += '''
    <h1>&#x1F9F9; Candidate Cleanup</h1>
    <p style="color:#c0392b;font-weight:bold;">
      &#x26A0; This will permanently delete all candidates whose checkbox is NOT checked,
      along with their trainee records, training progress, documents, and onboarding signatures.
    </p>
    <p>Check the boxes next to anyone you want to <strong>KEEP</strong>. Uncheck to delete.</p>
    <form method="POST">
      <table style="width:100%;border-collapse:collapse;margin-bottom:20px;">
        <thead>
          <tr style="background:#2c3e50;color:#fff;">
            <th style="padding:8px;">Keep?</th>
            <th style="padding:8px;text-align:left;">Name</th>
            <th style="padding:8px;text-align:left;">Email</th>
            <th style="padding:8px;text-align:left;">Status</th>
            <th style="padding:8px;text-align:left;">Hired</th>
          </tr>
        </thead>
        <tbody>
    '''
    html += rows
    html += '''
        </tbody>
      </table>
      <button type="submit" style="background:#c0392b;color:#fff;padding:12px 30px;border:none;border-radius:6px;font-size:16px;cursor:pointer;">
        &#x1F5D1; Delete Unchecked Candidates
      </button>
      <a href="/dashboard" style="margin-left:20px;color:#7f8c8d;">Cancel</a>
    </form>
    '''
    return html

@app.route('/applications/bulk-email', methods=['POST'])
@login_required
def applications_bulk_email():
    import urllib.request
    import urllib.error
    import json as _json

    candidate_ids = request.form.getlist('candidate_ids')
    if not candidate_ids:
        return '<p style="color:red;padding:20px;">No applicants selected. <a href="/applications">Back</a></p>'

    candidate_ids = [int(i) for i in candidate_ids]
    conn = get_db()
    cursor = conn.cursor()
    placeholders = ','.join(['%s'] * len(candidate_ids))
    cursor.execute(
        f'SELECT id, first_name, last_name, email FROM candidates WHERE id IN ({placeholders})',
        candidate_ids
    )
    rows = cursor.fetchall()
    conn.close()

    RESEND_KEY = os.environ.get('RESEND_API_KEY', '')
    REPLY_TO = 'nathan@caseyscleaning.com'
    FROM_EMAIL = 'noreply@caseyscleaning.net'
    sent, failed = [], []

    for c in rows:
        if not c['email']:
            failed.append(f"{c['first_name']} {c['last_name']} (no email on file)")
            continue
        subject = "Still interested in cleaning with Casey's Cleaning?"
        body = (
            f"Hi {c['first_name']},\n\n"
            "We hope you're doing well! We wanted to follow up on your application "
            "with Casey's Cleaning.\n"
            "We're currently hiring in your area and wanted to check in -- "
            "are you still interested in the position?\n\n"
            "If so, simply reply to this email and we'll get you scheduled for a "
            "quick phone interview. It only takes about 10 minutes!\n\n"
            "Looking forward to hearing from you,\n"
            "Nathan\nCasey's Cleaning\nnathan@caseyscleaning.com"
        )
        try:
            payload = _json.dumps({
                'from': FROM_EMAIL,
                'to': [c['email']],
                'reply_to': REPLY_TO,
                'subject': subject,
                'text': body
            }).encode('utf-8')
            req = urllib.request.Request(
                'https://api.resend.com/emails',
                data=payload,
                headers={
                    'Authorization': f'Bearer {RESEND_KEY}',
                    'Content-Type': 'application/json'
                },
                method='POST'
            )
            with urllib.request.urlopen(req) as resp:
                resp.read()
            sent.append(f"{c['first_name']} {c['last_name']} &lt;{c['email']}&gt;")
        except Exception as ex:
            failed.append(f"{c['first_name']} {c['last_name']} ({ex})")

    html = STYLE + admin_nav()
    html += (f'<h1>&#9993; Bulk Email Results</h1>'
             f'<p style="color:#27ae60;font-size:16px;"><strong>{len(sent)} email(s) sent.</strong></p>')
    if sent:
        html += '<ul>' + ''.join(f'<li>&#10003; {s}</li>' for s in sent) + '</ul>'
    if failed:
        html += f'<p style="color:#c0392b;"><strong>{len(failed)} failed:</strong></p>'
        html += '<ul style="color:#c0392b;">' + ''.join(f'<li>&#10007; {f}</li>' for f in failed) + '</ul>'
    html += '<p style="margin-top:24px;"><a href="/applications" class="btn btn-primary">Back to Applications</a></p>'
    return html

def delete_trainee(trainee_id):
    import traceback
    conn = get_db()
    cursor = conn.cursor()
    try:
        cursor.execute('SELECT candidate_id FROM trainees WHERE id = %s', (trainee_id,))
        row = cursor.fetchone()
        candidate_id = row['candidate_id'] if row else None

        cursor.execute('DELETE FROM onboarding_signatures WHERE trainee_id = %s', (trainee_id,))
        cursor.execute('DELETE FROM trainee_documents WHERE trainee_id = %s', (trainee_id,))
        cursor.execute('DELETE FROM module_progress WHERE trainee_id = %s', (trainee_id,))
        cursor.execute('DELETE FROM trainees WHERE id = %s', (trainee_id,))

        if candidate_id:
            cursor.execute('DELETE FROM candidates WHERE id = %s', (candidate_id,))

        conn.commit()
        conn.close()
        market = request.args.get('market', '')
        return redirect('/trainees' + (f'?market={market}' if market else ''))
    except Exception as e:
        conn.rollback()
        conn.close()
        return f'<pre>DELETE ERROR for trainee {trainee_id}:\n{traceback.format_exc()}</pre>', 500

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port, debug=False)


# ===== ML export route v2 (MySQL via get_db) =====
@app.route("/export-candidates")
def export_candidates():
    import csv, io
    from flask import request, Response
    if request.args.get("key") != "cleandata2026":
        return "Not found", 404
    cols = ["first_name","last_name","email","phone",
            "ok_toilets","ok_kneel","ok_adult","ok_background","ok_teamwork",
            "ok_parttime","has_transportation","has_supplies","tech_level",
            "score","hired"]
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT " + ",".join(cols) + " FROM candidates")
    rows = cur.fetchall()
    conn.close()
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(cols)
    for r in rows:
        # get_db uses DictCursor, so each row is a dict
        if isinstance(r, dict):
            w.writerow([r.get(c) for c in cols])
        else:
            w.writerow(list(r))
    return Response(buf.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=candidates.csv"})
# ===== end ML export route v2 =====
