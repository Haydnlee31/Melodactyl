# Frontend build

This frontend is built with React + Vite.

Install dependencies:

```bash
cd frontend
npm install
```

Run the development server:

```bash
npm run dev
```

Build for production:

```bash
npm run build
```

The production build output goes into `frontend/dist`. The Python backend serves `frontend/dist` when you run `python cv_note_player.py --web`.
