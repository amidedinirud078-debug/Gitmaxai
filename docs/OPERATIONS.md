# Operations

## Local development
Use Python 3.11+ and Node.js 20+. Copy backend/.env.example to backend/.env and frontend/.env.example to frontend/.env.local. Replace the development secret with a random value.

## Start backend
```sh
cd backend
python -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

## Start frontend
```sh
cd frontend
npm install
npm run dev
```

## Tests
```sh
cd backend
pytest
```

These commands are instructions; run them in a real environment and record output before claiming they pass.
