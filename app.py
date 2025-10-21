from flask import Flask, render_template, request, jsonify, session, redirect, url_for
from flask_cors import CORS
from werkzeug.security import generate_password_hash, check_password_hash
import os
import json
from datetime import datetime
import uuid

from models import db, User, Course, Instructor, Enrollment, Order, Admin

app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', 'your-secret-key-here')

# Enable CORS for all routes
CORS(app)

# Configure the app BEFORE initializing the database
app.config['SQLALCHEMY_DATABASE_URI'] = os.environ.get('DATABASE_URL') or 'sqlite:///edumaster.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

# Initialize database
db.init_app(app)

# Create tables if they don't exist
with app.app_context():
    db.create_all()

# Helper functions
def login_required(f):
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            return jsonify({'error': 'Authentication required'}), 401
        return f(*args, **kwargs)
    decorated_function.__name__ = f.__name__
    return decorated_function

def admin_required(f):
    def decorated_function(*args, **kwargs):
        if 'admin_id' not in session:
            return jsonify({'error': 'Admin authentication required'}), 401
        return f(*args, **kwargs)
    decorated_function.__name__ = f.__name__
    return decorated_function

# Routes
@app.route('/')
def index():
    return render_template('index.html')

# User Authentication
@app.route('/api/login', methods=['POST'])
def login():
    data = request.get_json()
    email = data.get('email')
    password = data.get('password')
    
    if not email or not password:
        return jsonify({'error': 'Email and password are required'}), 400
    
    user = User.query.filter_by(email=email).first()
    
    if user and check_password_hash(user.password, password):
        session['user_id'] = user.id
        return jsonify({
            'message': 'Login successful',
            'user': {
                'id': user.id,
                'name': user.name,
                'email': user.email,
                'role': user.role
            }
        })
    
    return jsonify({'error': 'Invalid email or password'}), 401

@app.route('/api/signup', methods=['POST'])
def signup():
    data = request.get_json()
    name = data.get('name')
    email = data.get('email')
    password = data.get('password')
    
    if not name or not email or not password:
        return jsonify({'error': 'Name, email, and password are required'}), 400
    
    # Check if user already exists
    if User.query.filter_by(email=email).first():
        return jsonify({'error': 'User with this email already exists'}), 400
    
    # Create new user
    hashed_password = generate_password_hash(password)
    new_user = User(
        name=name,
        email=email,
        password=hashed_password,
        role='student'
    )
    
    db.session.add(new_user)
    db.session.commit()
    
    return jsonify({
        'message': 'Account created successfully',
        'user': {
            'id': new_user.id,
            'name': new_user.name,
            'email': new_user.email,
            'role': new_user.role
        }
    }), 201

@app.route('/api/logout', methods=['POST'])
def logout():
    session.pop('user_id', None)
    session.pop('admin_id', None)
    return jsonify({'message': 'Logged out successfully'})

@app.route('/api/profile')
@login_required
def get_profile():
    user_id = session['user_id']
    user = User.query.get(user_id)
    
    if not user:
        return jsonify({'error': 'User not found'}), 404
    
    # Get user's enrolled courses
    enrollments = Enrollment.query.filter_by(user_id=user_id).all()
    enrolled_courses = []
    
    for enrollment in enrollments:
        course = Course.query.get(enrollment.course_id)
        if course:
            enrolled_courses.append({
                'id': course.id,
                'title': course.title,
                'instructor': course.instructor,
                'progress': enrollment.progress
            })
    
    return jsonify({
        'user': {
            'id': user.id,
            'name': user.name,
            'email': user.email,
            'phone': user.phone,
            'role': user.role,
            'joined': user.joined_date.strftime('%Y-%m-%d'),
            'last_login': user.last_login.strftime('%Y-%m-%d') if user.last_login else None
        },
        'stats': {
            'courses': len(enrolled_courses),
            'lessons': sum(e.progress for e in enrollments),
            'certificates': len([e for e in enrollments if e.progress >= 100])
        },
        'enrolled_courses': enrolled_courses
    })

@app.route('/api/profile', methods=['PUT'])
@login_required
def update_profile():
    user_id = session['user_id']
    user = User.query.get(user_id)
    
    if not user:
        return jsonify({'error': 'User not found'}), 404
    
    data = request.get_json()
    
    if 'name' in data:
        user.name = data['name']
    if 'phone' in data:
        user.phone = data['phone']
    if 'password' in data and data['password']:
        user.password = generate_password_hash(data['password'])
    
    user.last_login = datetime.utcnow()
    db.session.commit()
    
    return jsonify({'message': 'Profile updated successfully'})

# Courses
@app.route('/api/courses', methods=['GET'])
def get_courses():
    # Get query parameters for filtering and sorting
    category = request.args.get('category')
    level = request.args.get('level')
    sort_by = request.args.get('sort', 'default')
    
    query = Course.query
    
    # Apply filters
    if category:
        query = query.filter_by(category=category)
    if level:
        query = query.filter_by(level=level)
    
    # Apply sorting
    if sort_by == 'price-low':
        query = query.order_by(Course.price.asc())
    elif sort_by == 'price-high':
        query = query.order_by(Course.price.desc())
    elif sort_by == 'rating':
        query = query.order_by(Course.rating.desc())
    elif sort_by == 'popular':
        query = query.order_by(Course.students.desc())
    
    courses = query.all()
    
    return jsonify({
        'courses': [{
            'id': course.id,
            'title': course.title,
            'instructor': course.instructor,
            'category': course.category,
            'level': course.level,
            'students': course.students,
            'rating': course.rating,
            'price': course.price,
            'image': course.image,
            'description': course.description
        } for course in courses]
    })

@app.route('/api/courses/<int:course_id>', methods=['GET'])
def get_course(course_id):
    course = Course.query.get(course_id)
    
    if not course:
        return jsonify({'error': 'Course not found'}), 404
    
    # Get instructor details
    instructor = Instructor.query.get(course.instructor_id)
    
    return jsonify({
        'course': {
            'id': course.id,
            'title': course.title,
            'instructor': {
                'id': instructor.id if instructor else None,
                'name': instructor.name if instructor else course.instructor,
                'bio': instructor.bio if instructor else None,
                'image': instructor.image if instructor else None
            },
            'category': course.category,
            'level': course.level,
            'students': course.students,
            'rating': course.rating,
            'price': course.price,
            'image': course.image,
            'description': course.description,
            'duration': course.duration,
            'lessons': course.lessons
        }
    })

@app.route('/api/courses/enroll', methods=['POST'])
@login_required
def enroll_course():
    data = request.get_json()
    course_id = data.get('course_id')
    
    if not course_id:
        return jsonify({'error': 'Course ID is required'}), 400
    
    user_id = session['user_id']
    
    # Check if course exists
    course = Course.query.get(course_id)
    if not course:
        return jsonify({'error': 'Course not found'}), 404
    
    # Check if user is already enrolled
    existing_enrollment = Enrollment.query.filter_by(
        user_id=user_id, 
        course_id=course_id
    ).first()
    
    if existing_enrollment:
        return jsonify({'error': 'User is already enrolled in this course'}), 400
    
    # Create new enrollment
    new_enrollment = Enrollment(
        user_id=user_id,
        course_id=course_id,
        progress=0,
        enrolled_date=datetime.utcnow()
    )
    
    db.session.add(new_enrollment)
    db.session.commit()
    
    return jsonify({'message': 'Enrolled in course successfully'})

@app.route('/api/my-courses', methods=['GET'])
@login_required
def get_my_courses():
    user_id = session['user_id']
    
    enrollments = Enrollment.query.filter_by(user_id=user_id).all()
    enrolled_courses = []
    
    for enrollment in enrollments:
        course = Course.query.get(enrollment.course_id)
        if course:
            enrolled_courses.append({
                'id': course.id,
                'title': course.title,
                'instructor': course.instructor,
                'category': course.category,
                'level': course.level,
                'students': course.students,
                'rating': course.rating,
                'price': course.price,
                'image': course.image,
                'description': course.description,
                'progress': enrollment.progress,
                'enrolled_date': enrollment.enrolled_date.strftime('%Y-%m-%d')
            })
    
    return jsonify({'courses': enrolled_courses})

@app.route('/api/my-courses/<int:course_id>', methods=['DELETE'])
@login_required
def unenroll_course(course_id):
    user_id = session['user_id']
    
    enrollment = Enrollment.query.filter_by(
        user_id=user_id, 
        course_id=course_id
    ).first()
    
    if not enrollment:
        return jsonify({'error': 'User is not enrolled in this course'}), 404
    
    db.session.delete(enrollment)
    db.session.commit()
    
    return jsonify({'message': 'Unenrolled from course successfully'})

# Instructors
@app.route('/api/instructors', methods=['GET'])
def get_instructors():
    instructors = Instructor.query.all()
    
    return jsonify({
        'instructors': [{
            'id': instructor.id,
            'name': instructor.name,
            'title': instructor.title,
            'bio': instructor.bio,
            'image': instructor.image,
            'courses': instructor.courses,
            'students': instructor.students,
            'rating': instructor.rating
        } for instructor in instructors]
    })

# Admin Authentication
@app.route('/api/admin/login', methods=['POST'])
def admin_login():
    data = request.get_json()
    username = data.get('username')
    password = data.get('password')
    
    if not username or not password:
        return jsonify({'error': 'Username and password are required'}), 400
    
    admin = Admin.query.filter_by(username=username).first()
    
    if admin and check_password_hash(admin.password, password):
        session['admin_id'] = admin.id
        return jsonify({
            'message': 'Admin login successful',
            'admin': {
                'id': admin.id,
                'username': admin.username,
                'role': admin.role
            }
        })
    
    return jsonify({'error': 'Invalid admin credentials'}), 401

# Admin Dashboard
@app.route('/api/admin/dashboard', methods=['GET'])
@admin_required
def admin_dashboard():
    # Get basic stats
    total_courses = Course.query.count()
    total_students = User.query.filter_by(role='student').count()
    total_instructors = Instructor.query.count()
    total_orders = Order.query.count()
    
    # Calculate revenue (mock data)
    revenue = sum(order.amount for order in Order.query.all())
    
    # Get recent orders
    recent_orders = Order.query.order_by(Order.created_date.desc()).limit(5).all()
    
    # Get popular courses
    popular_courses = Course.query.order_by(Course.students.desc()).limit(5).all()
    
    return jsonify({
        'stats': {
            'total_courses': total_courses,
            'total_students': total_students,
            'total_instructors': total_instructors,
            'total_orders': total_orders,
            'revenue': float(revenue)
        },
        'recent_orders': [{
            'id': order.id,
            'customer': order.customer_name,
            'amount': float(order.amount),
            'status': order.status,
            'date': order.created_date.strftime('%Y-%m-%d')
        } for order in recent_orders],
        'popular_courses': [{
            'id': course.id,
            'title': course.title,
            'students': course.students,
            'revenue': float(course.price * course.students)
        } for course in popular_courses]
    })

# Admin Course Management
@app.route('/api/admin/courses', methods=['GET'])
@admin_required
def admin_get_courses():
    courses = Course.query.all()
    
    return jsonify({
        'courses': [{
            'id': course.id,
            'title': course.title,
            'instructor': course.instructor,
            'category': course.category,
            'level': course.level,
            'students': course.students,
            'rating': course.rating,
            'price': course.price,
            'status': 'active'
        } for course in courses]
    })

@app.route('/api/admin/courses', methods=['POST'])
@admin_required
def admin_create_course():
    data = request.get_json()
    
    required_fields = ['title', 'instructor', 'category', 'level', 'price', 'description']
    for field in required_fields:
        if field not in data:
            return jsonify({'error': f'{field} is required'}), 400
    
    # Create new course
    new_course = Course(
        title=data['title'],
        instructor=data['instructor'],
        category=data['category'],
        level=data['level'],
        price=data['price'],
        description=data['description'],
        image=data.get('image', 'https://picsum.photos/seed/course/400/300.jpg'),
        duration=data.get('duration', 0),
        lessons=data.get('lessons', 0),
        students=0,
        rating=0
    )
    
    db.session.add(new_course)
    db.session.commit()
    
    return jsonify({
        'message': 'Course created successfully',
        'course': {
            'id': new_course.id,
            'title': new_course.title
        }
    }), 201

@app.route('/api/admin/courses/<int:course_id>', methods=['PUT'])
@admin_required
def admin_update_course(course_id):
    course = Course.query.get(course_id)
    
    if not course:
        return jsonify({'error': 'Course not found'}), 404
    
    data = request.get_json()
    
    if 'title' in data:
        course.title = data['title']
    if 'instructor' in data:
        course.instructor = data['instructor']
    if 'category' in data:
        course.category = data['category']
    if 'level' in data:
        course.level = data['level']
    if 'price' in data:
        course.price = data['price']
    if 'description' in data:
        course.description = data['description']
    if 'image' in data:
        course.image = data['image']
    if 'duration' in data:
        course.duration = data['duration']
    if 'lessons' in data:
        course.lessons = data['lessons']
    
    db.session.commit()
    
    return jsonify({'message': 'Course updated successfully'})

@app.route('/api/admin/courses/<int:course_id>', methods=['DELETE'])
@admin_required
def admin_delete_course(course_id):
    course = Course.query.get(course_id)
    
    if not course:
        return jsonify({'error': 'Course not found'}), 404
    
    # Delete related enrollments
    Enrollment.query.filter_by(course_id=course_id).delete()
    
    db.session.delete(course)
    db.session.commit()
    
    return jsonify({'message': 'Course deleted successfully'})

# Admin User Management
@app.route('/api/admin/users', methods=['GET'])
@admin_required
def admin_get_users():
    users = User.query.all()
    
    return jsonify({
        'users': [{
            'id': user.id,
            'name': user.name,
            'email': user.email,
            'role': user.role,
            'joined': user.joined_date.strftime('%Y-%m-%d'),
            'status': 'active'
        } for user in users]
    })

@app.route('/api/admin/users', methods=['POST'])
@admin_required
def admin_create_user():
    data = request.get_json()
    
    required_fields = ['name', 'email', 'password', 'role']
    for field in required_fields:
        if field not in data:
            return jsonify({'error': f'{field} is required'}), 400
    
    # Check if user already exists
    if User.query.filter_by(email=data['email']).first():
        return jsonify({'error': 'User with this email already exists'}), 400
    
    # Create new user
    hashed_password = generate_password_hash(data['password'])
    new_user = User(
        name=data['name'],
        email=data['email'],
        password=hashed_password,
        role=data['role'],
        phone=data.get('phone', ''),
        bio=data.get('bio', ''),
        image=data.get('image', 'https://picsum.photos/seed/user/200/200.jpg')
    )
    
    db.session.add(new_user)
    db.session.commit()
    
    return jsonify({
        'message': 'User created successfully',
        'user': {
            'id': new_user.id,
            'name': new_user.name
        }
    }), 201

@app.route('/api/admin/users/<int:user_id>', methods=['PUT'])
@admin_required
def admin_update_user(user_id):
    user = User.query.get(user_id)
    
    if not user:
        return jsonify({'error': 'User not found'}), 404
    
    data = request.get_json()
    
    if 'name' in data:
        user.name = data['name']
    if 'email' in data:
        user.email = data['email']
    if 'role' in data:
        user.role = data['role']
    if 'phone' in data:
        user.phone = data['phone']
    if 'bio' in data:
        user.bio = data['bio']
    if 'image' in data:
        user.image = data['image']
    if 'password' in data and data['password']:
        user.password = generate_password_hash(data['password'])
    
    db.session.commit()
    
    return jsonify({'message': 'User updated successfully'})

@app.route('/api/admin/users/<int:user_id>', methods=['DELETE'])
@admin_required
def admin_delete_user(user_id):
    user = User.query.get(user_id)
    
    if not user:
        return jsonify({'error': 'User not found'}), 404
    
    # Delete related enrollments
    Enrollment.query.filter_by(user_id=user_id).delete()
    
    db.session.delete(user)
    db.session.commit()
    
    return jsonify({'message': 'User deleted successfully'})

# Admin Order Management
@app.route('/api/admin/orders', methods=['GET'])
@admin_required
def admin_get_orders():
    orders = Order.query.all()
    
    return jsonify({
        'orders': [{
            'id': order.id,
            'customer': order.customer_name,
            'course': order.course_title,
            'amount': float(order.amount),
            'payment_method': order.payment_method,
            'status': order.status,
            'date': order.created_date.strftime('%Y-%m-%d')
        } for order in orders]
    })

@app.route('/api/admin/orders/<int:order_id>', methods=['DELETE'])
@admin_required
def admin_delete_order(order_id):
    order = Order.query.get(order_id)
    
    if not order:
        return jsonify({'error': 'Order not found'}), 404
    
    db.session.delete(order)
    db.session.commit()
    
    return jsonify({'message': 'Order deleted successfully'})

# Admin Instructor Management
@app.route('/api/admin/instructors', methods=['GET'])
@admin_required
def admin_get_instructors():
    instructors = Instructor.query.all()
    
    return jsonify({
        'instructors': [{
            'id': instructor.id,
            'name': instructor.name,
            'email': instructor.email,
            'title': instructor.title,
            'bio': instructor.bio,
            'courses': instructor.courses,
            'students': instructor.students,
            'rating': instructor.rating,
            'status': 'active'
        } for instructor in instructors]
    })

@app.route('/api/admin/instructors', methods=['POST'])
@admin_required
def admin_create_instructor():
    data = request.get_json()
    
    required_fields = ['name', 'email', 'title', 'bio']
    for field in required_fields:
        if field not in data:
            return jsonify({'error': f'{field} is required'}), 400
    
    # Create new instructor
    new_instructor = Instructor(
        name=data['name'],
        email=data['email'],
        title=data['title'],
        bio=data['bio'],
        image=data.get('image', 'https://picsum.photos/seed/instructor/200/200.jpg'),
        courses=data.get('courses', 0),
        students=data.get('students', 0),
        rating=data.get('rating', 0)
    )
    
    db.session.add(new_instructor)
    db.session.commit()
    
    return jsonify({
        'message': 'Instructor created successfully',
        'instructor': {
            'id': new_instructor.id,
            'name': new_instructor.name
        }
    }), 201

@app.route('/api/admin/instructors/<int:instructor_id>', methods=['PUT'])
@admin_required
def admin_update_instructor(instructor_id):
    instructor = Instructor.query.get(instructor_id)
    
    if not instructor:
        return jsonify({'error': 'Instructor not found'}), 404
    
    data = request.get_json()
    
    if 'name' in data:
        instructor.name = data['name']
    if 'email' in data:
        instructor.email = data['email']
    if 'title' in data:
        instructor.title = data['title']
    if 'bio' in data:
        instructor.bio = data['bio']
    if 'image' in data:
        instructor.image = data['image']
    if 'courses' in data:
        instructor.courses = data['courses']
    if 'students' in data:
        instructor.students = data['students']
    if 'rating' in data:
        instructor.rating = data['rating']
    
    db.session.commit()
    
    return jsonify({'message': 'Instructor updated successfully'})

@app.route('/api/admin/instructors/<int:instructor_id>', methods=['DELETE'])
@admin_required
def admin_delete_instructor(instructor_id):
    instructor = Instructor.query.get(instructor_id)
    
    if not instructor:
        return jsonify({'error': 'Instructor not found'}), 404
    
    db.session.delete(instructor)
    db.session.commit()
    
    return jsonify({'message': 'Instructor deleted successfully'})

# Payment Processing (Mock)
@app.route('/api/process-payment', methods=['POST'])
@login_required
def process_payment():
    data = request.get_json()
    
    required_fields = ['card_number', 'expiry', 'cvv', 'cardholder_name', 'course_id']
    for field in required_fields:
        if field not in data:
            return jsonify({'error': f'{field} is required'}), 400
    
    user_id = session['user_id']
    course_id = data['course_id']
    
    # Get course details
    course = Course.query.get(course_id)
    if not course:
        return jsonify({'error': 'Course not found'}), 404
    
    # Create order (mock payment processing)
    order_id = str(uuid.uuid4())
    new_order = Order(
        id=order_id,
        user_id=user_id,
        course_id=course_id,
        amount=course.price,
        payment_method='Credit Card',
        status='completed',
        customer_name=data['cardholder_name'],
        course_title=course.title,
        created_date=datetime.utcnow()
    )
    
    db.session.add(new_order)
    
    # Create enrollment
    new_enrollment = Enrollment(
        user_id=user_id,
        course_id=course_id,
        progress=0,
        enrolled_date=datetime.utcnow()
    )
    
    db.session.add(new_enrollment)
    db.session.commit()
    
    return jsonify({
        'message': 'Payment processed successfully',
        'order': {
            'id': order_id,
            'amount': float(course.price),
            'status': 'completed',
            'date': datetime.utcnow().strftime('%Y-%m-%d')
        }
    })

# Initialize sample data
@app.route('/api/init-sample-data', methods=['POST'])
def init_sample_data():
    # Create sample admin
    if not Admin.query.filter_by(username='abc').first():
        admin = Admin(
            username='abc',
            password=generate_password_hash('abc@123'),
            role='superadmin'
        )
        db.session.add(admin)
    
    # Create sample instructors
    if not Instructor.query.first():
        instructors_data = [
            {
                'name': 'John Doe',
                'email': 'john@example.com',
                'title': 'Senior Web Developer',
                'bio': '10+ years of experience in web development. Worked with Fortune 500 companies.',
                'courses': 12,
                'students': 5000,
                'rating': 4.8
            },
            {
                'name': 'Jane Smith',
                'email': 'jane@example.com',
                'title': 'Data Science Expert',
                'bio': 'PhD in Computer Science. Specialized in machine learning and AI.',
                'courses': 8,
                'students': 3500,
                'rating': 4.9
            },
            {
                'name': 'Mike Johnson',
                'email': 'mike@example.com',
                'title': 'UI/UX Designer',
                'bio': 'Award-winning designer with 8+ years of experience in product design.',
                'courses': 6,
                'students': 2800,
                'rating': 4.7
            },
            {
                'name': 'Sarah Williams',
                'email': 'sarah@example.com',
                'title': 'JavaScript Specialist',
                'bio': 'Full-stack developer and JavaScript expert. Creator of popular open-source projects.',
                'courses': 10,
                'students': 4200,
                'rating': 4.6
            },
            {
                'name': 'Dr. Robert Chen',
                'email': 'robert@example.com',
                'title': 'Machine Learning Professor',
                'bio': 'Professor of Computer Science. Published author of 50+ research papers.',
                'courses': 5,
                'students': 3200,
                'rating': 4.9
            },
            {
                'name': 'Emily Davis',
                'email': 'emily@example.com',
                'title': 'Marketing Strategist',
                'bio': 'Digital marketing expert with experience in both B2B and B2C marketing.',
                'courses': 7,
                'students': 2600,
                'rating': 4.5
            }
        ]
        
        for instructor_data in instructors_data:
            instructor = Instructor(**instructor_data)
            db.session.add(instructor)
    
    # Create sample courses
    if not Course.query.first():
        courses_data = [
            {
                'title': 'Complete Web Development',
                'instructor': 'John Doe',
                'category': 'web',
                'level': 'beginner',
                'students': 1234,
                'rating': 4.8,
                'price': 89.99,
                'image': 'https://picsum.photos/seed/course1/400/300.jpg',
                'description': 'Learn web development from scratch with this comprehensive course covering HTML, CSS, JavaScript, and more.',
                'duration': 40,
                'lessons': 24
            },
            {
                'title': 'Data Science with Python',
                'instructor': 'Jane Smith',
                'category': 'data',
                'level': 'intermediate',
                'students': 856,
                'rating': 4.7,
                'price': 119.99,
                'image': 'https://picsum.photos/seed/course2/400/300.jpg',
                'description': 'Master data science with Python including pandas, numpy, matplotlib, and machine learning.',
                'duration': 50,
                'lessons': 20
            },
            {
                'title': 'UI/UX Design Masterclass',
                'instructor': 'Mike Johnson',
                'category': 'design',
                'level': 'intermediate',
                'students': 678,
                'rating': 4.9,
                'price': 109.99,
                'image': 'https://picsum.photos/seed/course3/400/300.jpg',
                'description': 'Create beautiful user interfaces and experiences with this comprehensive design course.',
                'duration': 35,
                'lessons': 20
            },
            {
                'title': 'Advanced JavaScript',
                'instructor': 'Sarah Williams',
                'category': 'web',
                'level': 'advanced',
                'students': 432,
                'rating': 4.6,
                'price': 99.99,
                'image': 'https://picsum.photos/seed/course4/400/300.jpg',
                'description': 'Take your JavaScript skills to the next level with advanced concepts and patterns.',
                'duration': 30,
                'lessons': 20
            },
            {
                'title': 'Machine Learning Fundamentals',
                'instructor': 'Dr. Robert Chen',
                'category': 'data',
                'level': 'advanced',
                'students': 567,
                'rating': 4.9,
                'price': 149.99,
                'image': 'https://picsum.photos/seed/course5/400/300.jpg',
                'description': 'Learn the fundamentals of machine learning including supervised and unsupervised learning.',
                'duration': 45,
                'lessons': 25
            },
            {
                'title': 'Digital Marketing Essentials',
                'instructor': 'Emily Davis',
                'category': 'marketing',
                'level': 'beginner',
                'students': 765,
                'rating': 4.7,
                'price': 79.99,
                'image': 'https://picsum.photos/seed/course6/400/300.jpg',
                'description': 'Master the fundamentals of digital marketing with this comprehensive beginner course.',
                'duration': 25,
                'lessons': 15
            }
        ]
        
        for course_data in courses_data:
            course = Course(**course_data)
            db.session.add(course)
    
    db.session.commit()
    
    return jsonify({'message': 'Sample data initialized successfully'})

# Additional API endpoints for enhanced features

# Chatbot API
@app.route('/api/chatbot/message', methods=['POST'])
def chatbot_message():
    data = request.get_json()
    message = data.get('message', '')
    
    # Simple keyword-based responses
    lower_message = message.lower()
    
    if lower_message in ['hello', 'hi', 'hey']:
        response = "Hello! How can I help you with EduMaster today?"
    elif 'course' in lower_message:
        response = "We offer a wide range of courses in web development, data science, design, business, marketing, and photography. You can browse all courses on our Courses page."
    elif 'enroll' in lower_message or 'sign up' in lower_message:
        response = "To enroll in a course, simply click on the course you're interested in and follow the enrollment process. You'll need to create an account if you haven't already."
    elif 'payment' in lower_message or 'price' in lower_message or 'cost' in lower_message:
        response = "We accept various payment methods including credit cards, debit cards, and PayPal. All payments are secure and processed through our trusted payment gateway."
    elif 'certificate' in lower_message or 'certification' in lower_message:
        response = "Upon successful completion of a course, you'll receive a certificate that you can download and share. Our certificates are recognized by industry professionals."
    elif 'instructor' in lower_message or 'teacher' in lower_message:
        response = "Our instructors are industry experts with years of experience in their respective fields. You can learn more about them on our Instructors page."
    elif 'refund' in lower_message or 'money back' in lower_message:
        response = "We offer a 30-day money-back guarantee for most courses. If you're not satisfied with your purchase, you can request a refund within 30 days of enrollment."
    elif 'support' in lower_message or 'help' in lower_message:
        response = "Our support team is available 24/7 to help you with any questions or issues. You can reach us through the contact form on our website or by emailing support@rexusedumaster.com."
    elif 'beginner' in lower_message or 'start' in lower_message:
        response = "If you're a beginner, I recommend starting with our introductory courses. Look for courses marked as 'Beginner' level in the course catalog."
    elif 'advanced' in lower_message or 'expert' in lower_message:
        response = "For advanced learners, we offer specialized courses that dive deep into specific topics. Look for courses marked as 'Advanced' level in the course catalog."
    else:
        response = "Thank you for your question. For more specific information, please visit our Help Center or contact our support team at support@rexusedumaster.com."
    
    return jsonify({'response': response})

# Language and Currency API
@app.route('/api/language', methods=['POST'])
def set_language():
    data = request.get_json()
    language = data.get('language', 'en')
    
    # In a real app, you would save this to the user's profile or session
    return jsonify({'message': f'Language set to {language}'})

@app.route('/api/currency', methods=['POST'])
def set_currency():
    data = request.get_json()
    currency = data.get('currency', 'USD')
    symbol = data.get('symbol', '$')
    
    # In a real app, you would save this to the user's profile or session
    return jsonify({'message': f'Currency set to {currency}'})

# Analytics API
@app.route('/api/admin/analytics', methods=['GET'])
@admin_required
def get_analytics():
    period = request.args.get('period', '30')
    
    # Mock analytics data based on period
    if period == '7':
        days = 7
    elif period == '30':
        days = 30
    else:
        days = 90
    
    # Generate mock data
    labels = []
    revenue_data = []
    enrollments_data = []
    users_data = []
    
    for i in range(days):
        labels.append(f'Day {i+1}')
        revenue_data.append(1000 + i * 50)
        enrollments_data.append(10 + i * 2)
        users_data.append(5 + i)
    
    return jsonify({
        'labels': labels,
        'revenue': revenue_data,
        'enrollments': enrollments_data,
        'users': users_data
    })

# Email Templates API
@app.route('/api/admin/email-templates', methods=['GET'])
@admin_required
def get_email_templates():
    # Mock email templates
    templates = [
        {
            'id': 1,
            'name': 'Welcome Email',
            'subject': 'Welcome to EduMaster!',
            'description': 'Sent to new users when they register',
            'variables': '{name}, {email}, {login_url}'
        },
        {
            'id': 2,
            'name': 'Course Enrollment',
            'subject': 'Course Enrollment Confirmation',
            'description': 'Sent when a user enrolls in a course',
            'variables': '{name}, {course_name}, {course_url}'
        },
        {
            'id': 3,
            'name': 'Course Completion',
            'subject': 'Congratulations on Course Completion!',
            'description': 'Sent when a user completes a course',
            'variables': '{name}, {course_name}, {certificate_url}'
        }
    ]
    
    return jsonify({'templates': templates})

# System Settings API
@app.route('/api/admin/settings', methods=['GET'])
@admin_required
def get_settings():
    # Mock settings data
    settings = {
        'site_name': 'Rexus EduMaster',
        'site_url': 'https://rexusedumaster.com',
        'admin_email': 'admin@rexusedumaster.com',
        'timezone': 'UTC',
        'currency': 'USD',
        'language': 'en',
        'payment_methods': {
            'paypal_enabled': True,
            'paypal_email': 'payments@rexusedumaster.com',
            'stripe_enabled': True,
            'stripe_publishable_key': 'pk_test_1234567890'
        },
        'email_settings': {
            'protocol': 'smtp',
            'smtp_host': 'smtp.rexusedumaster.com',
            'smtp_port': 587,
            'smtp_username': 'noreply@rexusedumaster.com',
            'encryption': 'tls'
        },
        'security_settings': {
            'force_https': True,
            'enable_2fa': True,
            'session_timeout': 30,
            'max_login_attempts': 5,
            'password_policy': True,
            'captcha': True
        }
    }
    
    return jsonify(settings)

@app.route('/api/admin/settings', methods=['PUT'])
@admin_required
def update_settings():
    data = request.get_json()
    
    # In a real app, you would update the settings in the database
    return jsonify({'message': 'Settings updated successfully'})

# API Keys Management
@app.route('/api/admin/api-keys', methods=['GET'])
@admin_required
def get_api_keys():
    # Mock API keys data
    api_keys = [
        {
            'id': 1,
            'name': 'Mobile App',
            'key': 'rex_1a2b3c4d5e6f7g8h9i0j1k2l3m4n5o6p',
            'permissions': 'Read',
            'created': '2023-05-15',
            'last_used': '2 hours ago',
            'status': 'Active'
        },
        {
            'id': 2,
            'name': 'Web Portal',
            'key': 'rex_9z8y7x6w5v4u3t2s1r0q1p2o3n4m5l6k',
            'permissions': 'Read, Write',
            'created': '2023-05-10',
            'last_used': '1 day ago',
            'status': 'Active'
        }
    ]
    
    return jsonify({'api_keys': api_keys})

@app.route('/api/admin/api-keys', methods=['POST'])
@admin_required
def generate_api_key():
    # Generate a new API key
    new_key = f"rex_{uuid.uuid4().hex}"
    
    return jsonify({
        'message': 'API key generated successfully',
        'api_key': new_key
    })

# Integrations API
@app.route('/api/admin/integrations', methods=['GET'])
@admin_required
def get_integrations():
    # Mock integrations data
    integrations = [
        {
            'id': 'google-analytics',
            'name': 'Google Analytics',
            'description': 'Track user behavior and course performance with Google Analytics',
            'enabled': True,
            'settings': {
                'tracking_id': 'UA-XXXXXXXX-X'
            }
        },
        {
            'id': 'stripe',
            'name': 'Stripe',
            'description': 'Process payments securely with Stripe payment gateway',
            'enabled': True,
            'settings': {
                'publishable_key': 'pk_test_XXXXXXXXXXXXXXXX',
                'secret_key': 'sk_test_XXXXXXXXXXXXXXXX'
            }
        },
        {
            'id': 'paypal',
            'name': 'PayPal',
            'description': 'Accept payments through PayPal',
            'enabled': True,
            'settings': {
                'email': 'payments@rexusedumaster.com',
                'sandbox': True
            }
        }
    ]
    
    return jsonify({'integrations': integrations})

@app.route('/api/admin/integrations/<string:integration_id>', methods=['PUT'])
@admin_required
def update_integration(integration_id):
    data = request.get_json()
    
    # In a real app, you would update the integration settings in the database
    return jsonify({'message': f'{integration_id} integration updated successfully'})

# Reports API
@app.route('/api/admin/reports', methods=['GET'])
@admin_required
def get_reports():
    # Mock reports data
    reports = [
        {
            'id': 'monthly-revenue',
            'name': 'Monthly Revenue Report',
            'description': 'Detailed breakdown of monthly revenue by course and category',
            'last_generated': '2023-05-31',
            'size': '2.4 MB'
        },
        {
            'id': 'student-progress',
            'name': 'Student Progress Report',
            'description': 'Comprehensive report on student progress and course completion rates',
            'last_generated': '2023-05-30',
            'size': '3.1 MB'
        },
        {
            'id': 'course-performance',
            'name': 'Course Performance Report',
            'description': 'Analysis of course performance metrics including ratings and completion rates',
            'last_generated': '2023-05-29',
            'size': '1.8 MB'
        }
    ]
    
    return jsonify({'reports': reports})

@app.route('/api/admin/reports/<string:report_id>/generate', methods=['POST'])
@admin_required
def generate_report(report_id):
    # In a real app, you would generate the report and return a download URL
    return jsonify({
        'message': f'{report_id} report generation started',
        'download_url': f'/api/admin/reports/{report_id}/download'
    })

# Notifications API
@app.route('/api/admin/notifications', methods=['GET'])
@admin_required
def get_notifications():
    # Mock notifications data
    notifications = [
        {
            'id': 1,
            'title': 'System Maintenance Scheduled',
            'message': 'We will be performing system maintenance on June 5, 2023 from 2:00 AM to 6:00 AM EST.',
            'type': 'system',
            'status': 'scheduled',
            'created': '2023-05-31'
        },
        {
            'id': 2,
            'title': 'New Feature Released',
            'message': "We're excited to announce the release of our new course progress tracking feature.",
            'type': 'system',
            'status': 'active',
            'created': '2023-05-30'
        }
    ]
    
    return jsonify({'notifications': notifications})

@app.route('/api/admin/notifications', methods=['POST'])
@admin_required
def create_notification():
    data = request.get_json()
    
    # In a real app, you would create the notification in the database
    return jsonify({'message': 'Notification created successfully'})

# Certificates API
@app.route('/api/admin/certificates', methods=['GET'])
@admin_required
def get_certificates():
    # Mock certificates data
    certificates = [
        {
            'id': 1,
            'name': 'Web Development Certificate',
            'course': 'Complete Web Development',
            'issued': 245,
            'active': True
        },
        {
            'id': 2,
            'name': 'Data Science Certificate',
            'course': 'Data Science with Python',
            'issued': 187,
            'active': True
        }
    ]
    
    return jsonify({'certificates': certificates})

@app.route('/api/admin/certificates', methods=['POST'])
@admin_required
def create_certificate():
    data = request.get_json()
    
    # In a real app, you would create the certificate in the database
    return jsonify({'message': 'Certificate created successfully'})

# Coupons API
@app.route('/api/admin/coupons', methods=['GET'])
@admin_required
def get_coupons():
    # Mock coupons data
    coupons = [
        {
            'id': 1,
            'code': 'WELCOME10',
            'discount': '10%',
            'applicable_to': 'Any course',
            'status': 'Active',
            'expires': '2023-12-31'
        },
        {
            'id': 2,
            'code': 'STUDENT20',
            'discount': '$20',
            'applicable_to': 'Orders over $100',
            'status': 'Active',
            'expires': '2023-12-31'
        }
    ]
    
    return jsonify({'coupons': coupons})

@app.route('/api/admin/coupons', methods=['POST'])
@admin_required
def create_coupon():
    data = request.get_json()
    
    # In a real app, you would create the coupon in the database
    return jsonify({'message': 'Coupon created successfully'})

# Subscriptions API
@app.route('/api/admin/subscriptions', methods=['GET'])
@admin_required
def get_subscriptions():
    # Mock subscriptions data
    subscriptions = [
        {
            'id': 1,
            'name': 'Basic Plan',
            'price': 9.99,
            'period': 'month',
            'features': [
                'Access to 50+ courses',
                'Basic certificates',
                'Email support'
            ],
            'active_subscribers': 1234
        },
        {
            'id': 2,
            'name': 'Pro Plan',
            'price': 19.99,
            'period': 'month',
            'features': [
                'Access to 150+ courses',
                'Premium certificates',
                'Priority support'
            ],
            'active_subscribers': 856
        }
    ]
    
    return jsonify({'subscriptions': subscriptions})

@app.route('/api/admin/subscriptions', methods=['POST'])
@admin_required
def create_subscription():
    data = request.get_json()
    
    # In a real app, you would create the subscription in the database
    return jsonify({'message': 'Subscription created successfully'})

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=8000, debug=True)
