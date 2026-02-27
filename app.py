"""
QuantX Distribution System
A SaaS-style quantity distribution platform using Flask + SQLite (no ORM)
"""

import sqlite3
import os
from datetime import datetime
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, session, flash, g
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = 'quantx_super_secret_key_2024'

DATABASE = os.path.join(os.path.dirname(__file__), 'quantx.db')

# ─────────────────────────────────────────────
#  DATABASE HELPERS
# ─────────────────────────────────────────────

def get_db():
    if 'db' not in g:
        # detect_types ensures SQLite returns proper Python datetime objects
        g.db = sqlite3.connect(DATABASE, detect_types=sqlite3.PARSE_DECLTYPES | sqlite3.PARSE_COLNAMES)
        g.db.row_factory = sqlite3.Row
    return g.db


@app.template_filter('fmtdate')
def fmtdate(val, fmt='%b %d, %Y'):
    """Format a date value whether it is a datetime object or a string."""
    if val is None:
        return ''
    if isinstance(val, str):
        for f in ('%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M:%S.%f', '%Y-%m-%d'):
            try:
                return datetime.strptime(val, f).strftime(fmt)
            except ValueError:
                continue
        return val[:10]
    return val.strftime(fmt)


@app.teardown_appcontext
def close_db(error=None):
    db = g.pop('db', None)
    if db:
        db.close()


def query(sql, args=(), one=False, commit=False):
    db = get_db()
    cur = db.execute(sql, args)
    if commit:
        db.commit()
        return cur.lastrowid
    rv = cur.fetchone() if one else cur.fetchall()
    return rv


def init_db():
    """Create tables if they don't exist."""
    db = sqlite3.connect(DATABASE)
    db.executescript('''
        CREATE TABLE IF NOT EXISTS user (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            name       TEXT NOT NULL,
            email      TEXT UNIQUE NOT NULL,
            password   TEXT NOT NULL,
            role       TEXT DEFAULT 'user',
            created_at TEXT DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS "order" (
            id             INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id        INTEGER NOT NULL,
            plan_amount    INTEGER NOT NULL,
            total_quantity INTEGER NOT NULL,
            qty_50         INTEGER DEFAULT 0,
            qty_100        INTEGER DEFAULT 0,
            qty_200        INTEGER DEFAULT 0,
            qty_500        INTEGER DEFAULT 0,
            name           TEXT NOT NULL,
            phone          TEXT NOT NULL,
            address        TEXT NOT NULL,
            city           TEXT NOT NULL,
            state          TEXT NOT NULL,
            zip_code       TEXT NOT NULL,
            status         TEXT DEFAULT 'Pending',
            created_at     TEXT DEFAULT (datetime('now')),
            FOREIGN KEY (user_id) REFERENCES user(id)
        );
    ''')
    db.commit()
    db.close()


def create_admin_if_not_exists():
    """Auto-create default admin on first run."""
    db = sqlite3.connect(DATABASE)
    db.row_factory = sqlite3.Row
    existing = db.execute("SELECT id FROM user WHERE email=?", ('admin123@gmail.com',)).fetchone()
    if not existing:
        db.execute(
            "INSERT INTO user (name, email, password, role) VALUES (?,?,?,?)",
            ('Administrator', 'admin123@gmail.com', generate_password_hash('mahir123'), 'admin')
        )
        db.commit()
        print("Admin created: admin123@gmail.com / mahir123")
    db.close()


# ─────────────────────────────────────────────
#  PLAN CONFIG
# ─────────────────────────────────────────────

PLANS = {
    1000:  12000,
    2000:  25000,
    5000:  100000,
    10000: 250000,
    20000: 700000,
}

# ─────────────────────────────────────────────
#  DECORATORS
# ─────────────────────────────────────────────

def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'user_id' not in session:
            flash('Please log in to continue.', 'warning')
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated


def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'admin_id' not in session:
            flash('Admin access required.', 'danger')
            return redirect(url_for('admin_login'))
        return f(*args, **kwargs)
    return decorated


# ─────────────────────────────────────────────
#  USER AUTH
# ─────────────────────────────────────────────

@app.route('/')
def index():
    return redirect(url_for('login'))


@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')
        confirm = request.form.get('confirm_password', '')

        if not all([name, email, password, confirm]):
            flash('All fields are required.', 'danger')
            return redirect(url_for('register'))
        if password != confirm:
            flash('Passwords do not match.', 'danger')
            return redirect(url_for('register'))
        existing = query("SELECT id FROM user WHERE email=?", (email,), one=True)
        if existing:
            flash('Email already registered.', 'danger')
            return redirect(url_for('register'))

        query("INSERT INTO user (name, email, password) VALUES (?,?,?)",
              (name, email, generate_password_hash(password)), commit=True)
        flash('Account created! Please log in.', 'success')
        return redirect(url_for('login'))
    return render_template('register.html')


@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')
        user = query("SELECT * FROM user WHERE email=? AND role='user'", (email,), one=True)
        if user and check_password_hash(user['password'], password):
            session['user_id'] = user['id']
            session['user_name'] = user['name']
            flash(f"Welcome back, {user['name']}!", 'success')
            return redirect(url_for('dashboard'))
        flash('Invalid email or password.', 'danger')
    return render_template('login.html')


@app.route('/logout')
def logout():
    session.clear()
    flash('You have been logged out.', 'info')
    return redirect(url_for('login'))


# ─────────────────────────────────────────────
#  USER DASHBOARD
# ─────────────────────────────────────────────

@app.route('/dashboard')
@login_required
def dashboard():
    user = query("SELECT * FROM user WHERE id=?", (session['user_id'],), one=True)
    orders = query('SELECT * FROM "order" WHERE user_id=? ORDER BY created_at DESC', (user['id'],))
    return render_template('dashboard.html', user=user, orders=orders, plans=PLANS)


@app.route('/order/new', methods=['GET', 'POST'])
@login_required
def new_order():
    if request.method == 'POST':
        try:
            plan = int(request.form.get('plan_amount', 0))
            if plan not in PLANS:
                flash('Invalid plan selected.', 'danger')
                return redirect(url_for('new_order'))

            total_qty = PLANS[plan]
            qty_50  = int(request.form.get('qty_50', 0) or 0)
            qty_100 = int(request.form.get('qty_100', 0) or 0)
            qty_200 = int(request.form.get('qty_200', 0) or 0)
            qty_500 = int(request.form.get('qty_500', 0) or 0)

            used = (50 * qty_50) + (100 * qty_100) + (200 * qty_200) + (500 * qty_500)
            if used != total_qty:
                flash(f'Distribution total ({used:,}) must equal plan quantity ({total_qty:,}).', 'danger')
                return redirect(url_for('new_order'))

            query('''INSERT INTO "order"
                       (user_id,plan_amount,total_quantity,qty_50,qty_100,qty_200,qty_500,
                        name,phone,address,city,state,zip_code)
                     VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                  (session['user_id'], plan, total_qty, qty_50, qty_100, qty_200, qty_500,
                   request.form.get('full_name','').strip(),
                   request.form.get('phone','').strip(),
                   request.form.get('address','').strip(),
                   request.form.get('city','').strip(),
                   request.form.get('state','').strip(),
                   request.form.get('zip_code','').strip()),
                  commit=True)
            flash('Order submitted successfully!', 'success')
            return redirect(url_for('dashboard'))
        except Exception as e:
            flash('Something went wrong. Please check your inputs.', 'danger')

    return render_template('new_order.html', plans=PLANS)


# ─────────────────────────────────────────────
#  ADMIN AUTH
# ─────────────────────────────────────────────

@app.route('/admin', methods=['GET', 'POST'])
def admin_login():
    if request.method == 'POST':
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')
        admin = query("SELECT * FROM user WHERE email=? AND role='admin'", (email,), one=True)
        if admin and check_password_hash(admin['password'], password):
            session['admin_id'] = admin['id']
            session['admin_name'] = admin['name']
            return redirect(url_for('admin_dashboard'))
        flash('Invalid admin credentials.', 'danger')
    return render_template('admin_login.html')


@app.route('/admin/logout')
def admin_logout():
    session.pop('admin_id', None)
    session.pop('admin_name', None)
    return redirect(url_for('admin_login'))


# ─────────────────────────────────────────────
#  ADMIN PANEL
# ─────────────────────────────────────────────

@app.route('/admin/dashboard')
@admin_required
def admin_dashboard():
    total_users  = query("SELECT COUNT(*) as c FROM user WHERE role='user'", one=True)['c']
    total_orders = query('SELECT COUNT(*) as c FROM "order"', one=True)['c']
    recent_orders = query('''
        SELECT o.*, u.name as user_name, u.email as user_email
        FROM "order" o JOIN user u ON o.user_id=u.id
        ORDER BY o.created_at DESC LIMIT 10
    ''')
    plan_data = {}
    for plan in PLANS:
        cnt = query('SELECT COUNT(*) as c FROM "order" WHERE plan_amount=?', (plan,), one=True)['c']
        plan_data[plan] = cnt
    return render_template('admin_dashboard.html',
        total_users=total_users,
        total_orders=total_orders,
        recent_orders=recent_orders,
        plan_data=plan_data,
        plans=PLANS)


@app.route('/admin/users')
@admin_required
def admin_users():
    users = query('''
        SELECT u.*, COUNT(o.id) as order_count
        FROM user u LEFT JOIN "order" o ON o.user_id=u.id
        WHERE u.role='user'
        GROUP BY u.id ORDER BY u.created_at DESC
    ''')
    return render_template('admin_users.html', users=users)


@app.route('/admin/users/delete/<int:user_id>', methods=['POST'])
@admin_required
def delete_user(user_id):
    user = query("SELECT * FROM user WHERE id=?", (user_id,), one=True)
    if not user:
        flash('User not found.', 'danger')
        return redirect(url_for('admin_users'))
    query('DELETE FROM "order" WHERE user_id=?', (user_id,), commit=True)
    query("DELETE FROM user WHERE id=?", (user_id,), commit=True)
    flash(f"User {user['name']} deleted.", 'success')
    return redirect(url_for('admin_users'))


@app.route('/admin/orders')
@admin_required
def admin_orders():
    orders = query('''
        SELECT o.*, u.name as user_name, u.email as user_email
        FROM "order" o JOIN user u ON o.user_id=u.id
        ORDER BY o.created_at DESC
    ''')
    return render_template('admin_orders.html', orders=orders)


@app.route('/admin/orders/<int:order_id>')
@admin_required
def admin_order_detail(order_id):
    order = query('''
        SELECT o.*, u.name as user_name, u.email as user_email, u.created_at as user_created
        FROM "order" o JOIN user u ON o.user_id=u.id
        WHERE o.id=?
    ''', (order_id,), one=True)
    if not order:
        flash('Order not found.', 'danger')
        return redirect(url_for('admin_orders'))
    return render_template('admin_order_detail.html', order=order)


@app.route('/admin/orders/<int:order_id>/status', methods=['POST'])
@admin_required
def update_order_status(order_id):
    new_status = request.form.get('status')
    if new_status in ['Pending', 'Processing', 'Shipped', 'Delivered', 'Cancelled']:
        query('UPDATE "order" SET status=? WHERE id=?', (new_status, order_id), commit=True)
        flash('Order status updated.', 'success')
    return redirect(url_for('admin_order_detail', order_id=order_id))


# ─────────────────────────────────────────────
#  STARTUP
# ─────────────────────────────────────────────

if __name__ == '__main__':
    init_db()
    create_admin_if_not_exists()
    app.run(debug=True)