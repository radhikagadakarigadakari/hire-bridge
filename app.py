import os, secrets, sqlite3
from datetime import date, timedelta
from functools import wraps
from xml.sax.saxutils import escape

from flask import (Flask, render_template, request, redirect, url_for,
                   session, flash, g, abort, send_file)
from werkzeug.security import generate_password_hash, check_password_hash
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer

BASE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(BASE, "db.sqlite")
PDF = os.path.join(BASE, "interview_details.pdf")

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex(32)


def db():
    if "db" not in g:
        g.db = sqlite3.connect(DB)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def close_db(_):
    con = g.pop("db", None)
    if con:
        con.close()


def query(sql, args=(), one=False):
    rows = db().execute(sql, args).fetchall()
    return (rows[0] if rows else None) if one else rows


def run(sql, args=()):
    db().execute(sql, args)
    db().commit()


# ---------- security ----------
@app.before_request
def csrf_protect():
    session.setdefault("csrf", secrets.token_hex(16))
    if request.method == "POST" and request.form.get("csrf") != session["csrf"]:
        abort(400)


def login_required(role=None):
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if "uid" not in session:
                flash("Please log in first.", "warning")
                return redirect(url_for("login"))
            if role and session["role"] != role:
                abort(403)
            return view(*args, **kwargs)
        return wrapped
    return decorator


# ---------- PDF ----------
def application_details(app_id):
    return query("""SELECT a.*, u.name, u.email, j.title, j.company,
                    j.location, j.employer_id
                    FROM applications a
                    JOIN users u ON u.id = a.user_id
                    JOIN jobs j ON j.id = a.job_id
                    WHERE a.id = ?""", (app_id,), one=True)


def make_pdf(a):
    s = getSampleStyleSheet()
    e = lambda v: escape(str(v or ""))
    lines = [
        ("Title", "Interview Call Letter"),
        ("Normal", f"Date: {date.today():%d %B %Y}"),
        ("Normal", f"To: {e(a['name'])} ({e(a['email'])})"),
        ("Normal", f"Congratulations! You have been selected for an interview "
                   f"for the post of <b>{e(a['title'])}</b> at <b>{e(a['company'])}</b>."),
        ("Heading2", "Interview details"),
        ("Normal", f"Date: {e(a['interview_date'])}"),
        ("Normal", f"Time: {e(a['interview_time'])}"),
        ("Normal", f"Venue: {e(a['venue'])}"),
        ("Normal", f"Job location: {e(a['location'])}"),
        ("Normal", f"Instructions: {e(a['note']) or 'Carry your resume and a photo ID.'}"),
        ("Normal", f"Regards,<br/>HR Team, {e(a['company'])}"),
    ]
    story = []
    for style, text in lines:
        story += [Paragraph(text, s[style]), Spacer(1, 10)]
    SimpleDocTemplate(PDF, pagesize=A4).build(story)


# ---------- database ----------
def init_db():
    con = sqlite3.connect(DB)
    con.executescript("""
    CREATE TABLE IF NOT EXISTS users(
      id INTEGER PRIMARY KEY, name TEXT NOT NULL, email TEXT UNIQUE NOT NULL,
      password TEXT NOT NULL, role TEXT NOT NULL,
      phone TEXT DEFAULT '', headline TEXT DEFAULT '', skills TEXT DEFAULT '',
      education TEXT DEFAULT '', experience TEXT DEFAULT '', about TEXT DEFAULT '');
    CREATE TABLE IF NOT EXISTS jobs(
      id INTEGER PRIMARY KEY, employer_id INTEGER REFERENCES users(id),
      title TEXT, company TEXT, location TEXT, type TEXT, salary TEXT,
      skills TEXT, description TEXT, status TEXT DEFAULT 'Open');
    CREATE TABLE IF NOT EXISTS applications(
      id INTEGER PRIMARY KEY, job_id INTEGER REFERENCES jobs(id),
      user_id INTEGER REFERENCES users(id), cover TEXT,
      status TEXT DEFAULT 'Applied', applied_on TEXT,
      interview_date TEXT, interview_time TEXT, venue TEXT, note TEXT,
      UNIQUE(job_id, user_id));
    """)
    if not con.execute("SELECT 1 FROM users").fetchone():
        pw = generate_password_hash("password123")
        con.executemany("""INSERT INTO users(id,name,email,password,role,headline,skills,education)
                           VALUES(?,?,?,?,?,?,?,?)""", [
            (1, "TechNova HR", "hr@technova.com", pw, "Employer", "Software company", "", ""),
            (2, "GreenLeaf HR", "hr@greenleaf.com", pw, "Employer", "Retail and analytics", "", ""),
            (3, "Asha Patil", "asha@example.com", pw, "Job Seeker", "Python developer", "Python, Flask, SQL", "BCA"),
            (4, "Ravi Kumar", "ravi@example.com", pw, "Job Seeker", "Web designer", "HTML, CSS, Bootstrap", "BCA"),
            (5, "Meera Joshi", "meera@example.com", pw, "Job Seeker", "Data analyst", "Excel, SQL, Power BI", "BSc"),
        ])
        con.executemany("""INSERT INTO jobs(id,employer_id,title,company,location,type,salary,skills,description)
                           VALUES(?,?,?,?,?,?,?,?,?)""", [
            (1, 1, "Python Developer", "TechNova", "Bengaluru", "Full-time", "₹4–6 LPA", "Python, Flask", "Build and maintain web applications."),
            (2, 1, "Frontend Designer", "TechNova", "Pune", "Full-time", "₹3–5 LPA", "HTML, CSS, JS", "Design responsive user interfaces."),
            (3, 1, "QA Intern", "TechNova", "Remote", "Internship", "₹12,000/month", "Testing", "Test features and report bugs."),
            (4, 2, "Data Analyst", "GreenLeaf", "Hubballi", "Full-time", "₹3.5–5 LPA", "SQL, Excel", "Prepare sales reports and dashboards."),
            (5, 2, "Store Coordinator", "GreenLeaf", "Belagavi", "Part-time", "₹15,000/month", "Communication", "Coordinate daily store operations."),
            (6, 2, "Digital Marketer", "GreenLeaf", "Remote", "Full-time", "₹3–4 LPA", "SEO, Social media", "Run online campaigns."),
        ])
        interview = (date.today() + timedelta(days=7)).isoformat()
        today = date.today().isoformat()
        con.executemany("""INSERT INTO applications(id,job_id,user_id,cover,status,applied_on,
                           interview_date,interview_time,venue,note) VALUES(?,?,?,?,?,?,?,?,?,?)""", [
            (1, 1, 3, "I love building Flask apps.", "Selected", today, interview, "10:30",
             "TechNova Office, Bengaluru", "Bring your resume and ID proof."),
            (2, 2, 4, "My portfolio is ready.", "Shortlisted", today, None, None, None, None),
            (3, 4, 5, "I enjoy working with data.", "Applied", today, None, None, None, None),
            (4, 1, 4, "I am learning Python.", "Rejected", today, None, None, None, None),
        ])
        con.commit()
    con.close()
    if not os.path.exists(PDF):
        with app.app_context():
            a = application_details(1)
            if a and a["status"] == "Selected":
                make_pdf(a)


# ---------- routes ----------
@app.route("/")
def home():
    stats = {
        "Open jobs": query("SELECT COUNT(*) c FROM jobs WHERE status='Open'", one=True)["c"],
        "Employers": query("SELECT COUNT(*) c FROM users WHERE role='Employer'", one=True)["c"],
        "Job seekers": query("SELECT COUNT(*) c FROM users WHERE role='Job Seeker'", one=True)["c"],
    }
    jobs = query("SELECT * FROM jobs WHERE status='Open' ORDER BY id DESC LIMIT 3")
    return render_template("home.html", stats=stats, jobs=jobs)


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        f = request.form
        name, email = f["name"].strip(), f["email"].strip().lower()
        if not name or not email or len(f["password"]) < 6 or f["role"] not in ("Employer", "Job Seeker"):
            flash("Fill all fields. Password needs at least 6 characters.", "danger")
        else:
            try:
                run("INSERT INTO users(name,email,password,role) VALUES(?,?,?,?)",
                    (name, email, generate_password_hash(f["password"]), f["role"]))
                flash("Account created. Please log in.", "success")
                return redirect(url_for("login"))
            except sqlite3.IntegrityError:
                flash("That email is already registered.", "danger")
    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        u = query("SELECT * FROM users WHERE email=?",
                  (request.form["email"].strip().lower(),), one=True)
        if u and check_password_hash(u["password"], request.form["password"]):
            session.clear()
            session.update(uid=u["id"], name=u["name"], role=u["role"])
            return redirect(url_for("dashboard"))
        flash("Wrong email or password.", "danger")
    return render_template("login.html")


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("home"))


@app.route("/dashboard")
@login_required()
def dashboard():
    uid = session["uid"]
    employer = session["role"] == "Employer"
    where = "j.employer_id=?" if employer else "a.user_id=?"
    apps = query(f"""SELECT a.*, u.name, j.title, j.company
                     FROM applications a
                     JOIN jobs j ON j.id=a.job_id
                     JOIN users u ON u.id=a.user_id
                     WHERE {where} ORDER BY a.id DESC""", (uid,))
    jobs = query("""SELECT j.*, COUNT(a.id) total FROM jobs j
                    LEFT JOIN applications a ON a.job_id=j.id
                    WHERE j.employer_id=? GROUP BY j.id""", (uid,)) if employer else []
    statuses = ["Applied", "Shortlisted", "Selected", "Rejected"]
    status_data = [sum(a["status"] == s for a in apps) for s in statuses]
    if employer:
        labels = [j["title"] for j in jobs]
        values = [j["total"] for j in jobs]
    else:
        rows = query("SELECT type, COUNT(*) c FROM jobs WHERE status='Open' GROUP BY type")
        labels = [r["type"] for r in rows]
        values = [r["c"] for r in rows]
    return render_template("dashboard.html", apps=apps, jobs=jobs, statuses=statuses,
                           status_data=status_data, labels=labels, values=values)


@app.route("/add", methods=["GET", "POST"])
@login_required("Employer")
def add():
    if request.method == "POST":
        keys = ["title", "company", "location", "type", "salary", "skills", "description"]
        values = [request.form[k].strip() for k in keys]
        if all(values):
            run(f"INSERT INTO jobs(employer_id,{','.join(keys)}) VALUES(?,?,?,?,?,?,?,?)",
                [session["uid"], *values])
            flash("Vacancy published.", "success")
            return redirect(url_for("dashboard"))
        flash("All fields are required.", "danger")
    return render_template("add.html")


@app.route("/view")
def view():
    q = request.args.get("q", "").strip()
    loc = request.args.get("location", "").strip()
    jtype = request.args.get("type", "")
    jobs = query("""SELECT * FROM jobs
                    WHERE (title LIKE ? OR skills LIKE ? OR company LIKE ?)
                    AND location LIKE ? AND (?='' OR type=?)
                    ORDER BY status DESC, id DESC""",
                 (f"%{q}%", f"%{q}%", f"%{q}%", f"%{loc}%", jtype, jtype))
    applied = set()
    if session.get("role") == "Job Seeker":
        applied = {r["job_id"] for r in
                   query("SELECT job_id FROM applications WHERE user_id=?", (session["uid"],))}
    return render_template("view.html", jobs=jobs, applied=applied, q=q, loc=loc, jtype=jtype)


@app.route("/apply/<int:job_id>", methods=["POST"])
@login_required("Job Seeker")
def apply(job_id):
    if not query("SELECT 1 FROM jobs WHERE id=? AND status='Open'", (job_id,), one=True):
        flash("This vacancy is closed.", "warning")
        return redirect(url_for("view"))
    u = query("SELECT * FROM users WHERE id=?", (session["uid"],), one=True)
    if not u["skills"] or not u["education"]:
        flash("Add your skills and education before applying.", "warning")
        return redirect(url_for("profile"))
    try:
        run("INSERT INTO applications(job_id,user_id,cover,applied_on) VALUES(?,?,?,?)",
            (job_id, u["id"], request.form.get("cover", ""), date.today().isoformat()))
        flash("Application sent.", "success")
    except sqlite3.IntegrityError:
        flash("You have already applied for this job.", "info")
    return redirect(url_for("dashboard"))


@app.route("/job/<int:job_id>/toggle", methods=["POST"])
@login_required("Employer")
def toggle(job_id):
    run("""UPDATE jobs SET status=CASE status WHEN 'Open' THEN 'Closed' ELSE 'Open' END
           WHERE id=? AND employer_id=?""", (job_id, session["uid"]))
    return redirect(url_for("dashboard"))


@app.route("/application/<int:app_id>", methods=["POST"])
@login_required("Employer")
def update_application(app_id):
    a = application_details(app_id)
    if not a or a["employer_id"] != session["uid"]:
        abort(403)
    f = request.form
    status = f["status"]
    if status not in ("Applied", "Shortlisted", "Selected", "Rejected"):
        abort(400)
    d, t, v = f.get("interview_date"), f.get("interview_time"), f.get("venue", "").strip()
    if status == "Selected" and not (d and t and v):
        flash("Enter interview date, time and venue to select a candidate.", "danger")
    else:
        run("""UPDATE applications SET status=?, interview_date=?, interview_time=?,
               venue=?, note=? WHERE id=?""", (status, d, t, v, f.get("note", ""), app_id))
        if status == "Selected":
            make_pdf(application_details(app_id))
        flash("Application updated.", "success")
    return redirect(url_for("dashboard"))


@app.route("/letter/<int:app_id>")
@login_required()
def letter(app_id):
    a = application_details(app_id)
    if not a or session["uid"] not in (a["user_id"], a["employer_id"]) or a["status"] != "Selected":
        abort(403)
    make_pdf(a)   # saved in the project folder
    return send_file(PDF, as_attachment=True, download_name="interview_details.pdf")


@app.route("/profile", methods=["GET", "POST"])
@app.route("/profile/<int:user_id>")
@login_required()
def profile(user_id=None):
    own = user_id is None or user_id == session["uid"]
    uid = session["uid"] if own else user_id
    if not own and not query("""SELECT 1 FROM applications a JOIN jobs j ON j.id=a.job_id
                                WHERE a.user_id=? AND j.employer_id=?""",
                             (uid, session["uid"]), one=True):
        abort(403)
    if request.method == "POST":
        keys = ["name", "phone", "headline", "skills", "education", "experience", "about"]
        values = [request.form.get(k, "").strip() for k in keys]
        if values[0]:
            run(f"UPDATE users SET {','.join(k + '=?' for k in keys)} WHERE id=?", [*values, uid])
            session["name"] = values[0]
            flash("Profile saved.", "success")
        return redirect(url_for("profile"))
    user = query("SELECT * FROM users WHERE id=?", (uid,), one=True)
    return render_template("profile.html", user=user, own=own)


init_db()

if __name__ == "__main__":
    app.run(debug=True)