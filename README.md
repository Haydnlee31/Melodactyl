# Melodactyl note player (prototype)

Prototype Python app that maps 8 finger patterns to the diatonic notes of a major scale using MediaPipe hand tracking and plays synthesized tones. Includes key transposition by semitones.

Quick start

1. Create a virtual environment and install dependencies:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

2. Run the prototype:

```bash
python "cv_note_player.py" --transpose 0
```

Notes
- Adjust camera position so the hand appears centered and upright.
- The 8 patterns are simple finger-extension combinations; they're configurable in `cv_note_player.py`.

How it works
- The app detects one hand and reads the 21 hand landmarks.
- It checks which fingers are extended and matches that boolean pattern against 8 preset note patterns.
- If a pattern matches, it plays a sine tone for that scale degree.
- `--transpose` shifts every note by the number of semitones you pass in. It does not turn the audio on or off.

Pattern mapping
- Pattern 0: index = degree 0 (root note, C if transpose is 0)
- Pattern 1: index + middle = degree 1 (D)
- Pattern 2: index + middle + ring = degree 2 (E)
- Pattern 3: index + middle + ring + pinky = degree 3 (F)
- Pattern 4: thumb only = degree 4 (G)
- Pattern 5: thumb + pinky = degree 5 (A)
- Pattern 6: thumb + index + pinky = degree 6 (B)
- Pattern 7: ring finger only = higher octave C

Chord mode
- Run with `--mode chords` to play triads instead of single notes.
- Chord triads use root, third, and fifth from the major scale.
- For example, degree 0 plays `C E G`, degree 1 plays `D F A`, degree 2 plays `E G B`, etc.

Instrument options
- Run with `--instrument grand_piano`, `--instrument electric_piano`, or `--instrument guitar` to change timbre.
- Available instruments: `sine`, `square`, `triangle`, `sawtooth`, `grand_piano`, `electric_piano`, `guitar`.
- `grand_piano` is a smoother acoustic-style piano tone.
- `electric_piano` is a brighter FM-like electric-piano tone.

Web frontend (React)
- Install frontend dependencies:

```bash
cd frontend
npm install
```

- Build the React frontend:

```bash
npm run build
```

- Start the Python app with the web UI enabled:

```bash
cd ..
python cv_note_player.py --web
```

- Open `http://localhost:8000` in your browser to use the frontend.
- Click anywhere on the page to unlock audio if browser autoplay blocks playback.

Troubleshooting audio
- Run `python audio.py` to verify that your system can play sound.
- If `audio.py` works but `cv_note_player.py` does not, the app may not be detecting a valid hand pattern yet.
- If you cannot hear anything at all, check your macOS audio output and make sure the terminal has access to play sound.
