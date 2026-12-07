import os, sqlite3
from datetime import date, datetime
from functools import wraps
from flask import Flask, request, redirect, url_for, session, flash, render_template
from werkzeug.security import generate_password_hash, check_password_hash

BASE = os.path.dirname(os.path.abspath(__file__))
DB = os.environ.get('DATABASE_PATH', os.path.join(BASE, 'hotel.db'))
Path = __import__('pathlib').Path
Path(DB).parent.mkdir(parents=True, exist_ok=True)
app = Flask(__name__)
_secret = os.environ.get('SECRET_KEY')
if os.environ.get('APP_ENV') == 'production' and not _secret:
    raise RuntimeError('SECRET_KEY must be set in production.')
app.secret_key = _secret or 'local-development-only-change-me'
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE='Lax',
    SESSION_COOKIE_SECURE=os.environ.get('APP_ENV') == 'production',
    PERMANENT_SESSION_LIFETIME=__import__('datetime').timedelta(hours=8),
)


def db():
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    con.execute('PRAGMA foreign_keys=ON')
    con.execute('PRAGMA busy_timeout=10000')
    return con


def init_db():
    con = db()
    con.executescript('''
    CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL, password TEXT NOT NULL, role TEXT NOT NULL CHECK(role IN ('Admin','Receptionist')));
    CREATE TABLE IF NOT EXISTS rooms(id INTEGER PRIMARY KEY, number TEXT UNIQUE NOT NULL, category TEXT NOT NULL, rate REAL NOT NULL DEFAULT 0, status TEXT NOT NULL DEFAULT 'Available');
    CREATE TABLE IF NOT EXISTS guests(id INTEGER PRIMARY KEY, name TEXT NOT NULL, phone TEXT, id_number TEXT, created_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS bookings(id INTEGER PRIMARY KEY, guest_id INTEGER NOT NULL REFERENCES guests(id), room_id INTEGER NOT NULL REFERENCES rooms(id), checkin TEXT NOT NULL, checkout TEXT NOT NULL, adults INTEGER NOT NULL DEFAULT 1, status TEXT NOT NULL DEFAULT 'Booked', total REAL NOT NULL DEFAULT 0, created_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS payments(id INTEGER PRIMARY KEY, booking_id INTEGER NOT NULL REFERENCES bookings(id), amount REAL NOT NULL, method TEXT NOT NULL CHECK(method IN ('Cash','M-Pesa')), reference TEXT, paid_at TEXT NOT NULL, received_by TEXT NOT NULL);
    ''')
    if not con.execute('SELECT id FROM users LIMIT 1').fetchone():
        production = os.environ.get('APP_ENV') == 'production'
        admin_password = os.environ.get('INITIAL_ADMIN_PASSWORD')
        reception_password = os.environ.get('INITIAL_RECEPTION_PASSWORD')
        if production and (not admin_password or not reception_password):
            con.close()
            raise RuntimeError('Set INITIAL_ADMIN_PASSWORD and INITIAL_RECEPTION_PASSWORD before first deployment.')
        admin_password = admin_password or 'Admin@123'
        reception_password = reception_password or 'Reception@123'
        con.execute('INSERT INTO users(username,password,role) VALUES(?,?,?)', ('admin', generate_password_hash(admin_password), 'Admin'))
        con.execute('INSERT INTO users(username,password,role) VALUES(?,?,?)', ('reception', generate_password_hash(reception_password), 'Receptionist'))
    con.commit(); con.close()


def login_required(f):
    @wraps(f)
    def wrapper(*a, **kw):
        if 'uid' not in session: return redirect(url_for('login'))
        return f(*a, **kw)
    return wrapper


def admin_required(f):
    @wraps(f)
    def wrapper(*a, **kw):
        if session.get('role') != 'Admin':
            flash('This action is available to the administrator only.', 'error')
            return redirect(url_for('dashboard'))
        return f(*a, **kw)
    return wrapper

@app.context_processor
def inject_user(): return {'current_user': session.get('username'), 'role': session.get('role')}

@app.route('/health')
def health(): return {'status': 'ok'}, 200

@app.route('/')
def home(): return redirect(url_for('dashboard') if 'uid' in session else url_for('login'))

@app.route('/login', methods=['GET','POST'])
def login():
    if request.method == 'POST':
        con=db(); u=con.execute('SELECT * FROM users WHERE username=?',(request.form['username'].strip(),)).fetchone(); con.close()
        if u and check_password_hash(u['password'], request.form['password']):
            session.clear(); session.update(uid=u['id'], username=u['username'], role=u['role'])
            return redirect(url_for('dashboard'))
        flash('Incorrect username or password.', 'error')
    return render_template('login.html')

@app.route('/logout')
def logout(): session.clear(); return redirect(url_for('login'))

@app.route('/dashboard')
@login_required
def dashboard():
    con=db(); today=date.today().isoformat()
    stats={
      'rooms':con.execute('SELECT COUNT(*) n FROM rooms').fetchone()['n'],
      'available':con.execute("SELECT COUNT(*) n FROM rooms WHERE status='Available'").fetchone()['n'],
      'occupied':con.execute("SELECT COUNT(*) n FROM bookings WHERE status='Checked-in'").fetchone()['n'],
      'booked':con.execute("SELECT COUNT(*) n FROM bookings WHERE status='Booked'").fetchone()['n'],
      'today_income':con.execute('SELECT COALESCE(SUM(amount),0) n FROM payments WHERE date(paid_at)=?',(today,)).fetchone()['n'],
      'month_income':con.execute("SELECT COALESCE(SUM(amount),0) n FROM payments WHERE strftime('%Y-%m',paid_at)=strftime('%Y-%m','now','localtime')").fetchone()['n']}
    recent=con.execute('''SELECT b.*,g.name guest,r.number room,COALESCE((SELECT SUM(amount) FROM payments p WHERE p.booking_id=b.id),0) paid FROM bookings b JOIN guests g ON g.id=b.guest_id JOIN rooms r ON r.id=b.room_id ORDER BY b.id DESC LIMIT 8''').fetchall()
    con.close(); return render_template('dashboard.html',stats=stats,recent=recent)

@app.route('/rooms', methods=['GET','POST'])
@login_required
def rooms():
    con=db()
    if request.method=='POST':
        try:
            con.execute('INSERT INTO rooms(number,category,rate) VALUES(?,?,?)',(request.form['number'].strip(),request.form['category'],float(request.form['rate'])))
            con.commit(); flash('Room added.','success')
        except sqlite3.IntegrityError: flash('That room number already exists.','error')
        except ValueError: flash('Enter a valid room rate.','error')
        con.close(); return redirect(url_for('rooms'))
    rows=con.execute('''SELECT r.*, CASE WHEN EXISTS(SELECT 1 FROM bookings b WHERE b.room_id=r.id AND b.status='Checked-in') THEN 'Occupied' WHEN EXISTS(SELECT 1 FROM bookings b WHERE b.room_id=r.id AND b.status='Booked' AND date('now') BETWEEN date(b.checkin) AND date(b.checkout,'-1 day')) THEN 'Reserved' ELSE r.status END live_status FROM rooms r ORDER BY number''').fetchall()
    con.close(); return render_template('rooms.html',rooms=rows)

@app.route('/rooms/<int:rid>/delete', methods=['POST'])
@login_required
@admin_required
def delete_room(rid):
    con=db()
    try: con.execute('DELETE FROM rooms WHERE id=?',(rid,)); con.commit(); flash('Room deleted.','success')
    except sqlite3.IntegrityError: flash('Cannot delete a room with booking history.','error')
    con.close(); return redirect(url_for('rooms'))

@app.route('/bookings', methods=['GET','POST'])
@login_required
def bookings():
    con=db()
    if request.method=='POST':
        try:
            ci=request.form['checkin']; co=request.form['checkout']; rid=int(request.form['room_id'])
            if co<=ci: raise ValueError('Check-out must be after check-in.')
            overlap=con.execute("SELECT 1 FROM bookings WHERE room_id=? AND status IN ('Booked','Checked-in') AND date(checkin)<date(?) AND date(checkout)>date(?)",(rid,co,ci)).fetchone()
            if overlap: raise ValueError('This room is already booked for those dates.')
            guest_id=request.form.get('guest_id')
            if guest_id: gid=int(guest_id)
            else:
                cur=con.execute('INSERT INTO guests(name,phone,id_number,created_at) VALUES(?,?,?,?)',(request.form['guest_name'].strip(),request.form.get('phone',''),request.form.get('id_number',''),datetime.now().isoformat(timespec='seconds'))); gid=cur.lastrowid
            room=con.execute('SELECT rate FROM rooms WHERE id=?',(rid,)).fetchone()
            nights=(date.fromisoformat(co)-date.fromisoformat(ci)).days; total=float(room['rate'])*nights
            con.execute('INSERT INTO bookings(guest_id,room_id,checkin,checkout,adults,total,created_at) VALUES(?,?,?,?,?,?,?)',(gid,rid,ci,co,int(request.form.get('adults',1)),total,datetime.now().isoformat(timespec='seconds')))
            con.commit(); flash(f'Booking created. Total: KES {total:,.2f}','success')
        except (ValueError,TypeError) as e: flash(str(e) or 'Check the booking details.','error')
        con.close(); return redirect(url_for('bookings'))
    rooms=con.execute("SELECT * FROM rooms WHERE status!='Maintenance' ORDER BY number").fetchall()
    guests=con.execute('SELECT * FROM guests ORDER BY name').fetchall()
    rows=con.execute('''SELECT b.*,g.name guest,g.phone,r.number room, r.category, COALESCE((SELECT SUM(amount) FROM payments p WHERE p.booking_id=b.id),0) paid FROM bookings b JOIN guests g ON g.id=b.guest_id JOIN rooms r ON r.id=b.room_id ORDER BY b.id DESC''').fetchall()
    con.close(); return render_template('bookings.html',rooms=rooms,guests=guests,bookings=rows,today=date.today().isoformat())

@app.route('/booking/<int:bid>/status', methods=['POST'])
@login_required
def booking_status(bid):
    status=request.form['status']; con=db()
    if status not in ['Booked','Checked-in','Checked-out','Cancelled']: flash('Invalid status.','error')
    else:
        con.execute('UPDATE bookings SET status=? WHERE id=?',(status,bid)); con.commit(); flash('Booking status updated.','success')
    con.close(); return redirect(request.referrer or url_for('bookings'))

@app.route('/payments', methods=['GET','POST'])
@login_required
def payments():
    con=db()
    if request.method=='POST':
        try:
            bid=int(request.form['booking_id']); amount=float(request.form['amount']); method=request.form['method']; ref=request.form.get('reference','').strip()
            if amount<=0: raise ValueError('Payment must be greater than zero.')
            if method=='M-Pesa' and not ref: raise ValueError('Enter the M-Pesa transaction code for reconciliation.')
            con.execute('INSERT INTO payments(booking_id,amount,method,reference,paid_at,received_by) VALUES(?,?,?,?,?,?)',(bid,amount,method,ref,datetime.now().isoformat(timespec='seconds'),session['username']))
            con.commit(); flash('Payment recorded.','success')
        except (ValueError,TypeError) as e: flash(str(e),'error')
        con.close(); return redirect(url_for('payments'))
    active=con.execute("SELECT b.id,g.name guest,r.number room,b.total,COALESCE((SELECT SUM(amount) FROM payments p WHERE p.booking_id=b.id),0) paid FROM bookings b JOIN guests g ON g.id=b.guest_id JOIN rooms r ON r.id=b.room_id WHERE b.status IN ('Booked','Checked-in') ORDER BY b.id DESC").fetchall()
    rows=con.execute('SELECT p.*,g.name guest,r.number room FROM payments p JOIN bookings b ON b.id=p.booking_id JOIN guests g ON g.id=b.guest_id JOIN rooms r ON r.id=b.room_id ORDER BY p.id DESC LIMIT 100').fetchall()
    con.close(); return render_template('payments.html',active=active,payments=rows)

@app.route('/reports')
@login_required
def reports():
    con=db(); totals=con.execute("SELECT method,COALESCE(SUM(amount),0) amount FROM payments GROUP BY method").fetchall()
    daily=con.execute("SELECT date(paid_at) day, SUM(amount) amount FROM payments GROUP BY date(paid_at) ORDER BY day DESC LIMIT 14").fetchall()
    outstanding=con.execute('''SELECT b.id,g.name guest,r.number room,b.total,COALESCE(SUM(p.amount),0) paid,b.total-COALESCE(SUM(p.amount),0) due FROM bookings b JOIN guests g ON g.id=b.guest_id JOIN rooms r ON r.id=b.room_id LEFT JOIN payments p ON p.booking_id=b.id WHERE b.status!='Cancelled' GROUP BY b.id HAVING due>0.009 ORDER BY due DESC''').fetchall()
    con.close(); return render_template('reports.html',totals=totals,daily=daily,outstanding=outstanding)

@app.route('/users', methods=['GET','POST'])
@login_required
@admin_required
def users():
    con=db()
    if request.method=='POST':
        try:
            if len(request.form['password'])<8: raise ValueError('Password must be at least 8 characters.')
            con.execute('INSERT INTO users(username,password,role) VALUES(?,?,?)',(request.form['username'].strip(),generate_password_hash(request.form['password']),request.form['role']))
            con.commit(); flash('User created.','success')
        except (sqlite3.IntegrityError,ValueError) as e: flash(str(e) or 'Username already exists.','error')
        con.close(); return redirect(url_for('users'))
    rows=con.execute('SELECT id,username,role FROM users ORDER BY username').fetchall(); con.close()
    return render_template('users.html',users=rows)

@app.route('/users/<int:uid>/delete',methods=['POST'])
@login_required
@admin_required
def delete_user(uid):
    if uid==session['uid']: flash('You cannot delete your own account.','error')
    else:
        con=db(); con.execute('DELETE FROM users WHERE id=?',(uid,)); con.commit(); con.close(); flash('User deleted.','success')
    return redirect(url_for('users'))

@app.route('/settings', methods=['GET','POST'])
@login_required
@admin_required
def settings():
    if request.method=='POST':
        con=db(); u=con.execute('SELECT * FROM users WHERE id=?',(session['uid'],)).fetchone()
        if not check_password_hash(u['password'],request.form['current_password']): flash('Current password is incorrect.','error')
        elif len(request.form['new_password'])<8: flash('New password must be at least 8 characters.','error')
        else:
            con.execute('UPDATE users SET password=? WHERE id=?',(generate_password_hash(request.form['new_password']),session['uid'])); con.commit(); flash('Password changed.','success')
        con.close()
    return render_template('settings.html')

init_db()

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=int(os.environ.get('PORT',5000)), debug=False)
