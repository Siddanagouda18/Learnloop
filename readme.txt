LearnLoop - AI Study Companion
===============================

LearnLoop is a FastAPI + HTML/CSS/JavaScript web app that helps you understand
study material (PDF, DOCX, TXT, or Markdown). Upload a document to get a clear
summary, a beginner-friendly explanation, a real-world example, source-backed
Q&A, and interactive Quick Check grading with live score tracking.

Features
--------
- Upload PDF, DOCX, TXT, or Markdown files (up to 10 MB)
- Generates a quick summary, simple explanation, and real-world example
- Collapsible, cleaned-up source excerpts with page badges
- Ask follow-up questions grounded in your uploaded document
- Quick Check practice questions with Correct / Not quite feedback, expected
  answers, live score counter, and Save score to history
- Save manual lessons and track quiz attempt history in SQLite
- Multi-provider AI support: Google Gemini (free tier recommended), Groq, or OpenAI

Project Structure
-----------------
learnloop/
  .env.example          Environment variable template (never put real keys here)
  .gitignore            Keeps .env, databases, and caches out of Git
  readme.txt            Project setup and usage guide
  backend/
    requirements.txt    Python dependencies
    app/
      main.py           FastAPI routes and static file serving
      llm_service.py    Multi-provider LLM integration (Gemini, Groq, OpenAI)
      rag.py            Document text extraction, cleaning, chunking, retrieval
      database.py       SQLite helpers for lessons, chunks, and quiz attempts
      quiz_patterns.py  Quiz format definitions and grading helpers
      quiz_services.py  Multi-format quiz generation and validation helpers
  frontend/
    index.html          Web UI layout
    style.css           Styling
    app.js              Frontend logic and API calls

Requirements
------------
- Python 3.10 or newer
- A free Google Gemini API key from https://aistudio.google.com/apikey
  (or optionally a Groq or OpenAI API key)

Setup Instructions
------------------
1. Open PowerShell and go to the project folder:
   cd learnloop

2. Install Python dependencies:
   python -m pip install -r backend\requirements.txt

3. Create your private .env file by copying .env.example:
   Copy-Item .env.example .env

4. Open .env and add your API key (do NOT put real keys in .env.example):
   LLM_PROVIDER=gemini
   GEMINI_API_KEY=your_gemini_api_key_here
   GEMINI_MODEL=gemini-3.5-flash-lite

5. Optional providers in .env:
   - Groq:   set LLM_PROVIDER=groq and fill in GROQ_API_KEY
   - OpenAI: set LLM_PROVIDER=openai and fill in OPENAI_API_KEY (paid credits)

How to Run
----------
1. Go to the backend folder:
   cd backend

2. Start the server:
   python -m uvicorn app.main:app --reload

3. Open your browser at:
   http://127.0.0.1:8000

Security Note
-------------
Keep your real API keys only in .env (it is ignored by .gitignore).
Never commit or push .env or API keys to GitHub.
