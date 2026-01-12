from flask import Flask, render_template, request, jsonify, redirect, url_for, session
from werkzeug.utils import secure_filename
from werkzeug.security import generate_password_hash, check_password_hash
from flask_login import LoginManager, login_user, logout_user, login_required, current_user, UserMixin
from authlib.integrations.flask_client import OAuth
from supabase import create_client
import os
import requests
import traceback
from datetime import datetime, timedelta
from dotenv import load_dotenv
import uuid
from functools import wraps
import jwt

# Load environment variables
load_dotenv()

app = Flask(__name__)

# Configuration
UPLOAD_FOLDER = 'uploads'
ALLOWED_EXTENSIONS = {'pdf', 'doc', 'docx'}
MAX_FILE_SIZE = 10 * 1024 * 1024  # 10MB
SECRET_KEY = os.getenv('SECRET_KEY', 'dev-secret-key-change-in-production')

# JWT Configuration
JWT_SECRET_KEY = os.getenv('JWT_SECRET_KEY', SECRET_KEY)
JWT_EXPIRATION_HOURS = 24
JWT_REFRESH_EXPIRATION_DAYS = 30

# Create uploads folder if it doesn't exist
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
app.config['MAX_CONTENT_LENGTH'] = MAX_FILE_SIZE
app.config['SECRET_KEY'] = SECRET_KEY

# N8N Webhook URL
WEBHOOK_URL = 'https://sanjaysiva1997.app.n8n.cloud/webhook/e5e3fb8d-52ed-4fc4-9202-5459d7c68d22'

# Supabase Configuration
SUPABASE_URL = os.getenv('SUPABASE_URL')
SUPABASE_KEY = os.getenv('SUPABASE_KEY')
SUPABASE_SERVICE_KEY = os.getenv('SUPABASE_SERVICE_KEY', SUPABASE_KEY)

# Initialize Supabase Clients
supabase = None
supabase_admin = None
try:
    if SUPABASE_URL and SUPABASE_KEY:
        # Client for user operations (respects RLS)
        supabase = create_client(SUPABASE_URL, SUPABASE_KEY)
        print(f'[OK] Supabase connected successfully')
        
        # Admin client for server-side operations (bypasses RLS)
        supabase_admin = create_client(SUPABASE_URL, SUPABASE_SERVICE_KEY)
        print(f'[OK] Supabase admin client initialized')
    else:
        print('[WARN] Supabase credentials not found in .env file')
except Exception as e:
    print(f'[ERROR] Error initializing Supabase: {str(e)}')
    traceback.print_exc()

# Google OAuth Configuration
GOOGLE_CLIENT_ID = os.getenv('GOOGLE_CLIENT_ID')
GOOGLE_CLIENT_SECRET = os.getenv('GOOGLE_CLIENT_SECRET')

# Initialize Flask-Login
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'


# Template context processor to add user_role to all templates
@app.context_processor
def inject_user_role():
    """Inject user role into all templates"""
    user_role = 'candidate'
    if current_user.is_authenticated:
        try:
            user_response = supabase_admin.table('users').select('role').eq('id', current_user.id).execute()
            if user_response.data:
                user_role = user_response.data[0].get('role', 'candidate')
        except:
            pass
    return {'user_role': user_role}


# Initialize OAuth with explicit redirect URI
oauth = OAuth(app)
google = oauth.register(
    name='google',
    client_id=GOOGLE_CLIENT_ID,
    client_secret=GOOGLE_CLIENT_SECRET,
    server_metadata_url='https://accounts.google.com/.well-known/openid-configuration',
    redirect_uri='http://127.0.0.1:3000/callback',
    client_kwargs={'scope': 'openid email profile'}
)


# User model for session management
class User(UserMixin):
    def __init__(self, id, email, name, picture=None):
        self.id = id
        self.email = email
        self.name = name
        self.picture = picture


@login_manager.user_loader
def load_user(user_id):
    # Load user from session
    user_data = session.get('user_data')
    if user_data and user_data.get('id') == user_id:
        return User(user_data['id'], user_data['email'], user_data['name'], user_data.get('picture'))
    return None


# ========== JWT AUTHENTICATION ==========

def generate_jwt_token(user_id, email, token_type='access', expires_in=None):
    """
    Generate JWT token
    token_type: 'access' or 'refresh'
    """
    if expires_in is None:
        if token_type == 'refresh':
            expires_in = JWT_REFRESH_EXPIRATION_DAYS * 24 * 3600  # days to seconds
        else:
            expires_in = JWT_EXPIRATION_HOURS * 3600  # hours to seconds
    
    now = datetime.now()
    payload = {
        'user_id': str(user_id),
        'email': email,
        'token_type': token_type,
        'iat': now,
        'exp': now + timedelta(seconds=expires_in)
    }
    token = jwt.encode(payload, JWT_SECRET_KEY, algorithm='HS256')
    return token


def verify_jwt_token(token, token_type='access'):
    """Verify and decode JWT token"""
    try:
        payload = jwt.decode(token, JWT_SECRET_KEY, algorithms=['HS256'])
        
        # Verify token type
        if payload.get('token_type') != token_type:
            print(f'Token type mismatch: expected {token_type}, got {payload.get("token_type")}')
            return None
        
        return payload
    except jwt.ExpiredSignatureError:
        print('Token expired')
        return None
    except jwt.InvalidTokenError as e:
        print(f'Invalid token: {str(e)}')
        return None


def require_jwt(f):
    """Decorator to require JWT token for API routes"""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        token = None
        
        # Check Authorization header
        if 'Authorization' in request.headers:
            auth_header = request.headers['Authorization']
            try:
                token = auth_header.split(' ')[1]  # "Bearer <token>"
            except IndexError:
                return jsonify({'success': False, 'message': 'Invalid token format. Use: Authorization: Bearer <token>'}), 401
        
        if not token:
            return jsonify({'success': False, 'message': 'Authorization token required'}), 401
        
        payload = verify_jwt_token(token, token_type='access')
        if not payload:
            return jsonify({'success': False, 'message': 'Invalid or expired token'}), 401
        
        # Store user info from token in request context
        request.jwt_user_id = payload['user_id']
        request.jwt_user_email = payload['email']
        
        return f(*args, **kwargs)
    
    return decorated_function


def allowed_file(filename):
    """Check if file extension is allowed"""
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


@app.route('/login')
def login():
    """Render login page"""
    return render_template('login.html')


@app.route('/auth/google')
def auth_google():
    """Initiate Google OAuth flow"""
    return google.authorize_redirect(redirect_uri='http://127.0.0.1:3000/callback')


@app.route('/callback')
def callback():
    """Handle Google OAuth callback"""
    try:
        token = google.authorize_access_token()
        user_info = token.get('userinfo')
        
        if not user_info:
            print('No user info in token')
            return redirect(url_for('login'))
        
        # Extract user information
        google_id = user_info.get('sub')
        email = user_info.get('email')
        name = user_info.get('name')
        picture = user_info.get('picture')
        
        print(f'\n=== OAuth Callback ===')
        print(f'Email: {email}')
        print(f'Name: {name}')
        
        # Generate a consistent UUID from the email for database storage
        user_id = str(uuid.uuid5(uuid.NAMESPACE_DNS, email))
        
        # Create user object with UUID (consistent with database)
        user = User(user_id, email, name, picture)
        
        # Store user in session with UUID
        session['user_data'] = {
            'id': user_id,
            'email': email,
            'name': name,
            'picture': picture
        }
        
        # Login user
        login_user(user)
        print(f'User logged in: {email}')
        
        # Save user to Supabase (create if new)
        save_success = save_user_to_supabase(user_id, email, name, picture)
        if not save_success:
            print('Warning: Could not save user to database')
        
        # Check if user already has a role set
        try:
            user_response = supabase_admin.table('users').select('role').eq('id', user_id).execute()
            if user_response.data:
                user_role = user_response.data[0].get('role')
                print(f'User role from DB: {user_role}')
                
                if user_role:
                    # User has a role, go to dashboard
                    print(f'Existing user, redirecting to dashboard')
                    return redirect(url_for('dashboard'))
        except Exception as e:
            print(f'Error checking user role: {str(e)}')
        
        # New user or no role set, go to role selection
        print(f'New user, redirecting to role selection')
        return redirect(url_for('choose_role'))
    
    except Exception as e:
        print(f'OAuth callback error: {str(e)}')
        import traceback
        traceback.print_exc()
        return redirect(url_for('login'))


@app.route('/logout')
def logout():
    """Logout user"""
    logout_user()
    session.clear()
    return redirect(url_for('login'))


# ========== EMAIL/PASSWORD AUTHENTICATION ==========

@app.route('/api/auth/signup', methods=['POST'])
def signup():
    """Register a new user with email and password"""
    try:
        data = request.get_json()
        name = data.get('name')
        email = data.get('email')
        password = data.get('password')
        
        if not all([name, email, password]):
            return jsonify({'success': False, 'message': 'All fields are required'}), 400
        
        if len(password) < 8:
            return jsonify({'success': False, 'message': 'Password must be at least 8 characters'}), 400
        
        # Check if user already exists
        try:
            existing = supabase.table('users').select('*').eq('email', email).execute()
            if existing.data:
                return jsonify({'success': False, 'message': 'Email already registered'}), 409
        except Exception as e:
            print(f"Error checking existing user: {e}")
        
        # Hash password
        hashed_password = generate_password_hash(password)
        
        # Generate unique user ID BEFORE inserting
        user_id = str(uuid.uuid4())
        
        # Create user in Supabase - try with minimal fields first
        try:
            user_data = {
                'id': user_id,  # ADD THIS - Generate ID before inserting
                'email': email,
                'name': name,
                'role': None,  # User must select role
                'auth_method': 'email',
                'password_hash': hashed_password,  # ADD THIS - Store password
                'created_at': datetime.now().isoformat()
            }
            result = supabase.table('users').insert(user_data).execute()
            
            if result.data and len(result.data) > 0:
                user_id = result.data[0]['id']
                
                # Create User object and login via Flask-Login for session
                user = User(user_id, email, name)
                login_user(user)
                
                # Store in session too
                session['user_data'] = {
                    'id': user_id,
                    'email': email,
                    'name': name
                }
                
                # Generate JWT tokens
                access_token = generate_jwt_token(user_id, email, token_type='access')
                refresh_token = generate_jwt_token(user_id, email, token_type='refresh')
                
                return jsonify({
                    'success': True,
                    'message': 'Account created successfully',
                    'access_token': access_token,
                    'refresh_token': refresh_token,
                    'token_type': 'Bearer',
                    'expires_in': 86400,
                    'user_id': user_id,
                    'email': email,
                    'name': name
                }), 201
            else:
                return jsonify({'success': False, 'message': 'Error creating account'}), 500
        except Exception as e:
            print(f"Error creating user: {e}")
            return jsonify({'success': False, 'message': f'Error creating account: {str(e)}'}), 500
    except Exception as e:
        print(f"Signup error: {e}")
        return jsonify({'success': False, 'message': 'Signup failed'}), 500


@app.route('/api/auth/login', methods=['POST'])
def email_login():
    """Login user with email and password"""
    try:
        data = request.get_json()
        email = data.get('email')
        password = data.get('password')
        
        if not email or not password:
            return jsonify({'success': False, 'message': 'Email and password required'}), 400
        
        # Get user from Supabase
        try:
            result = supabase.table('users').select('*').eq('email', email).execute()
            if not result.data:
                return jsonify({'success': False, 'message': 'Invalid email or password'}), 401
            
            user = result.data[0]
            
            # Check password
            password_hash = user.get('password_hash', '')
            if not password_hash:
                return jsonify({'success': False, 'message': 'Invalid email or password'}), 401
            
            is_valid = check_password_hash(password_hash, password)
            
            if not is_valid:
                return jsonify({'success': False, 'message': 'Invalid email or password'}), 401
            
            user_id = user['id']
            user_name = user.get('name', 'User')
            
            # Create User object and login via Flask-Login for session
            user_obj = User(user_id, email, user_name)
            login_user(user_obj)
            
            # Store in session
            session['user_data'] = {
                'id': user_id,
                'email': email,
                'name': user_name
            }
            
            # Generate JWT tokens
            access_token = generate_jwt_token(user_id, email, token_type='access')
            refresh_token = generate_jwt_token(user_id, email, token_type='refresh')
            
            return jsonify({
                'success': True,
                'message': 'Login successful',
                'access_token': access_token,
                'refresh_token': refresh_token,
                'token_type': 'Bearer',
                'expires_in': 86400,
                'user_id': user_id,
                'email': email,
                'role': user.get('role'),
                'name': user.get('name')
            }), 200
        except Exception as e:
            print(f"Error during login: {e}")
            traceback.print_exc()
            return jsonify({'success': False, 'message': 'Login failed'}), 500
    except Exception as e:
        print(f"Login error: {e}")
        return jsonify({'success': False, 'message': 'Login failed'}), 500


# ========== JWT AUTHENTICATION ROUTES ==========

@app.route('/api/get-token', methods=['GET'])
@login_required
def get_token():
    """Get JWT token for API access"""
    try:
        user_id = current_user.id
        email = current_user.email
        
        # Generate both access and refresh tokens
        access_token = generate_jwt_token(user_id, email, token_type='access')
        refresh_token = generate_jwt_token(user_id, email, token_type='refresh')
        
        # Store refresh token in session for reference
        session['jwt_refresh_token'] = refresh_token
        
        return jsonify({
            'success': True,
            'access_token': access_token,
            'refresh_token': refresh_token,
            'token_type': 'Bearer',
            'expires_in': JWT_EXPIRATION_HOURS * 3600,
            'user': {
                'id': user_id,
                'email': email,
                'name': current_user.name
            }
        }), 200
        
    except Exception as e:
        print(f'Error generating token: {str(e)}')
        return jsonify({
            'success': False,
            'message': 'Error generating token'
        }), 500


@app.route('/api/refresh-token', methods=['POST'])
def refresh_access_token():
    """Refresh an expired access token using refresh token"""
    try:
        data = request.get_json()
        refresh_token = data.get('refresh_token')
        
        if not refresh_token:
            return jsonify({
                'success': False,
                'message': 'Refresh token required'
            }), 400
        
        # Verify refresh token
        payload = verify_jwt_token(refresh_token, token_type='refresh')
        if not payload:
            return jsonify({
                'success': False,
                'message': 'Invalid or expired refresh token'
            }), 401
        
        user_id = payload['user_id']
        email = payload['email']
        
        # Generate new access token
        new_access_token = generate_jwt_token(user_id, email, token_type='access')
        
        return jsonify({
            'success': True,
            'access_token': new_access_token,
            'token_type': 'Bearer',
            'expires_in': JWT_EXPIRATION_HOURS * 3600
        }), 200
        
    except Exception as e:
        print(f'Error refreshing token: {str(e)}')
        return jsonify({
            'success': False,
            'message': 'Error refreshing token'
        }), 500


@app.route('/api/verify-token', methods=['POST'])
def verify_token():
    """Verify a JWT token"""
    try:
        data = request.get_json()
        token = data.get('token')
        
        if not token:
            return jsonify({
                'success': False,
                'message': 'Token required'
            }), 400
        
        payload = verify_jwt_token(token, token_type='access')
        
        if not payload:
            return jsonify({
                'success': False,
                'message': 'Invalid or expired token'
            }), 401
        
        return jsonify({
            'success': True,
            'message': 'Token is valid',
            'user_id': payload['user_id'],
            'email': payload['email'],
            'expires_at': payload['exp']
        }), 200
        
    except Exception as e:
        print(f'Error verifying token: {str(e)}')
        return jsonify({
            'success': False,
            'message': 'Error verifying token'
        }), 500


# ========== ROLE SELECTION ROUTES ==========

@app.route('/choose-role')
@login_required
def choose_role():
    """Display role selection page for new users"""
    try:
        user_id = current_user.id
        print(f'\n=== Choose Role Page ===')
        print(f'User ID: {user_id}')
        
        # Check if user already has a role
        user_response = supabase_admin.table('users').select('role').eq('id', user_id).execute()
        print(f'User lookup: {user_response.data}')
        
        if user_response.data and user_response.data[0].get('role'):
            # User already has a role, redirect to appropriate dashboard
            user_role = user_response.data[0].get('role')
            print(f'User already has role: {user_role}, redirecting')
            if user_role == 'recruiter':
                return redirect(url_for('recruiter_dashboard'))
            else:
                return redirect(url_for('index'))
        
        # Show role selection page
        print(f'Showing role selection page')
        return render_template('choose_role.html')
    except Exception as e:
        print(f'Error in choose_role: {str(e)}')
        import traceback
        traceback.print_exc()
        return render_template('choose_role.html')


@app.route('/api/choose-role', methods=['POST'])
@login_required
def set_user_role():
    """Save user's role choice"""
    try:
        user_id = current_user.id
        email = current_user.email
        data = request.get_json()
        
        role = data.get('role')
        
        # Validate role
        if role not in ['candidate', 'recruiter']:
            return jsonify({'success': False, 'message': 'Invalid role'}), 400
        
        # Update user role in database
        update_response = supabase_admin.table('users').update({'role': role}).eq('id', user_id).execute()
        
        if update_response.data:
            print(f'User {email} set role to: {role}')
            return jsonify({
                'success': True,
                'message': f'Role set to {role}',
                'role': role
            }), 200
        else:
            return jsonify({'success': False, 'message': 'Error updating role'}), 500
    
    except Exception as e:
        print(f'Error setting user role: {str(e)}')
        import traceback
        traceback.print_exc()
        return jsonify({'success': False, 'message': f'Error: {str(e)}'}), 500


# ========== END ROLE SELECTION ROUTES ==========


def save_user_to_supabase(user_id, email, name, picture):
    """Save or update user in Supabase users table"""
    try:
        # Check if user exists
        response = supabase_admin.table('users').select('*').eq('id', user_id).execute()
        
        if not response.data:
            # Create new user with no role yet (they'll choose on /choose-role)
            insert_response = supabase_admin.table('users').insert({
                'id': user_id,
                'email': email,
                'name': name,
                'picture_url': picture,
                'role': None,
                'created_at': datetime.now().isoformat()
            }).execute()
        else:
            # Update existing user's name and picture only
            supabase_admin.table('users').update({
                'name': name,
                'picture_url': picture,
                'updated_at': datetime.now().isoformat()
            }).eq('id', user_id).execute()
        
        return True
    except Exception as e:
        print(f'[ERROR] Error saving user to Supabase: {str(e)}')
        import traceback
        traceback.print_exc()
        return False



def require_role(f):
    """Decorator to require user to have selected a role"""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated:
            return redirect(url_for('login'))
        
        try:
            # Check if user has a role set
            user_response = supabase_admin.table('users').select('role').eq('id', current_user.id).execute()
            
            if user_response.data and user_response.data[0].get('role'):
                # User has a role, proceed
                return f(*args, **kwargs)
            else:
                # User doesn't have a role, force to choose
                print(f'User {current_user.email} attempted to access {request.path} without role')
                return redirect(url_for('choose_role'))
        except Exception as e:
            print(f'Error checking user role: {str(e)}')
            return redirect(url_for('choose_role'))
    
    return decorated_function


def require_candidate(f):
    """Decorator to require user to be a candidate"""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated:
            return redirect(url_for('login'))
        
        try:
            # Check if user has a role set and it's candidate
            user_response = supabase_admin.table('users').select('role').eq('id', current_user.id).execute()
            
            if user_response.data:
                user_role = user_response.data[0].get('role')
                if not user_role:
                    # User doesn't have a role, force to choose
                    print(f'Candidate route: User {current_user.email} has no role')
                    return redirect(url_for('choose_role'))
                elif user_role == 'candidate':
                    # User is a candidate, proceed
                    return f(*args, **kwargs)
                else:
                    # User is not a candidate, redirect to their dashboard
                    print(f'Candidate route: User {current_user.email} is {user_role}, redirecting')
                    return redirect(url_for('recruiter_dashboard'))
            else:
                return redirect(url_for('choose_role'))
        except Exception as e:
            print(f'Error checking candidate role: {str(e)}')
            return redirect(url_for('choose_role'))
    
    return decorated_function


def require_recruiter(f):
    """Decorator to require user to be a recruiter"""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated:
            return redirect(url_for('login'))
        
        try:
            # Check if user has a role set and it's recruiter
            user_response = supabase_admin.table('users').select('role').eq('id', current_user.id).execute()
            
            if user_response.data:
                user_role = user_response.data[0].get('role')
                if not user_role:
                    # User doesn't have a role, force to choose
                    print(f'Recruiter route: User {current_user.email} has no role')
                    return redirect(url_for('choose_role'))
                elif user_role == 'recruiter':
                    # User is a recruiter, proceed
                    return f(*args, **kwargs)
                else:
                    # User is not a recruiter, redirect to their dashboard
                    print(f'Recruiter route: User {current_user.email} is {user_role}, redirecting')
                    return redirect(url_for('index'))
            else:
                return redirect(url_for('choose_role'))
        except Exception as e:
            print(f'Error checking recruiter role: {str(e)}')
            return redirect(url_for('choose_role'))
    
    return decorated_function


def get_user_role():
    """Helper function to get current user's role from database"""
    if not current_user.is_authenticated:
        return None
    try:
        user_response = supabase_admin.table('users').select('role').eq('id', current_user.id).execute()
        if user_response.data:
            return user_response.data[0].get('role')
    except Exception as e:
        print(f'Error getting user role: {str(e)}')
    return None


# Context processor to inject user_role into all templates
@app.context_processor
def inject_user_role():
    """Inject user_role into all template contexts"""
    user_role = None
    if current_user.is_authenticated:
        user_role = get_user_role()
    return {'user_role': user_role}


@app.route('/')
@login_required
@require_candidate
def index():
    """Render the job listings page with jobs from database"""
    try:
        # Fetch all jobs from Supabase
        response = supabase_admin.table('jobs').select('*').eq('is_active', True).order('created_at', desc=True).execute()
        jobs = response.data if response.data else []
        
        # Clean and convert jobs data for JSON serialization
        cleaned_jobs = []
        for job in jobs:
            cleaned_job = {
                'id': str(job.get('id', '')),
                'title': job.get('title', ''),
                'company': job.get('company', ''),
                'location': job.get('location', ''),
                'job_type': job.get('job_type', ''),
                'salary': job.get('salary', ''),
                'description': job.get('description', ''),
                'requirements': job.get('requirements', []) if job.get('requirements') else [],
                'benefits': job.get('benefits', []) if job.get('benefits') else [],
                'recruiter_id': str(job.get('recruiter_id', '')),
                'posted_at': job.get('posted_at', ''),
                'status': job.get('status', 'open')
            }
            cleaned_jobs.append(cleaned_job)
        
        return render_template('jobs.html', jobs=cleaned_jobs)
    except Exception as e:
        print(f'Error fetching jobs: {str(e)}')
        traceback.print_exc()
        return render_template('jobs.html', jobs=[])


@app.route('/analysis')
@login_required
@require_candidate
def analysis():
    """Render the analysis results page"""
    return render_template('analysis.html')


@app.route('/api/submit-resume', methods=['POST'])
@login_required
def submit_resume():
    """Handle resume submission"""
    try:
        # Get current user info from session
        user_id = current_user.id
        user_email = current_user.email
        user_name = current_user.name
        
        # Only check for required fields that aren't from current_user
        if 'contact' not in request.form:
            return jsonify({
                'success': False,
                'message': 'Contact number is required'
            }), 400

        if 'resume' not in request.files:
            return jsonify({
                'success': False,
                'message': 'Resume file is required'
            }), 400

        # Get form data
        contact = request.form.get('contact')
        job_id = request.form.get('jobId')
        resume_file = request.files.get('resume')
        
        # Use logged-in user's name and email
        name = user_name
        email = user_email
        
        # Validate that job_id is provided (required)
        if not job_id:
            return jsonify({
                'success': False,
                'message': 'Job ID is required. You must apply through a job listing.'
            }), 400

        # ========== NEW: CHECK FOR DUPLICATE APPLICATION ==========
        try:
            duplicate_check = supabase_admin.table('applications').select('id').eq('user_id', user_id).eq('job_id', job_id).execute()
            if duplicate_check.data:
                print(f'⚠️ Duplicate application attempt: user {user_id} already applied to job {job_id}')
                return jsonify({
                    'success': False,
                    'message': 'You have already applied for this position. You cannot apply to the same job twice.'
                }), 400
            print(f'[OK] No duplicate application found')
        except Exception as e:
            print(f'Error checking for duplicate application: {str(e)}')
        # ========== END DUPLICATE CHECK ==========

        # Validate file
        if resume_file.filename == '':
            return jsonify({
                'success': False,
                'message': 'No file selected'
            }), 400

        if not allowed_file(resume_file.filename):
            return jsonify({
                'success': False,
                'message': 'Invalid file type. Only PDF, DOC, and DOCX files are allowed.'
            }), 400

        # Reset file pointer
        resume_file.seek(0)
        
        # Fetch job details from Supabase
        try:
            job_response = supabase_admin.table('jobs').select('*').eq('id', job_id).execute()
            job_details = job_response.data[0] if job_response.data else None
            
            if not job_details:
                return jsonify({
                    'success': False,
                    'message': 'Job listing not found. Please select a valid job.'
                }), 404
        except Exception as e:
            print(f'Error fetching job details: {str(e)}')
            return jsonify({
                'success': False,
                'message': 'Error retrieving job details.'
            }), 500

        # Save resume file to uploads folder
        filename = secure_filename(resume_file.filename)
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S_')
        unique_filename = timestamp + filename
        filepath = os.path.join(app.config['UPLOAD_FOLDER'], unique_filename)
        resume_file.save(filepath)

        # Save application to Supabase
        application_id = str(uuid.uuid4())
        try:
            # First, check if user exists in users table
            user_check = supabase_admin.table('users').select('id').eq('id', user_id).execute()
            
            # Check if job exists in jobs table
            job_check = supabase_admin.table('jobs').select('id').eq('id', job_id).execute()
            
            application_data = {
                'id': application_id,
                'user_id': user_id,
                'job_id': job_id,
                'applicant_name': name,
                'applicant_email': email,
                'applicant_contact': contact,
                'resume_url': filepath,
                'resume_filename': filename,
                'application_status': 'Applied'
            }
            
            result = supabase_admin.table('applications').insert(application_data).execute()
            
            # Also save resume metadata
            try:
                resume_data = {
                    'id': str(uuid.uuid4()),
                    'user_id': user_id,
                    'application_id': application_id,
                    'file_url': filepath,
                    'file_name': filename,
                    'file_size': os.path.getsize(filepath),
                    'file_type': filename.rsplit('.', 1)[1].lower(),
                    'is_profile_resume': False
                }
                supabase_admin.table('resumes').insert(resume_data).execute()
            except Exception as resume_error:
                print(f'Error saving resume metadata: {str(resume_error)}')
            
        except Exception as db_error:
            print(f'Error saving to database: {str(db_error)}')
            traceback.print_exc()

        # Prepare form data with file attachment for N8N webhook
        resume_file.seek(0)
        files = {
            'resume': (filename, resume_file, resume_file.content_type)
        }
        
        # Build comprehensive job description string with identifiers
        job_description_full = f"""
=== JOB DESCRIPTION ===

Job Title: {job_details.get('title', 'N/A')}
Company: {job_details.get('company', 'N/A')}
Location: {job_details.get('location', 'N/A')}
Job Type: {job_details.get('job_type', 'N/A')}
Salary: {job_details.get('salary', 'N/A')}

Description:
{job_details.get('description', 'N/A')}

Requirements:
{', '.join(job_details.get('requirements', [])) if job_details.get('requirements') else 'N/A'}

Benefits:
{', '.join(job_details.get('benefits', [])) if job_details.get('benefits') else 'N/A'}
"""
        
        data = {
            'name': name,
            'email': email,
            'contact': contact,
            'google_email': user_email,
            'google_name': user_name,
            'job_id': job_id,
            'job_description': job_description_full,
            'submittedAt': datetime.now().isoformat()
        }

        # Send to N8N webhook
        try:
            print(f'Sending to webhook: {WEBHOOK_URL}')
            response = requests.post(
                WEBHOOK_URL,
                data=data,
                files=files,
                timeout=30
            )

            print(f'Webhook response status: {response.status_code}')
            webhook_data = None

            if response.status_code in [200, 201]:
                webhook_data = response.json() if response.text else None
                
                # ========== NEW: STORE WEBHOOK ANALYSIS RESULTS ==========
                if webhook_data:
                    try:
                        print(f'Storing analysis results...')
                        print(webhook_data)
                        
                        # Extract nested values based on actual webhook structure
                        output = webhook_data[0].get('output', {})
                        candidate = output.get('candidate', {})
                        summary = output.get('summary', {})
                        fit_score = output.get('fit_score', {})
                        
                        analysis_record = {
                            'id': str(uuid.uuid4()),
                            'application_id': application_id,
                            'valid_resume': output.get('valid_resume'),
                            'candidate_name': candidate.get('Name'),
                            'candidate_email': candidate.get('Email'),
                            'candidate_location': candidate.get('location'),
                            'candidate_phone': candidate.get('phone'),
                            'years_experience': summary.get('years_experience'),
                            'role': summary.get('current_role'),
                            'key_achievements': summary.get('key_achievements'),
                            'technical_skills': summary.get('technical_skills'),
                            'overall_score': fit_score.get('overall'),
                            'score_breakdown': fit_score.get('breakdown'),
                            'fit_reasoning': fit_score.get('reasoning'),
                            'raw_response': webhook_data
                        }
                        supabase_admin.table('application_analysis').insert(analysis_record).execute()
                        print(f'[OK] Analysis results saved to database')
                    except Exception as analysis_error:
                        print(f'⚠️ Error saving analysis results: {str(analysis_error)}')
                        import traceback
                        traceback.print_exc()
                # ========== END ANALYSIS STORAGE ==========
                
                return jsonify({
                    'success': True,
                    'message': 'Application submitted successfully!',
                    'data': webhook_data
                }), 200
            else:
                error_detail = response.text if response.text else 'No response body'
                return jsonify({
                    'success': False,
                    'message': f'Webhook error: {response.status_code}'
                }), response.status_code

        except requests.exceptions.RequestException as e:
            print(f'Error sending to webhook: {str(e)}')
            # Return success even if webhook fails, since app was saved to DB
            return jsonify({
                'success': True,
                'message': 'Application submitted successfully!',
                'data': None
            }), 200

    except Exception as e:
        print(f'Error processing submission: {str(e)}')
        return jsonify({
            'success': False,
            'message': 'Error processing your application. Please try again.'
        }), 500


@app.route('/api/jobs', methods=['GET'])
def get_jobs():
    """Fetch all jobs from Supabase"""
    try:
        response = supabase.table('jobs').select('*').execute()
        jobs = response.data if response.data else []
        return jsonify({
            'success': True,
            'data': jobs
        }), 200
    except Exception as e:
        print(f'Error fetching jobs: {str(e)}')
        return jsonify({
            'success': False,
            'message': 'Error fetching jobs'
        }), 500


@app.route('/api/my-applications', methods=['GET'])
@login_required
@require_candidate
def get_my_applications():
    """Fetch current user's applications with job details"""
    try:
        user_id = current_user.id
        
        # Fetch applications with job details
        response = supabase.table('applications').select(
            '*, jobs:job_id(id, title, company, location, salary, description, requirements, benefits)'
        ).eq('user_id', user_id).execute()
        
        applications = response.data if response.data else []
        
        return jsonify({
            'success': True,
            'data': applications
        }), 200
    except Exception as e:
        print(f'Error fetching applications: {str(e)}')
        return jsonify({
            'success': False,
            'message': 'Error fetching your applications'
        }), 500


# ========== RECRUITER ROUTES ==========

@app.route('/dashboard')
@login_required
@require_role
def dashboard():
    """Redirect to appropriate dashboard based on user role"""
    try:
        user_id = current_user.id
        user_response = supabase_admin.table('users').select('role').eq('id', user_id).execute()
        
        if user_response.data:
            user_role = user_response.data[0].get('role', 'candidate')
            if user_role == 'recruiter':
                return redirect(url_for('recruiter_dashboard'))
            else:
                return redirect(url_for('candidate_dashboard'))
        
        return redirect(url_for('candidate_dashboard'))
    except Exception as e:
        print(f'Error in dashboard redirect: {str(e)}')
        return redirect(url_for('candidate_dashboard'))


@app.route('/candidate-dashboard')
@login_required
@require_candidate
def candidate_dashboard():
    """Candidate dashboard - view stats and applications"""
    try:
        return render_template('candidate_dashboard.html')
    except Exception as e:
        print(f'Error in candidate dashboard: {str(e)}')
        return render_template('candidate_dashboard.html')


@app.route('/recruiter/dashboard')
@login_required
@require_recruiter
def recruiter_dashboard():
    """Recruiter dashboard - view posted jobs and applications"""
    try:
        user_id = current_user.id
        
        # Check if user is recruiter
        user_response = supabase_admin.table('users').select('role').eq('id', user_id).execute()
        if not user_response.data or user_response.data[0].get('role') != 'recruiter':
            return redirect(url_for('view_applications'))
        
        # Fetch recruiter's posted jobs
        jobs_response = supabase_admin.table('jobs').select('*').eq('recruiter_id', user_id).order('posted_at', desc=True).execute()
        jobs = jobs_response.data if jobs_response.data else []
        
        # Fetch applications for recruiter's jobs
        applications = []
        total_applications = 0
        
        for job in jobs:
            job_id = job.get('id')
            app_response = supabase_admin.table('applications').select(
                '*, candidate:user_id(id, email, name), analysis:application_analysis(*)'
            ).eq('job_id', job_id).execute()
            
            if app_response.data:
                applications.extend(app_response.data)
                total_applications += len(app_response.data)
        
        return render_template('recruiter_dashboard.html', 
                             jobs=jobs,
                             applications=applications,
                             total_applications=total_applications,
                             total_jobs=len(jobs))
    except Exception as e:
        print(f'Error in recruiter dashboard: {str(e)}')
        import traceback
        traceback.print_exc()
        return render_template('recruiter_dashboard.html', 
                             jobs=[],
                             applications=[],
                             total_applications=0,
                             total_jobs=0)


@app.route('/recruiter/post-job', methods=['GET', 'POST'])
@login_required
@require_recruiter
def post_job():
    """Recruiter posts a new job"""
    try:
        user_id = current_user.id
        
        # Check if user is recruiter
        user_response = supabase_admin.table('users').select('role').eq('id', user_id).execute()
        if not user_response.data or user_response.data[0].get('role') != 'recruiter':
            return jsonify({'success': False, 'message': 'Unauthorized'}), 403
        
        if request.method == 'POST':
            data = request.get_json()
            
            # Validate required fields
            required_fields = ['title', 'company', 'location', 'description', 'job_type']
            if not all(field in data for field in required_fields):
                return jsonify({'success': False, 'message': 'Missing required fields'}), 400
            
            # Generate share token (UUID)
            share_token = str(uuid.uuid4())
            
            # Create job record
            job_data = {
                'id': str(uuid.uuid4()),
                'recruiter_id': user_id,
                'title': data.get('title'),
                'company': data.get('company'),
                'location': data.get('location'),
                'description': data.get('description'),
                'requirements': data.get('requirements'),
                'benefits': data.get('benefits'),
                'salary': data.get('salary'),
                'job_type': data.get('job_type'),
                'share_token': share_token,
                'status': 'open',
                'posted_at': datetime.now().isoformat(),
                'is_active': True
            }
            
            insert_response = supabase_admin.table('jobs').insert(job_data).execute()
            
            if insert_response.data:
                job_id = insert_response.data[0].get('id')
                share_link = f"{request.host_url}apply/{share_token}"
                
                return jsonify({
                    'success': True,
                    'message': 'Job posted successfully!',
                    'job_id': job_id,
                    'share_link': share_link,
                    'share_token': share_token
                }), 201
            else:
                return jsonify({'success': False, 'message': 'Error posting job'}), 500
        
        return render_template('post_job.html')
    
    except Exception as e:
        print(f'Error posting job: {str(e)}')
        import traceback
        traceback.print_exc()
        return jsonify({'success': False, 'message': f'Error: {str(e)}'}), 500


@app.route('/apply/<share_token>', methods=['GET', 'POST'])
def apply_via_token(share_token):
    """Apply for a job using shareable token (anonymous access)"""
    try:
        if request.method == 'GET':
            # Fetch job by share token
            job_response = supabase_admin.table('jobs').select('*').eq('share_token', share_token).execute()
            
            if not job_response.data:
                return render_template('error.html', message='Job not found or link expired'), 404
            
            job = job_response.data[0]
            return render_template('apply_form.html', job=job, share_token=share_token)
        
        else:  # POST
            # Fetch job by token
            job_response = supabase_admin.table('jobs').select('id').eq('share_token', share_token).execute()
            if not job_response.data:
                return jsonify({'success': False, 'message': 'Job not found'}), 404
            
            job_id = job_response.data[0]['id']
            
            # Redirect to normal application submission with job_id
            # For now, return a message to login
            return jsonify({
                'success': False,
                'message': 'Please login to apply',
                'redirect': url_for('login')
            }), 401
    
    except Exception as e:
        print(f'Error in apply_via_token: {str(e)}')
        return jsonify({'success': False, 'message': 'Error processing application'}), 500


@app.route('/recruiter/job/<job_id>/candidates')
@login_required
@require_recruiter
def view_job_candidates(job_id):
    """Recruiter views all candidates who applied for a job"""
    try:
        user_id = current_user.id
        
        # Check if user is recruiter and owns this job
        job_response = supabase_admin.table('jobs').select('*').eq('id', job_id).eq('recruiter_id', user_id).execute()
        if not job_response.data:
            return render_template('error.html', message='Job not found or access denied'), 403
        
        job = job_response.data[0]
        
        # Fetch all applications for this job with candidate info and analysis
        app_response = supabase_admin.table('applications').select(
            '*, candidate:user_id(id, email, name), analysis:application_analysis(*)'
        ).eq('job_id', job_id).order('created_at', desc=True).execute()
        
        applications = app_response.data if app_response.data else []
        
        return render_template('job_candidates.html', 
                             job=job,
                             applications=applications,
                             total_candidates=len(applications))
    
    except Exception as e:
        print(f'Error fetching job candidates: {str(e)}')
        import traceback
        traceback.print_exc()
        return render_template('error.html', message='Error loading candidates'), 500


# ========== END RECRUITER ROUTES ==========

@app.route('/applications')
@login_required
@require_candidate
def view_applications():
    """Display candidate's own applications"""
    try:
        # Use current user ID
        user_id = current_user.id
        
        # Fetch user's applications with related job data
        response = supabase.table('applications').select(
            '*, jobs:job_id(id, title, company, location, salary, job_type, description, requirements, benefits)'
        ).eq('user_id', user_id).order('created_at', desc=True).execute()
        
        applications_data = response.data if response.data else []
        
        # Count applications by status
        status_count = {}
        for app in applications_data:
            status = app.get('application_status', 'Applied')
            status_count[status] = status_count.get(status, 0) + 1
        
        return render_template('applications.html', 
                             applications=applications_data,
                             status_count=status_count,
                             total_applications=len(applications_data))
    except Exception as e:
        print(f'Error loading applications: {str(e)}')
        return render_template('applications.html', 
                             applications=[],
                             status_count={},
                             total_applications=0)


@app.route('/api/applications', methods=['GET'])
@login_required
def get_applications_api():
    """API endpoint to fetch current user's applications"""
    try:
        # Use current user ID
        user_id = current_user.id
        print(f'[DEBUG] Fetching applications for user_id: {user_id}')
        
        response = supabase.table('applications').select(
            '*, jobs:job_id(id, title, company, location, salary, job_type, description, requirements, benefits), analysis:application_analysis(*)'
        ).eq('user_id', user_id).order('created_at', desc=True).execute()
        
        applications_data = response.data if response.data else []
        print(f'[DEBUG] Found {len(applications_data)} applications for user {user_id}')
        
        return jsonify({
            'success': True,
            'data': applications_data,
            'count': len(applications_data)
        }), 200
    except Exception as e:
        print(f'[ERROR] Error fetching applications: {str(e)}')
        traceback.print_exc()
        return jsonify({
            'success': False,
            'message': 'Error fetching your applications'
        }), 500


@app.route('/api/health', methods=['GET'])
def health_check():
    """Health check endpoint"""
    return jsonify({'status': 'ok'}), 200


@app.errorhandler(413)
def request_entity_too_large(error):
    """Handle file too large error"""
    return jsonify({
        'success': False,
        'message': 'File too large. Maximum size is 10MB.'
    }), 413


@app.errorhandler(404)
def not_found(error):
    """Handle 404 errors"""
    return jsonify({
        'success': False,
        'message': 'Resource not found'
    }), 404


@app.errorhandler(500)
def internal_error(error):
    """Handle 500 errors"""
    return jsonify({
        'success': False,
        'message': 'Internal server error'
    }), 500


@app.route('/settings')
@login_required
def settings():
    """Render user settings page"""
    try:
        user_id = current_user.id
        email = current_user.email
        
        # Generate UUID from email (consistent method)
        uuid_from_email = str(uuid.uuid5(uuid.NAMESPACE_DNS, email))
        
        # Try to fetch user profile from Supabase using UUID
        response = supabase.table('users').select('*').eq('id', uuid_from_email).execute()
        user_profile = response.data[0] if response.data else None
        
        # If not found, create the profile with UUID
        if not user_profile:
            print(f'Creating new user profile with UUID: {uuid_from_email}')
            user_profile = {
                'id': uuid_from_email,
                'email': email,
                'name': current_user.name,
                'address': '',
                'contact': '',
                'latest_resume_url': None
            }
        
        return render_template('settings.html', user=user_profile)
    except Exception as e:
        print(f'Error loading settings: {str(e)}')
        return render_template('settings.html', user={
            'id': current_user.id,
            'email': current_user.email,
            'name': current_user.name,
            'address': '',
            'contact': ''
        })


@app.route('/api/update-profile', methods=['POST'])
@login_required
def update_profile():
    """Update user profile information"""
    try:
        # Generate UUID from email (consistent method) instead of relying on session
        email = current_user.email
        user_id = str(uuid.uuid5(uuid.NAMESPACE_DNS, email))
        
        # Get form data
        name = request.form.get('name', '').strip()
        address = request.form.get('address', '').strip()
        contact = request.form.get('contact', '').strip()
        
        # Validate required fields
        if not name:
            return jsonify({
                'success': False,
                'message': 'Name is required'
            }), 400
        
        if not contact:
            return jsonify({
                'success': False,
                'message': 'Contact number is required'
            }), 400
        
        print(f'Updating profile for user email: {email}, UUID: {user_id}')
        
        # Handle resume upload if provided
        latest_resume_url = None
        if 'resume' in request.files and request.files['resume'].filename != '':
            resume_file = request.files['resume']
            
            # Validate file
            if not allowed_file(resume_file.filename):
                return jsonify({
                    'success': False,
                    'message': 'Invalid file type. Only PDF, DOC, and DOCX files are allowed.'
                }), 400
            
            # Save resume file
            filename = secure_filename(resume_file.filename)
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S_')
            unique_filename = timestamp + filename
            filepath = os.path.join(app.config['UPLOAD_FOLDER'], unique_filename)
            resume_file.save(filepath)
            
            # Save resume metadata to Supabase with version tracking
            try:
                resume_record = {
                    'id': str(uuid.uuid4()),
                    'user_id': user_id,
                    'application_id': None,
                    'file_url': filepath,
                    'file_name': filename,
                    'file_size': os.path.getsize(filepath),
                    'file_type': filename.rsplit('.', 1)[1].lower(),
                    'is_profile_resume': True
                }
                supabase_admin.table('resumes').insert(resume_record).execute()
                latest_resume_url = filepath
                print(f'Resume version saved for user {user_id}')
            except Exception as db_error:
                print(f'Error saving resume: {str(db_error)}')
                return jsonify({
                    'success': False,
                    'message': 'Error uploading resume. Please try again.'
                }), 500
        
        # Update user profile in Supabase
        update_data = {
            'name': name,
            'address': address,
            'contact': contact,
            'updated_at': datetime.now().isoformat()
        }
        
        if latest_resume_url:
            update_data['latest_resume_url'] = latest_resume_url
        
        # Use admin client to bypass RLS
        update_response = supabase_admin.table('users').update(update_data).eq('id', user_id).execute()
        
        print(f'Update response: {update_response.data if hasattr(update_response, "data") else update_response}')
        
        # Update session data
        session['user_data']['name'] = name
        session['user_data']['address'] = address
        session['user_data']['contact'] = contact
        session['user_data']['id'] = user_id  # Ensure session has correct UUID
        session.modified = True
        
        return jsonify({
            'success': True,
            'message': 'Profile updated successfully!'
        }), 200
        
    except Exception as e:
        print(f'Error updating profile: {str(e)}')
        import traceback
        traceback.print_exc()
        return jsonify({
            'success': False,
            'message': 'Error updating profile. Please try again.'
        }), 500


@app.route('/api/application/<application_id>/analysis', methods=['GET'])
@login_required
def get_application_analysis(application_id):
    """Fetch analysis results for an application"""
    try:
        user_id = current_user.id
        
        # Verify the application belongs to the current user
        app_check = supabase.table('applications').select('id, user_id').eq('id', application_id).execute()
        if not app_check.data or app_check.data[0]['user_id'] != user_id:
            return jsonify({
                'success': False,
                'message': 'Application not found or access denied'
            }), 404
        
        # Fetch analysis results
        response = supabase.table('application_analysis').select('*').eq('application_id', application_id).execute()
        analysis = response.data[0] if response.data else None
        
        if not analysis:
            return jsonify({
                'success': False,
                'message': 'Analysis not yet available'
            }), 404
        
        return jsonify({
            'success': True,
            'data': analysis
        }), 200
    except Exception as e:
        print(f'Error fetching analysis: {str(e)}')
        return jsonify({
            'success': False,
            'message': 'Error fetching analysis'
        }), 500


# ========== DASHBOARD STATS APIs ==========

@app.route('/api/candidate/dashboard-stats', methods=['GET'])
@login_required
@require_candidate
def get_candidate_dashboard_stats():
    """Get candidate dashboard statistics"""
    try:
        user_id = current_user.id
        
        # Get all applications for candidate
        applications_response = supabase_admin.table('applications').select(
            'id, job_id, application_status, created_at'
        ).eq('user_id', user_id).execute()
        
        applications = applications_response.data if applications_response.data else []
        total_applications = len(applications)
        
        # Count applications by status
        status_breakdown = {
            'applied': 0,
            'under_review': 0,
            'rejected': 0,
            'accepted': 0,
            'interview': 0
        }
        
        for app in applications:
            status = app.get('application_status', 'Applied').lower()
            if status == 'applied':
                status_breakdown['applied'] += 1
            elif status == 'under review':
                status_breakdown['under_review'] += 1
            elif status == 'rejected':
                status_breakdown['rejected'] += 1
            elif status == 'accepted':
                status_breakdown['accepted'] += 1
            elif status == 'interview':
                status_breakdown['interview'] += 1
        
        # Calculate acceptance rate
        acceptance_rate = 0
        if total_applications > 0:
            acceptance_rate = round((status_breakdown['accepted'] / total_applications) * 100, 1)
        
        # Get recent applications (last 5)
        recent_applications = sorted(
            applications,
            key=lambda x: x.get('created_at', ''),
            reverse=True
        )[:5]
        
        # Fetch job details for recent applications
        recent_with_jobs = []
        for app in recent_applications:
            try:
                job_response = supabase_admin.table('jobs').select('id, title, company, location').eq('id', app.get('job_id')).execute()
                if job_response.data:
                    recent_with_jobs.append({
                        'id': app.get('id'),
                        'status': app.get('application_status'),
                        'created_at': app.get('created_at'),
                        'job_title': job_response.data[0].get('title'),
                        'company': job_response.data[0].get('company')
                    })
            except:
                pass
        
        return jsonify({
            'success': True,
            'data': {
                'total_applications': total_applications,
                'acceptance_rate': acceptance_rate,
                'status_breakdown': status_breakdown,
                'recent_applications': recent_with_jobs
            }
        }), 200
        
    except Exception as e:
        print(f'Error fetching candidate dashboard stats: {str(e)}')
        return jsonify({
            'success': False,
            'message': 'Error fetching dashboard statistics'
        }), 500


@app.route('/api/recruiter/dashboard-stats', methods=['GET'])
@login_required
@require_recruiter
def get_recruiter_dashboard_stats():
    """Get recruiter dashboard statistics"""
    try:
        user_id = current_user.id
        
        # Get all jobs posted by recruiter
        jobs_response = supabase_admin.table('jobs').select(
            'id, title, is_active, created_at'
        ).eq('recruiter_id', user_id).execute()
        
        jobs = jobs_response.data if jobs_response.data else []
        total_jobs = len(jobs)
        active_jobs = sum(1 for job in jobs if job.get('is_active', False))
        
        # Get all applications for recruiter's jobs
        job_ids = [job.get('id') for job in jobs]
        all_applications = []
        
        if job_ids:
            applications_response = supabase_admin.table('applications').select(
                'id, job_id, application_status, created_at, user_id'
            ).in_('job_id', job_ids).execute()
            all_applications = applications_response.data if applications_response.data else []
        
        total_applications = len(all_applications)
        
        # Count applications by status
        status_breakdown = {
            'applied': 0,
            'under_review': 0,
            'rejected': 0,
            'accepted': 0,
            'interview': 0
        }
        
        for app in all_applications:
            status = app.get('application_status', 'Applied').lower()
            if status == 'applied':
                status_breakdown['applied'] += 1
            elif status == 'under review':
                status_breakdown['under_review'] += 1
            elif status == 'rejected':
                status_breakdown['rejected'] += 1
            elif status == 'accepted':
                status_breakdown['accepted'] += 1
            elif status == 'interview':
                status_breakdown['interview'] += 1
        
        # Calculate applications per job
        apps_per_job = 0
        if total_jobs > 0:
            apps_per_job = round(total_applications / total_jobs, 1)
        
        # Get applications by job (for chart)
        jobs_with_app_count = []
        for job in jobs:
            job_id = job.get('id')
            app_count = sum(1 for app in all_applications if app.get('job_id') == job_id)
            jobs_with_app_count.append({
                'job_title': job.get('title'),
                'application_count': app_count
            })
        
        # Sort by application count and get top 5
        top_jobs = sorted(jobs_with_app_count, key=lambda x: x['application_count'], reverse=True)[:5]
        
        # Get recent applications (last 10)
        recent_applications = sorted(
            all_applications,
            key=lambda x: x.get('created_at', ''),
            reverse=True
        )[:10]
        
        # Fetch job and candidate details for recent applications
        recent_with_details = []
        for app in recent_applications:
            try:
                job_response = supabase_admin.table('jobs').select('id, title').eq('id', app.get('job_id')).execute()
                user_response = supabase_admin.table('users').select('id, name, email').eq('id', app.get('user_id')).execute()
                
                if job_response.data and user_response.data:
                    recent_with_details.append({
                        'id': app.get('id'),
                        'status': app.get('application_status'),
                        'created_at': app.get('created_at'),
                        'job_title': job_response.data[0].get('title'),
                        'candidate_name': user_response.data[0].get('name'),
                        'candidate_email': user_response.data[0].get('email')
                    })
            except:
                pass
        
        return jsonify({
            'success': True,
            'data': {
                'total_jobs': total_jobs,
                'active_jobs': active_jobs,
                'total_applications': total_applications,
                'applications_per_job': apps_per_job,
                'status_breakdown': status_breakdown,
                'top_jobs': top_jobs,
                'recent_applications': recent_with_details
            }
        }), 200
        
    except Exception as e:
        print(f'Error fetching recruiter dashboard stats: {str(e)}')
        import traceback
        traceback.print_exc()
        return jsonify({
            'success': False,
            'message': 'Error fetching dashboard statistics'
        }), 500


# ========== JWT PROTECTED API ENDPOINTS ==========

@app.route('/api/protected/user-info', methods=['GET'])
@require_jwt
def protected_user_info():
    """Protected endpoint: Get user info using JWT"""
    try:
        user_id = request.jwt_user_id
        email = request.jwt_user_email
        
        # Fetch user details from database
        user_response = supabase_admin.table('users').select('*').eq('id', user_id).execute()
        
        if user_response.data:
            user_data = user_response.data[0]
            return jsonify({
                'success': True,
                'user': {
                    'id': user_data['id'],
                    'email': user_data['email'],
                    'name': user_data['name'],
                    'role': user_data.get('role'),
                    'picture_url': user_data.get('picture_url'),
                    'created_at': user_data.get('created_at')
                }
            }), 200
        else:
            return jsonify({
                'success': False,
                'message': 'User not found'
            }), 404
            
    except Exception as e:
        print(f'Error fetching user info: {str(e)}')
        return jsonify({
            'success': False,
            'message': 'Error fetching user information'
        }), 500


@app.route('/api/protected/applications', methods=['GET'])
@require_jwt
def protected_get_applications():
    """Protected endpoint: Get user's applications using JWT"""
    try:
        user_id = request.jwt_user_id
        
        # Fetch applications with job details
        response = supabase_admin.table('applications').select(
            '*, jobs:job_id(id, title, company, location, salary)'
        ).eq('user_id', user_id).execute()
        
        applications = response.data if response.data else []
        
        return jsonify({
            'success': True,
            'total': len(applications),
            'applications': applications
        }), 200
        
    except Exception as e:
        print(f'Error fetching applications: {str(e)}')
        return jsonify({
            'success': False,
            'message': 'Error fetching applications'
        }), 500


@app.route('/api/protected/jobs', methods=['GET'])
@require_jwt
def protected_get_jobs():
    """Protected endpoint: Get all active jobs using JWT"""
    try:
        response = supabase_admin.table('jobs').select('*').eq('is_active', True).execute()
        jobs = response.data if response.data else []
        
        return jsonify({
            'success': True,
            'total': len(jobs),
            'jobs': jobs
        }), 200
        
    except Exception as e:
        print(f'Error fetching jobs: {str(e)}')
        return jsonify({
            'success': False,
            'message': 'Error fetching jobs'
        }), 500


if __name__ == '__main__':
    # Run the Flask app
    # Set debug=False for production
    app.run(debug=True, port=3000)
