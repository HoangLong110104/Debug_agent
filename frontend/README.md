# Frontend for Find Bug Agent

Minimal Vite + React frontend.

Run locally:

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173` then enter a repository/folder name (workspace-relative) and start chatting.

Backend integration
- A minimal Flask backend is provided at `backend/app.py` that exposes `/api/chat` and uses the repository retriever logic.
- To run the backend:

```bash
cd backend
pip install -r requirements.txt
python app.py
```

The frontend dev server will POST to `/api/chat` on the same origin; when running Vite locally, you can either run the backend on port 8000 and configure a proxy in `vite.config.js`, or run Vite with a `--proxy` flag. As a quick option, run the Flask backend and then open the frontend and it will still fall back to mock replies if the request is blocked by CORS.
