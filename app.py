from flask import Flask, request, render_template, redirect, session, url_for, flash, jsonify
import os
from collections import defaultdict
from database import init_db, get_db_connection, get_hidden_file, update_hidden_file
from datetime import datetime

app = Flask(__name__)
app.secret_key = 'eaglepro-demo-secret-key-2024'
app.debug = True

login_attempts = defaultdict(int)

# Danh sách user đặc biệt có hidden files
SPECIAL_USERS = ['HusThien_IA', 'Collie_Min', 'LazyBeo']

@app.route('/')
def index():
    return render_template('login.html')

@app.route('/', methods=['POST'])
def login():
    try:
        username = request.form['username']
        password = request.form['password']
        
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(
            'SELECT * FROM users WHERE username = ? AND password = ?', 
            (username, password)
        )
        user = cursor.fetchone()
        conn.close()
        
        if user:
            session['user_id'] = user['id']
            session['username'] = user['username']
            session['avatar'] = user['avatar']
            session['is_admin'] = bool(user['is_admin'])
            session['full_name'] = user['full_name']
            return redirect('/dashboard')
        else:
            flash('Invalid username or password!', 'error')
            return render_template('login.html'), 200
            
    except Exception as e:
        flash(f'System error: {e}', 'error')
        return render_template('login.html'), 200

@app.route('/dashboard')
def dashboard():
    if 'user_id' not in session:
        return redirect('/')
    
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # Lấy documents của user hiện tại
        cursor.execute('''
            SELECT d.*, u.username, u.full_name, u.avatar 
            FROM documents d 
            JOIN users u ON d.user_id = u.id 
            WHERE d.user_id = ?
            ORDER BY d.created_date DESC
        ''', (session['user_id'],))
        user_docs = cursor.fetchall()
        
        # Lấy tất cả users
        cursor.execute('SELECT id, username, full_name, avatar, department, position FROM users')
        all_users = cursor.fetchall()
        
        # Lấy tất cả documents để tính tổng
        cursor.execute('SELECT * FROM documents')
        all_docs_result = cursor.fetchall()
        
        conn.close()
        
        # Kiểm tra nếu user có hidden file
        has_hidden_file = session['username'] in SPECIAL_USERS
        
        return render_template(
            'dashboard.html',
            username=session['username'],
            user_id=session['user_id'],
            current_user_avatar=session.get('avatar', 'husthi_avatar.png'),
            user_docs=user_docs,
            all_users=all_users,
            all_docs=all_docs_result,
            total_docs=len(all_docs_result),
            is_admin=session.get('is_admin', False),
            has_hidden_file=has_hidden_file,
            special_users=SPECIAL_USERS
        )
    except Exception as e:
        print(f"🚨 Dashboard error: {e}")
        return f"Dashboard error: {e}", 500

@app.route('/admin/documents')
def admin_documents():
    """Admin view to see all documents in the system"""
    if 'user_id' not in session:
        return redirect('/')
    
    if not session.get('is_admin'):
        flash('Access denied. Administrator privileges required.', 'error')
        return redirect('/dashboard')
    
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # Lấy tất cả documents với thông tin user
        cursor.execute('''
            SELECT d.*, u.username, u.full_name, u.avatar 
            FROM documents d 
            JOIN users u ON d.user_id = u.id 
            ORDER BY d.created_date DESC
        ''')
        all_documents = cursor.fetchall()
        
        conn.close()
        
        return render_template(
            'admin_documents.html',
            username=session['username'],
            user_id=session['user_id'],
            current_user_avatar=session.get('avatar', 'admin_avatar.png'),
            all_documents=all_documents,
            total_documents=len(all_documents)
        )
    except Exception as e:
        print(f"🚨 Admin documents error: {e}")
        return f"Admin documents error: {e}", 500

@app.route('/document/<int:doc_id>')
def view_document(doc_id):
    if 'user_id' not in session:
        return redirect('/')
    
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # Lấy document hiện tại
        cursor.execute('''
            SELECT d.*, u.username, u.full_name 
            FROM documents d 
            JOIN users u ON d.user_id = u.id 
            WHERE d.id = ?
        ''', (doc_id,))
        doc = cursor.fetchone()
        
        if not doc:
            return "Document not found", 404
        
        # ❌ VULNERABILITY: KHÔNG kiểm tra quyền truy cập - IDOR
        is_vulnerable = doc['user_id'] != session['user_id']
        
        # Lấy danh sách documents của user HIỆN TẠI (để navigation)
        cursor.execute('''
            SELECT id FROM documents 
            WHERE user_id = ? 
            ORDER BY id
        ''', (session['user_id'],))
        user_docs = cursor.fetchall()
        
        conn.close()
        
        # Tìm previous và next document trong danh sách của user
        user_doc_ids = [doc['id'] for doc in user_docs]
        
        prev_doc_id = None
        next_doc_id = None
        
        if user_doc_ids:
            try:
                current_index = user_doc_ids.index(doc_id)
                if current_index > 0:
                    prev_doc_id = user_doc_ids[current_index - 1]
                if current_index < len(user_doc_ids) - 1:
                    next_doc_id = user_doc_ids[current_index + 1]
            except ValueError:
                # Document hiện tại không thuộc về user - không có navigation
                pass
        
        return render_template(
            'document.html', 
            doc=dict(doc),
            current_user_avatar=session.get('avatar', 'husthi_avatar.png'),
            username=session['username'],
            user_id=session['user_id'],
            is_admin=session.get('is_admin', False),
            is_vulnerable=is_vulnerable,
            prev_doc_id=prev_doc_id,
            next_doc_id=next_doc_id
        )
    except Exception as e:
        print(f"ERROR: {e}")
        return f"Error: {e}", 500

# Hidden Files Routes
@app.route('/hidden-file')
def hidden_file():
    """Trang xem và chỉnh sửa file ẩn"""
    if 'user_id' not in session:
        return redirect('/')
    
    # Chỉ cho phép user đặc biệt
    if session['username'] not in SPECIAL_USERS:
        flash('Access denied. Hidden files are only available for special users.', 'error')
        return redirect('/dashboard')
    
    try:
        hidden_file = get_hidden_file(session['user_id'])
        
        if not hidden_file:
            # Tạo hidden file mới nếu chưa có
            return redirect('/create-hidden-file')
        
        return render_template(
            'hidden_file.html',
            hidden_file=dict(hidden_file),
            username=session['username'],
            user_id=session['user_id'],
            current_user_avatar=session.get('avatar', 'husthi_avatar.png'),
            is_admin=session.get('is_admin', False)
        )
    except Exception as e:
        print(f"🚨 Hidden file error: {e}")
        return f"Hidden file error: {e}", 500

@app.route('/update-hidden-file', methods=['POST'])
def update_hidden_file_route():
    """Cập nhật nội dung file ẩn"""
    if 'user_id' not in session:
        return jsonify({'success': False, 'error': 'Not logged in'})
    
    if session['username'] not in SPECIAL_USERS:
        return jsonify({'success': False, 'error': 'Access denied'})
    
    try:
        content = request.form.get('content', '')
        title = request.form.get('title', '🔒 My Secret File')
        
        update_hidden_file(session['user_id'], title, content)
        
        return jsonify({
            'success': True, 
            'message': 'File updated successfully!',
            'last_modified': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        })
        
    except Exception as e:
        print(f"🚨 Update hidden file error: {e}")
        return jsonify({'success': False, 'error': str(e)})

@app.route('/create-hidden-file')
def create_hidden_file():
    """Tạo hidden file mới (nếu chưa có)"""
    if 'user_id' not in session:
        return redirect('/')
    
    if session['username'] not in SPECIAL_USERS:
        return redirect('/dashboard')
    
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # Tạo hidden file mới
        default_content = f"""# 🎉 Welcome to Your Hidden File, {session['username']}!

This is your personal secret space. You can write anything here!

## Ideas for your hidden file:
- Secret notes 📝
- Personal diary 📓
- Important links 🔗
- Code snippets 💻
- Project ideas 💡
- Password hints (be careful!) 🔐
- Private thoughts 🤫

Your content is automatically saved and only visible to you!"""
        
        cursor.execute('''
            INSERT INTO hidden_files (user_id, title, content, created_date, last_modified)
            VALUES (?, ?, ?, ?, ?)
        ''', (session['user_id'], '🔒 My Secret File', default_content,
              datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
              datetime.now().strftime('%Y-%m-%d %H:%M:%S')))
        
        conn.commit()
        conn.close()
        
        flash('Hidden file created successfully!', 'success')
        return redirect('/hidden-file')
        
    except Exception as e:
        print(f"🚨 Create hidden file error: {e}")
        return f"Create hidden file error: {e}", 500
    
@app.route('/debug')
def debug():
    """Debug endpoint to check database status"""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        cursor.execute('SELECT * FROM users')
        users = cursor.fetchall()
        
        cursor.execute('SELECT * FROM documents')
        docs = cursor.fetchall()
        
        cursor.execute('SELECT * FROM hidden_files')
        hidden_files = cursor.fetchall()
        
        conn.close()
        
        result = {
            'users': [dict(user) for user in users],
            'documents': [dict(doc) for doc in docs],
            'hidden_files': [dict(hf) for hf in hidden_files],
            'total_users': len(users),
            'total_documents': len(docs),
            'total_hidden_files': len(hidden_files),
            'database_type': 'SQLite',
            'special_users': SPECIAL_USERS
        }
        return result
    except Exception as e:
        return {'error': str(e)}

@app.route('/logout')
def logout():
    session.clear()
    return redirect('/')

if __name__ == '__main__':
    print("🚀 Initializing SQLite database...")
    init_db()
    print("🚀 First American EaglePro IDOR Vulnerability Demo Starting...")
    print("📧 Available Accounts:")
    print("   - Admin: admin / admin123") 
    print("   - HusThi IA: HusThien_IA / Thi2104en (⭐ SPECIAL USER)")
    print("   - Collie Minh: Collie_Min / Mi1304nh (⭐ SPECIAL USER)")
    print("   - LazyBeo: LazyBeo / HuhWhatIsPass (⭐ SPECIAL USER)")
    print("   - User1: user1 / pass123")
    print("   - User2: user2 / pass123")
    print("💥 Access at: http://localhost:5000")
    print("🔓 IDOR VULNERABILITY: Users can access any document by changing the ID in URL")
    print("🔒 HIDDEN FILES: Available for 3 special users with secret file access")
    
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port, debug=False)