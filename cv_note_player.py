import argparse
import json
import queue
import threading
import urllib.request
from http.server import HTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
from socketserver import ThreadingMixIn
from urllib.parse import parse_qs, urlparse

import cv2
import numpy as np
from audio import TonePlayer

from mediapipe.tasks.python.core.base_options import BaseOptions
from mediapipe.tasks.python.vision import HandLandmarker, HandLandmarkerOptions
from mediapipe.tasks.python.vision.core import image as image_lib
from mediapipe.tasks.python.vision.core.image import ImageFormat
from mediapipe.tasks.python.vision.core import vision_task_running_mode

# Basic diatonic (major) scale frequencies (C4-based) for degrees 0..6 (C D E F G A B)
BASE_C4 = 261.6255653005986
MAJOR_STEPS = [0, 2, 4, 5, 7, 9, 11]
MODEL_URL = 'https://storage.googleapis.com/mediapipe-tasks/hand_landmarker/hand_landmarker.task'
MODEL_FILENAME = 'hand_landmarker.task'


def degree_to_freq(degree, octave=4, transpose=0):
    semitone = MAJOR_STEPS[degree] + (octave - 4) * 12 + transpose
    return BASE_C4 * (2 ** (semitone / 12.0))


def chord_frequencies(degree, octave=4, transpose=0):
    chord_degrees = [degree, degree + 2, degree + 4]
    freqs = []
    for d in chord_degrees:
        octave_offset = octave
        while d >= 7:
            d -= 7
            octave_offset += 1
        freqs.append(degree_to_freq(d, octave=octave_offset, transpose=transpose))
    return freqs


def chord_note_names(degree, octave=4):
    names = []
    chord_degrees = [degree, degree + 2, degree + 4]
    for d in chord_degrees:
        octave_offset = octave
        while d >= 7:
            d -= 7
            octave_offset += 1
        label = NOTE_NAMES[d]
        if octave_offset > octave:
            label = f'{label}↑'
        names.append(label)
    return ' '.join(names)


def degree_to_note_name(degree, octave=4, transpose=0):
    while degree >= 7:
        degree -= 7
        octave += 1
    semitone = MAJOR_STEPS[degree] + (octave - 4) * 12 + transpose
    octave_offset = 4 + semitone // 12
    note_index = semitone % 12
    return f'{CHROMATIC_NOTES[note_index]}{octave_offset}'


def ensure_model_path():
    cache_dir = Path(__file__).resolve().parent / 'model_cache'
    cache_dir.mkdir(exist_ok=True)
    model_path = cache_dir / MODEL_FILENAME
    if model_path.exists():
        return str(model_path)

    print(f'Downloading hand landmarker model to {model_path}...')
    try:
        urllib.request.urlretrieve(MODEL_URL, model_path)
        print('Download complete.')
        return str(model_path)
    except Exception as exc:
        print('Failed to download MediaPipe model:', exc)
        raise


def fingers_extended(landmarks, handedness_str):
    # returns boolean list [thumb, index, middle, ring, pinky]
    ext = [False] * 5
    tips = [4, 8, 12, 16, 20]
    pips = [2, 6, 10, 14, 18]
    for i in range(1, 5):
        ext[i] = landmarks[tips[i]].y < landmarks[pips[i]].y
    # thumb: compare x depending on handedness
    if handedness_str == 'Right':
        ext[0] = landmarks[tips[0]].x < landmarks[pips[0]].x
    else:
        ext[0] = landmarks[tips[0]].x > landmarks[pips[0]].x
    return ext


# define 8 distinct finger patterns (booleans for [thumb, idx, mid, ring, pinky])
PATTERNS = [
    [False, True, False, False, False],   # degree 0: index
    [False, True, True, False, False],    # degree 1: index+middle
    [False, True, True, True, False],     # degree 2: index+middle+ring
    [False, True, True, True, True],      # degree 3: index+middle+ring+pinky
    [True, False, False, False, False],   # degree 4: thumb
    [True, False, False, False, True],    # degree 5: thumb+pinky
    [True, True, False, False, True],     # degree 6: thumb+index+pinky
    [False, False, False, True, False],   # degree 7: ring only, high octave C
]
PATTERN_NAMES = [
    'index',
    'index+middle',
    'index+middle+ring',
    'index+middle+ring+pinky',
    'thumb only',
    'thumb+pinky',
    'thumb+index+pinky',
    'ring only (high C)',
]
NOTE_NAMES = ['C', 'D', 'E', 'F', 'G', 'A', 'B', 'C↑']
CHROMATIC_NOTES = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B']
FINGER_NAMES = ['Thumb', 'Index', 'Middle', 'Ring', 'Pinky']

def match_pattern(finger_states):
    for idx, pattern in enumerate(PATTERNS):
        if finger_states == pattern:
            return idx
    return None


EVENT_QUEUE = queue.Queue(maxsize=20)
WEB_PORT = 8000
TRANSPOSE = 0
CHORD_MODE = 'notes'
CURRENT_INSTRUMENT = 'Piano'
CURRENT_PATTERN = None
CURRENT_OCTAVE = None
CURRENT_DEGREES = None
STATE_LOCK = threading.Lock()
WEB_INSTRUMENTS = {'Piano', 'Electric Piano', 'Guitar', 'Synth'}
WEB_INSTRUMENT_LABELS = {
    'sine': 'Synth',
    'square': 'Synth',
    'triangle': 'Synth',
    'sawtooth': 'Synth',
    'grand_piano': 'Piano',
    'electric_piano': 'Electric Piano',
    'guitar': 'Guitar',
}


def display_instrument_name(instrument, web_mode=False):
    if web_mode:
        return WEB_INSTRUMENT_LABELS.get(instrument, instrument)
    return instrument


def broadcast_current_pattern():
    if CURRENT_DEGREES is None:
        return
    if CURRENT_PATTERN is None:
        return
    if get_mode() == 'chords':
        notes = [degree_to_note_name(d, CURRENT_OCTAVE, transpose=get_transpose()) for d in CURRENT_DEGREES]
    else:
        notes = [degree_to_note_name(CURRENT_DEGREES[0], CURRENT_OCTAVE, transpose=get_transpose())]
    broadcast_event({
        'type': 'note',
        'notes': notes,
        'pattern': PATTERN_NAMES[CURRENT_PATTERN],
        'mode': get_mode(),
        'transpose': get_transpose(),
    })


class ThreadingHTTPServer(ThreadingMixIn, HTTPServer):
    daemon_threads = True


class FrontendHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, directory=None, **kwargs):
        super().__init__(*args, directory=directory, **kwargs)

    def log_message(self, format, *args):
        return

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == '/events':
            self.send_response(200)
            self.send_header('Content-Type', 'text/event-stream')
            self.send_header('Cache-Control', 'no-cache')
            self.send_header('Connection', 'keep-alive')
            self.end_headers()
            self.wfile.write(b': connected\n\n')
            self.wfile.flush()
            while True:
                try:
                    event = EVENT_QUEUE.get()
                    data = f"data: {json.dumps(event)}\n\n"
                    self.wfile.write(data.encode('utf-8'))
                    self.wfile.flush()
                except BrokenPipeError:
                    break
            return
        if parsed.path == '/set_transpose':
            query = parse_qs(parsed.query)
            value = query.get('value', [None])[0]
            if value is not None:
                try:
                    set_transpose(int(value))
                    broadcast_current_pattern()
                    self.send_response(200)
                    self.send_header('Content-Type', 'application/json')
                    self.end_headers()
                    self.wfile.write(json.dumps({'transpose': get_transpose()}).encode('utf-8'))
                except ValueError:
                    self.send_response(400)
                    self.end_headers()
            else:
                self.send_response(400)
                self.end_headers()
            return
        if parsed.path == '/set_mode':
            query = parse_qs(parsed.query)
            mode = query.get('mode', [None])[0]
            if mode in ('notes', 'chords'):
                set_mode(mode)
                broadcast_current_pattern()
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                self.wfile.write(json.dumps({'mode': get_mode()}).encode('utf-8'))
            else:
                self.send_response(400)
                self.end_headers()
            return
        if parsed.path == '/set_instrument':
            query = parse_qs(parsed.query)
            instrument = query.get('instrument', [None])[0]
            if instrument in WEB_INSTRUMENTS:
                set_instrument(instrument)
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                self.wfile.write(json.dumps({'instrument': get_instrument()}).encode('utf-8'))
            else:
                self.send_response(400)
                self.end_headers()
            return
        if parsed.path == '/get_state':
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.end_headers()
            self.wfile.write(json.dumps({
                'transpose': get_transpose(),
                'mode': get_mode(),
                'instrument': get_instrument(),
            }).encode('utf-8'))
            return
        return super().do_GET()


def _get_frontend_dir():
    frontend_dir = Path(__file__).resolve().parent / 'frontend'
    dist_dir = frontend_dir / 'dist'
    return str(dist_dir if dist_dir.exists() else frontend_dir)


def start_web_server():
    frontend_dir = _get_frontend_dir()
    handler = lambda *args, **kwargs: FrontendHandler(*args, directory=frontend_dir, **kwargs)
    server = ThreadingHTTPServer(('0.0.0.0', WEB_PORT), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    print(f'Web UI available at http://localhost:{WEB_PORT}')
    return server


def broadcast_event(event):
    try:
        EVENT_QUEUE.put_nowait(event)
    except queue.Full:
        pass


def set_transpose(value):
    global TRANSPOSE
    with STATE_LOCK:
        TRANSPOSE = int(value)


def get_transpose():
    with STATE_LOCK:
        return TRANSPOSE


def set_mode(value):
    global CHORD_MODE
    with STATE_LOCK:
        CHORD_MODE = value


def get_mode():
    with STATE_LOCK:
        return CHORD_MODE


def set_instrument(value):
    global CURRENT_INSTRUMENT
    with STATE_LOCK:
        CURRENT_INSTRUMENT = value


def get_instrument():
    with STATE_LOCK:
        return CURRENT_INSTRUMENT


def set_current_pattern(pattern, octave, degrees):
    global CURRENT_PATTERN, CURRENT_OCTAVE, CURRENT_DEGREES
    with STATE_LOCK:
        CURRENT_PATTERN = pattern
        CURRENT_OCTAVE = octave
        CURRENT_DEGREES = degrees


def clear_current_pattern():
    global CURRENT_PATTERN, CURRENT_OCTAVE, CURRENT_DEGREES
    with STATE_LOCK:
        CURRENT_PATTERN = None
        CURRENT_OCTAVE = None
        CURRENT_DEGREES = None


def draw_landmarks(frame, landmarks):
    h, w = frame.shape[:2]
    for lm in landmarks:
        x, y = int(lm.x * w), int(lm.y * h)
        cv2.circle(frame, (x, y), 4, (0, 255, 0), -1)


def render_status(frame, note_name, freq, chord_mode, instrument, pattern_name, finger_states, hand_label):
    line_label = 'Chord' if chord_mode == 'chords' else 'Note'
    status_lines = [
        f'Hand: {hand_label}',
        f'Mode: {chord_mode}',
        f'Instrument: {instrument}',
        f'Pattern: {pattern_name}',
        f'{line_label}: {note_name} {freq:.0f} Hz' if freq else f'{line_label}: -',
        'Fingers: ' + ' '.join(f'{name}:{"up" if state else "dn"}' for name, state in zip(FINGER_NAMES, finger_states)),
    ]
    for i, line in enumerate(status_lines):
        cv2.putText(frame, line, (10, 30 + i * 25), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 0), 2)


def main(transpose, chord_mode, instrument, web_mode):
    cap = cv2.VideoCapture(0)
    if not cap.isOpened():
        print('Cannot open camera')
        return

    model_path = ensure_model_path()
    options = HandLandmarkerOptions(
        base_options=BaseOptions(model_asset_path=model_path),
        running_mode=vision_task_running_mode.VisionTaskRunningMode.IMAGE,
        num_hands=1,
        min_hand_detection_confidence=0.5,
        min_hand_presence_confidence=0.5,
        min_tracking_confidence=0.5,
    )

    landmarker = HandLandmarker.create_from_options(options)
    tone_player = None if web_mode else TonePlayer(instrument=instrument)
    current_pattern = None
    web_server = None
    set_transpose(transpose)
    set_mode(chord_mode)
    set_instrument(display_instrument_name(instrument, web_mode=web_mode))
    if web_mode:
        web_server = start_web_server()

    try:
        while True:
            ret, frame = cap.read()
            if not ret:
                break
            frame = cv2.flip(frame, 1)
            img_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            img_rgb = np.ascontiguousarray(img_rgb)
            mp_image = image_lib.Image(ImageFormat.SRGB, img_rgb)
            results = landmarker.detect(mp_image)

            pattern_name = 'none'
            note_name = '-'
            freq = 0.0
            hand_label = 'Unknown'
            finger_states = [False, False, False, False, False]

            if results.hand_landmarks:
                landmarks = results.hand_landmarks[0]
                if results.handedness and results.handedness[0]:
                    hand_label = results.handedness[0][0].category_name

                draw_landmarks(frame, landmarks)
                finger_states = fingers_extended(landmarks, hand_label)
                pat = match_pattern(finger_states)
                if pat is not None:
                    play_degree = 0 if pat == 7 else pat
                    play_octave = 5 if pat == 7 else 4
                    pattern_name = PATTERN_NAMES[pat]
                    if get_mode() == 'chords':
                        degrees = [play_degree, play_degree + 2, play_degree + 4]
                        notes = [degree_to_note_name(d, play_octave, transpose=get_transpose()) for d in degrees]
                        freqs = chord_frequencies(play_degree, octave=play_octave, transpose=get_transpose())
                        note_name = ' '.join(notes)
                        freq = freqs[0]
                    else:
                        degrees = [play_degree]
                        notes = [degree_to_note_name(play_degree, play_octave, transpose=get_transpose())]
                        freq = degree_to_freq(play_degree, octave=play_octave, transpose=get_transpose())
                        note_name = notes[0]
                    if web_mode:
                        if pat != current_pattern:
                            broadcast_event({
                                'type': 'note',
                                'notes': notes,
                                'pattern': PATTERN_NAMES[pat],
                                'mode': get_mode(),
                                'transpose': get_transpose(),
                            })
                            set_current_pattern(pat, play_octave, degrees)
                            current_pattern = pat
                    else:
                        current_pattern = pat
                        if chord_mode == 'chords':
                            tone_player.set_frequencies(freqs)
                        else:
                            tone_player.set_frequency(freq)
                else:
                    if web_mode and current_pattern is not None:
                        broadcast_event({'type': 'note_off'})
                    current_pattern = None
                    clear_current_pattern()
                    if tone_player:
                        tone_player.stop()
            else:
                if web_mode and current_pattern is not None:
                    broadcast_event({'type': 'note_off'})
                current_pattern = None
                clear_current_pattern()
                if tone_player:
                    tone_player.stop()

            render_status(frame, note_name, freq, get_mode(), get_instrument(), pattern_name, finger_states, hand_label)
            cv2.putText(frame, f'Transpose: {get_transpose()} semitones', (10, 190), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (200, 200, 200), 1)
            if web_mode:
                cv2.putText(frame, f'Web UI: http://localhost:{WEB_PORT}', (10, 215), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (200, 200, 200), 1)
            cv2.imshow('Finger Note Player', frame)

            if cv2.waitKey(1) & 0xFF == 27:
                break
    finally:
        if tone_player:
            tone_player.close()
        if web_server:
            web_server.shutdown()
        landmarker.close()
        cap.release()
        cv2.destroyAllWindows()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--transpose', type=int, default=0, help='Transpose in semitones')
    parser.add_argument('--mode', choices=['notes', 'chords'], default='notes', help='Play single notes or triad chords')
    parser.add_argument('--instrument', choices=['sine', 'square', 'triangle', 'sawtooth', 'grand_piano', 'electric_piano', 'guitar'], default='sine', help='Choose a playable instrument timbre')
    parser.add_argument('--web', action='store_true', help='Enable web frontend with Tone.js')
    args = parser.parse_args()
    main(args.transpose, args.mode, args.instrument, args.web)
