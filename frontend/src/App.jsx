import { useEffect, useMemo, useRef, useState } from 'react';
import * as Tone from 'tone';

const sampleBase = 'https://raw.githubusercontent.com/gleitz/midi-js-soundfonts/master/FluidR3_GM/acoustic_grand_piano-mp3/';
const guitarSampleBase = 'https://raw.githubusercontent.com/gleitz/midi-js-soundfonts/master/FluidR3_GM/acoustic_guitar_steel-mp3/';
const pianoSamples = {
  C4: 'C4.mp3',
  D4: 'D4.mp3',
  E4: 'E4.mp3',
  F4: 'F4.mp3',
  G4: 'G4.mp3',
  A4: 'A4.mp3',
  B4: 'B4.mp3',
  C5: 'C5.mp3',
  D5: 'D5.mp3',
  E5: 'E5.mp3',
  F5: 'F5.mp3',
  G5: 'G5.mp3',
  A5: 'A5.mp3',
  B5: 'B5.mp3',
};
const guitarSamples = {
  C4: 'C4.mp3',
  D4: 'D4.mp3',
  E4: 'E4.mp3',
  F4: 'F4.mp3',
  G4: 'G4.mp3',
  A4: 'A4.mp3',
  B4: 'B4.mp3',
  C5: 'C5.mp3',
  D5: 'D5.mp3',
  E5: 'E5.mp3',
  F5: 'F5.mp3',
  G5: 'G5.mp3',
  A5: 'A5.mp3',
  B5: 'B5.mp3',
};

const instrumentOptions = ['Piano', 'Electric Piano', 'Guitar', 'Synth'];
const modeOptions = ['notes', 'chords'];

function fallbackSynth() {
  return new Tone.PolySynth(Tone.Synth, {
    oscillator: { type: 'triangle' },
    envelope: { attack: 0.01, decay: 0.2, sustain: 0.4, release: 1.2 },
  }).toDestination();
}

function buildInstrument(type) {
  try {
    if (type === 'Piano') {
      return new Tone.Sampler({
        urls: pianoSamples,
        baseUrl: sampleBase,
        release: 1.4,
      }).toDestination();
    }
    if (type === 'Electric Piano') {
      return new Tone.PolySynth(Tone.FMSynth, {
        harmonicity: 3,
        modulationIndex: 10,
        oscillator: { type: 'triangle' },
        envelope: { attack: 0.01, decay: 0.2, sustain: 0.6, release: 1.2 },
      }).toDestination();
    }
    if (type === 'Guitar') {
      return new Tone.Sampler({
        urls: guitarSamples,
        baseUrl: guitarSampleBase,
        release: 2.6,
        attack: 0.01,
        volume: -4,
      }).toDestination();
    }
  } catch (error) {
    console.error('Instrument build failed:', error, type);
    return fallbackSynth();
  }

  return fallbackSynth();
}

function normalizeNoteName(note) {
  return note.replace('↑', '5');
}

export default function App() {
  const [connected, setConnected] = useState(false);
  const [status, setStatus] = useState('loading');
  const [mode, setMode] = useState('notes');
  const [pattern, setPattern] = useState('-');
  const [activeNotes, setActiveNotes] = useState([]);
  const [eventLog, setEventLog] = useState([]);
  const [instrument, setInstrument] = useState('Piano');
  const [transpose, setTranspose] = useState(0);
  const [cameraStatus, setCameraStatus] = useState('starting');
  const [cameraError, setCameraError] = useState('');
  const [audioUnlocked, setAudioUnlocked] = useState(false);
  const [pedalOn, setPedalOn] = useState(false);
  const [errorMessage, setErrorMessage] = useState('');
  const activeNotesRef = useRef(new Set());
  const instrumentRef = useRef(null);
  const currentInstrumentRef = useRef(instrument);
  const pedalOnRef = useRef(pedalOn);
  const eventSourceRef = useRef(null);
  const videoRef = useRef(null);

  const unlockAudio = async () => {
    if (!audioUnlocked) {
      await Tone.start();
      setAudioUnlocked(true);
    }
  };

  const audioHint = audioUnlocked ? 'Audio unlocked' : 'Click to enable audio playback';

  const togglePedal = () => {
    if (pedalOn) {
      stopNotes();
    }
    setPedalOn((prev) => !prev);
  };

  useEffect(() => {
    async function initCamera() {
      try {
        const stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: 'user' }, audio: false });
        if (videoRef.current) {
          videoRef.current.srcObject = stream;
          await videoRef.current.play();
        }
        setCameraStatus('ready');
      } catch (error) {
        setCameraStatus('unavailable');
        setCameraError(error.message);
      }
    }
    initCamera();

    const handleError = (event) => {
      const message = event?.message || String(event);
      console.error('Global error:', event);
      setErrorMessage(message);
    };
    const handleRejection = (event) => {
      const message = event?.reason ? String(event.reason) : 'Unhandled promise rejection';
      console.error('Unhandled rejection:', event);
      setErrorMessage(message);
    };
    window.addEventListener('error', handleError);
    window.addEventListener('unhandledrejection', handleRejection);

    return () => {
      window.removeEventListener('error', handleError);
      window.removeEventListener('unhandledrejection', handleRejection);
    };
  }, []);

  useEffect(() => {
    async function fetchState() {
      try {
        const res = await fetch('/get_state');
        const data = await res.json();
        setTranspose(data.transpose ?? 0);
        setMode(data.mode ?? 'notes');
        setInstrument(data.instrument ?? 'Piano');
      } catch (error) {
        console.warn('Unable to query backend state', error);
      }
    }
    fetchState();
  }, []);

  useEffect(() => {
    currentInstrumentRef.current = instrument;
  }, [instrument]);

  useEffect(() => {
    pedalOnRef.current = pedalOn;
  }, [pedalOn]);

  useEffect(() => {
    stopNotes();
    try {
      if (instrumentRef.current) {
        instrumentRef.current.dispose();
      }
      instrumentRef.current = buildInstrument(instrument);
      console.log('Instrument selected:', instrument, instrumentRef.current);
      setStatus('ready');
    } catch (error) {
      console.error('Error creating instrument:', error);
      setErrorMessage(`Instrument creation failed: ${error.message}`);
      instrumentRef.current = fallbackSynth();
    }

    return () => {
      if (instrumentRef.current) {
        instrumentRef.current.dispose();
      }
    };
  }, [instrument]);

  useEffect(() => {
    const source = new EventSource('/events');
    eventSourceRef.current = source;

    source.onopen = () => {
      setConnected(true);
    };

    source.onmessage = async (event) => {
      try {
        const payload = JSON.parse(event.data);
        console.log('SSE payload', payload);
        setEventLog((log) => [payload, ...log].slice(0, 8));
        if (payload.type === 'note') {
          setMode(payload.mode || 'notes');
          setPattern(payload.pattern || '-');
          setTranspose(payload.transpose ?? transpose);
          await playNotes(Array.isArray(payload.notes) ? payload.notes : []);
        } else if (payload.type === 'note_off') {
          if (!(currentInstrumentRef.current === 'Piano' && pedalOnRef.current)) {
            stopNotes();
          }
        }
      } catch (error) {
        console.error('SSE note handling error', error, event.data);
        setErrorMessage(`SSE note handling error: ${error.message}`);
        stopNotes();
      }
    };

    source.onerror = () => {
      setConnected(false);
      setStatus('disconnected');
    };

    return () => {
      source.close();
    };
  }, []);

  async function updateTranspose(value) {
    try {
      const res = await fetch(`/set_transpose?value=${encodeURIComponent(value)}`);
      if (!res.ok) {
        throw new Error(`Status ${res.status}`);
      }
      const data = await res.json();
      setTranspose(data.transpose ?? value);
    } catch (error) {
      console.warn('Failed to update transpose', error);
    }
  }

  async function updateMode(value) {
    try {
      const res = await fetch(`/set_mode?mode=${encodeURIComponent(value)}`);
      if (!res.ok) {
        throw new Error(`Status ${res.status}`);
      }
      const data = await res.json();
      setMode(data.mode ?? value);
    } catch (error) {
      console.warn('Failed to update mode', error);
    }
  }

  async function updateInstrument(value) {
    try {
      const res = await fetch(`/set_instrument?instrument=${encodeURIComponent(value)}`);
      if (!res.ok) {
        throw new Error(`Status ${res.status}`);
      }
      const data = await res.json();
      setInstrument(data.instrument ?? value);
    } catch (error) {
      console.warn('Failed to update instrument', error);
      setInstrument(value);
    }
  }

  async function playNotes(notes) {
    if (!instrumentRef.current) {
      console.warn('No instrument available for playNotes');
      return;
    }
    await unlockAudio();
    const sustainActive = currentInstrumentRef.current === 'Piano' && pedalOnRef.current;
    if (!sustainActive) {
      stopNotes();
    }

    console.log('Playing notes', notes, instrumentRef.current, { sustainActive });

    if (instrumentRef.current.loaded?.then) {
      try {
        await instrumentRef.current.loaded;
      } catch (error) {
        console.warn('Instrument load failed', error);
      }
    }

    const normalizedNotes = notes.map((note) => normalizeNoteName(note));
    const nextActiveNotes = sustainActive ? new Set(activeNotesRef.current) : new Set(normalizedNotes);

    for (const normalized of normalizedNotes) {
      try {
        if (sustainActive) {
          instrumentRef.current.triggerAttack(normalized);
          nextActiveNotes.add(normalized);
        } else if (instrumentRef.current.triggerAttackRelease) {
          instrumentRef.current.triggerAttackRelease(normalized, '1n');
        } else if (instrumentRef.current.triggerAttack) {
          instrumentRef.current.triggerAttack(normalized);
          nextActiveNotes.add(normalized);
        } else {
          throw new Error('Instrument has no trigger method');
        }
      } catch (error) {
        console.error('Play note error', error, normalized);
        setErrorMessage(`Play note error: ${error.message}`);
      }
    }

    activeNotesRef.current = nextActiveNotes;
    setActiveNotes(Array.from(activeNotesRef.current));
  }

  function stopNotes() {
    if (!instrumentRef.current) return;
    activeNotesRef.current.forEach((note) => {
      if (instrumentRef.current.triggerRelease) {
        instrumentRef.current.triggerRelease(note);
      }
    });
    activeNotesRef.current.clear();
    setActiveNotes([]);
  }

  const usefulNotes = useMemo(() => [...activeNotes].sort(), [activeNotes]);

  return (
    <div className="app-shell" onClick={unlockAudio}>
      <header>
        <h1>Melodactyl</h1>
        <p>Run <code>python cv_note_player.py --web</code>, then open this page after building the frontend.</p>
      </header>

      <section className="split-grid">
        <div className="camera-card">
          <h2>Camera Preview</h2>
          <video ref={videoRef} autoPlay muted playsInline className="camera-view" />
          <p className="camera-status">
            {cameraStatus === 'ready' ? 'Camera connected' : cameraStatus === 'starting' ? 'Starting camera…' : `Camera unavailable: ${cameraError}`}
          </p>
        </div>

        <div className="control-card">
          <h2>Controls</h2>
          <div className="field-row">
            <label htmlFor="transpose">Transpose</label>
            <input
              id="transpose"
              type="range"
              min="-12"
              max="12"
              step="1"
              value={transpose}
              onChange={(event) => updateTranspose(Number(event.target.value))}
            />
            <span>{transpose} semitones</span>
          </div>

          <div className="field-row">
            <label htmlFor="mode">Mode</label>
            <select id="mode" value={mode} onChange={(event) => updateMode(event.target.value)}>
              {modeOptions.map((option) => (
                <option key={option} value={option}>
                  {option}
                </option>
              ))}
            </select>
          </div>

          <div className="field-row">
            <label htmlFor="instrument">Instrument</label>
            <select id="instrument" value={instrument} onChange={(event) => updateInstrument(event.target.value)}>
              {instrumentOptions.map((option) => (
                <option key={option} value={option}>
                  {option}
                </option>
              ))}
            </select>
          </div>

          <div className="field-row">
            <label htmlFor="pedal">Piano pedal</label>
            <button type="button" id="pedal" onClick={togglePedal} className="stop-button">
              {pedalOn ? 'Pedal ON' : 'Pedal OFF'}
            </button>
            <span style={{ color: instrument === 'Piano' ? '#94a3b8' : '#f59e0b' }}>
              {instrument === 'Piano'
                ? `Sustain is ${pedalOn ? 'enabled' : 'disabled'}`
                : 'Pedal only works for Piano'}
            </span>
          </div>

          <button type="button" onClick={stopNotes} className="stop-button">
            Stop notes
          </button>
          <button type="button" onClick={unlockAudio} className="stop-button">
            {audioUnlocked ? 'Audio enabled' : 'Enable audio'}
          </button>
          <p style={{ marginTop: '12px', color: '#94a3b8' }}>{audioHint}</p>
        </div>
      </section>

      <section className="status-grid">
        <div className="status-card">
          <h2>Live Status</h2>
          <p>Connection: <strong>{connected ? 'Connected' : 'Disconnected'}</strong></p>
          <p>Mode: <strong>{mode}</strong></p>
          <p>Instrument: <strong>{instrument}</strong></p>
          <p>Pedal: <strong>{pedalOn ? 'ON' : 'OFF'}</strong></p>
          <p>Pattern: <strong>{pattern}</strong></p>
          <p>Active notes: <strong>{usefulNotes.join(', ') || 'none'}</strong></p>
          {errorMessage ? <p style={{ color: '#fb7185' }}>Error: {errorMessage}</p> : null}
        </div>

        <div className="status-card">
          <h2>Event Log</h2>
          <ul className="event-log">
            {eventLog.map((entry, idx) => (
              <li key={idx}>
                <code>{JSON.stringify(entry)}</code>
              </li>
            ))}
          </ul>
        </div>
      </section>

      <footer>
        <p>Click anywhere on the page to unlock audio if playback is blocked by your browser.</p>
      </footer>
    </div>
  );
}
