import json
import os
from flask import Flask, render_template, request, redirect, url_for, jsonify, session
from flask_sqlalchemy import SQLAlchemy
from datetime import datetime
import pytz
import openai
from PyPDF2 import PdfReader
import docx
from dotenv import load_dotenv 

# Load environment variables from .env file
load_dotenv()

app = Flask(__name__)
app.secret_key = "supersecretkey"
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///database.db'
app.config['UPLOAD_FOLDER'] = 'uploads'
db = SQLAlchemy(app)
client = openai.OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

# --- Database Models ---
class Feedback(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100),nullable=False)
    comment = db.Column(db.Text ,nullable=False)

# Create DB
with app.app_context():
    db.create_all()

# --- Helper Functions ---
def get_ist_time():
    ist = pytz.timezone('Asia/Kolkata')
    return datetime.now(ist)

def extract_text(filepath, filename):
    text = ""
    if filename.endswith('.pdf'):
        reader = PdfReader(filepath)
        for page in reader.pages:
            text += page.extract_text()
    elif filename.endswith('.docx'):
        doc = docx.Document(filepath)
        text = "\n".join([para.text for para in doc.paragraphs])
    else: # txt
        with open(filepath, 'r') as f:
            text = f.read()
    return text

# --- Routes ---

@app.route('/')
def index():
    # Public Feedbacks
    feedbacks = Feedback.query.all()
    # IST Check for Scheduling (Example: Test open between 10 AM and 10 PM IST)
    now = get_ist_time()
    test_open = 10 <= now.hour <= 22 
    return render_template('index.html', feedbacks=feedbacks, test_open=test_open, time=now.strftime("%H:%M"))

@app.route('/upload', methods=['POST'])
def upload_file():
    if 'file' not in request.files: return redirect('/')
    file = request.files['file']
    if file.filename == '': return redirect('/')
    
    path = os.path.join(app.config['UPLOAD_FOLDER'], file.filename)
    file.save(path)
    
    content = extract_text(path, file.filename)
    session['content'] = content[:4000] # Limit for API context
    return redirect(url_for('generate_test'))

import openai
from dotenv import load_dotenv

load_dotenv() # Loads the API key from .env
client = openai.OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

import json
@app.route('/generate-test')
def generate_test():
    content = session.get('content', "")
    
    try:
        # 1. Try to use the AI first
        response = client.chat.completions.create(
            model="gpt-3.5-turbo",
            messages=[{"role": "user", "content": f"Generate 15 MCQs from: {content}"}],
            response_format={ "type": "json_object" }
        )
        data = json.loads(response.choices[0].message.content)
        quiz_list = data.get("questions", [])

    except Exception as e:
        # 2. If Quota (429) or any error occurs, use these Mock Questions
        print(f"AI Quota Error: {e}")
        # Local Logic: Create questions based on the words in your notes
        words = content.split()
        quiz_list = []
        
        for i in range(1, 16):
            # Pick a word from the notes to make it 'related'
            keyword = words[i % len(words)] if words else "Study"
            quiz_list.append({
                "id": i,
                "question": f"Based on your notes, what is the importance of '{keyword}'?",
                "options": [f"Definition of {keyword}", "Not mentioned", "Application of it", "None"],
                "answer": "A"
            })

    # 3. Save to session and render the page
    session['questions'] = quiz_list
    return render_template('test.html', questions=quiz_list)

@app.route('/submit-test', methods=['POST'])
def submit_test():
    score = 0
    questions = session.get('questions', [])
    total = len(questions)

    for q in questions:
        # Get the answer selected by the user
        user_ans = request.form.get(f"q-{q['id']}")
        
        # CHANGE THIS LINE: Ensure it matches the key in your Mock/AI JSON
        # If your Mock uses 'answer', use q.get('answer')
        if user_ans == q.get('answer'): 
            score += 1
            
    if score >= 12:
        msg = "Wow! Very good, keep it up!"
    elif 7 <= score <= 11:
        msg = "Good, but you need to try harder."
    else:
        msg = "Nice try, but you need more practice."
    
    return render_template('score.html', score=score, total=total, feedback_message=msg)

@app.route('/ai-teacher', methods=['POST'])
def ai_teacher():
    # 1. Get the student's question from the frontend
    data = request.json
    user_query = data.get('query')
    
    # 2. Get the study notes content we stored in the session earlier
    context = session.get('content', "No notes provided.")

    try:
        # 3. Call the OpenAI API using the client created in Step 1
        response = client.chat.completions.create(
            model="gpt-3.5-turbo",
            messages=[
                {
                    "role": "system", 
                    "content": f"You are a helpful AI Teacher. Answer queries based ONLY on these notes: {context}. If the answer isn't in the notes, say 'I'm sorry, that information is not in your notes.'"
                },
                {"role": "user", "content": user_query}
            ]
        )
        
        # 4. Extract the answer text
        ai_reply = response.choices[0].message.content
        return jsonify({"response": ai_reply})

    except Exception as e:
        print(f"Chatbot Error: {e}")
        return jsonify({"response": "I'm having trouble connecting to the brain right now. Please check your API key/Internet."}), 500

@app.route('/submit-feedback', methods=['POST'])
def submit_feedback():
    name = request.form.get('name')
    comment = request.form.get('comment')
    new_fb = Feedback(name=name, comment=comment)
    db.session.add(new_fb)
    db.session.commit()
    return redirect('/')

if __name__ == '__main__':
    if not os.path.exists('uploads'): os.makedirs('uploads')
    app.run(debug=True) 