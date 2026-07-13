from flask import Flask, render_template, request, redirect, url_for, flash, session, jsonify
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash
from flask_cors import CORS
from datetime import datetime
import secrets
import os

app = Flask(__name__)
app.secret_key = secrets.token_hex(16)
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///skeet.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)
CORS(app, resources={r"/api/*": {"origins": "*"}})

# === МОДЕЛИ БАЗЫ ДАННЫХ ===

class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(120))
    invite_code_used = db.Column(db.String(16))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    is_admin = db.Column(db.Boolean, default=False)

class Invite(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(16), unique=True, nullable=False)
    generated_by = db.Column(db.Integer, db.ForeignKey('user.id'))
    used_by = db.Column(db.Integer, db.ForeignKey('user.id'))
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    used_at = db.Column(db.DateTime)

# === СОЗДАНИЕ БД ===

with app.app_context():
    db.create_all()
    
    # Проверяем существует ли админ с username 'dabba'
    admin = User.query.filter_by(username='dabba').first()
    
    if not admin:
        # Создаём нового админа
        admin = User(
            username='dabba',
            password_hash=generate_password_hash('gamesense52205Game'),
            is_admin=True
        )
        db.session.add(admin)
        db.session.commit()
        
        # Создаём тестовые инвайт-коды
        for i in range(5):
            code = secrets.token_hex(8).upper()
            invite = Invite(code=code, generated_by=admin.id)
            db.session.add(invite)
        
        db.session.commit()
        print("✅ Admin created: dabba / gamesense52205Game")
        print("✅ Invite codes generated!")

# === МАРШРУТЫ ===

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        
        user = User.query.filter_by(username=username).first()
        if user and check_password_hash(user.password_hash, password):
            session['user_id'] = user.id
            session['username'] = user.username
            session['is_admin'] = user.is_admin
            flash('Login successful!', 'success')
            return redirect(url_for('dashboard'))
        else:
            flash('Invalid credentials!', 'error')
    
    return render_template('login.html')

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        email = request.form.get('email', '')
        invite_code = request.form['invite_code']
        
        # Проверяем инвайт-код
        invite = Invite.query.filter_by(code=invite_code, is_active=True).first()
        if not invite:
            flash('Invalid or expired invite code!', 'error')
            return redirect(url_for('register'))
        
        # Проверяем существует ли пользователь
        if User.query.filter_by(username=username).first():
            flash('Username already exists!', 'error')
            return redirect(url_for('register'))
        
        # Создаём пользователя
        user = User(
            username=username,
            password_hash=generate_password_hash(password),
            email=email,
            invite_code_used=invite_code
        )
        db.session.add(user)
        db.session.flush()
        
        # Помечаем инвайт как использованный
        invite.is_active = False
        invite.used_by = user.id
        invite.used_at = datetime.utcnow()
        
        db.session.commit()
        flash('Registration successful! You can now login.', 'success')
        return redirect(url_for('login'))
    
    return render_template('register.html')

@app.route('/dashboard')
def dashboard():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    user = User.query.get(session['user_id'])
    return render_template('dashboard.html', user=user)

@app.route('/admin')
def admin():
    if 'user_id' not in session or not session.get('is_admin'):
        flash('Access denied!', 'error')
        return redirect(url_for('dashboard'))
    
    users = User.query.all()
    invites = Invite.query.all()
    return render_template('admin.html', users=users, invites=invites)

@app.route('/admin/generate_invite', methods=['POST'])
def generate_invite():
    if 'user_id' not in session or not session.get('is_admin'):
        flash('Access denied!', 'error')
        return redirect(url_for('dashboard'))
    
    code = secrets.token_hex(8).upper()
    invite = Invite(code=code, generated_by=session['user_id'])
    db.session.add(invite)
    db.session.commit()
    
    flash(f'Invite code generated: {code}', 'success')
    return redirect(url_for('admin'))

@app.route('/logout')
def logout():
    session.clear()
    flash('Logged out successfully!', 'success')
    return redirect(url_for('index'))

# === API ДЛЯ ДЕСКТОПНОЙ ПРОГРАММЫ ===

@app.route('/api/login', methods=['POST'])
def api_login():
    data = request.get_json()
    username = data.get('username')
    password = data.get('password')
    
    user = User.query.filter_by(username=username).first()
    if user and check_password_hash(user.password_hash, password):
        return jsonify({
            'success': True,
            'user_id': user.id,
            'username': user.username,
            'is_admin': user.is_admin
        }), 200
    else:
        return jsonify({'success': False, 'error': 'Invalid credentials'}), 401

@app.route('/api/register', methods=['POST'])
def api_register():
    data = request.get_json()
    username = data.get('username')
    password = data.get('password')
    email = data.get('email', '')
    invite_code = data.get('invite_code')
    
    # Проверяем инвайт-код
    invite = Invite.query.filter_by(code=invite_code, is_active=True).first()
    if not invite:
        return jsonify({'success': False, 'error': 'Invalid invite code'}), 400
    
    # Проверяем существует ли пользователь
    if User.query.filter_by(username=username).first():
        return jsonify({'success': False, 'error': 'Username already exists'}), 400
    
    # Создаём пользователя
    user = User(
        username=username,
        password_hash=generate_password_hash(password),
        email=email,
        invite_code_used=invite_code
    )
    db.session.add(user)
    db.session.flush()
    
    # Помечаем инвайт как использованный
    invite.is_active = False
    invite.used_by = user.id
    invite.used_at = datetime.utcnow()
    
    db.session.commit()
    
    return jsonify({
        'success': True,
        'user_id': user.id,
        'username': user.username
    }), 201

@app.route('/api/validate_invite', methods=['POST'])
def api_validate_invite():
    data = request.get_json()
    code = data.get('code')
    
    invite = Invite.query.filter_by(code=code, is_active=True).first()
    if invite:
        return jsonify({'valid': True}), 200
    else:
        return jsonify({'valid': False}), 404

if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5000)