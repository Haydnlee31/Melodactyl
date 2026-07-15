const status = {
  connection: document.getElementById('connection'),
  sampler: document.getElementById('sampler-status'),
  lastEvent: document.getElementById('last-event'),
  activeNotes: document.getElementById('active-notes'),
  mode: document.getElementById('mode'),
  pattern: document.getElementById('pattern'),
};

const sampleBase = 'https://raw.githubusercontent.com/gleitz/midi-js-soundfonts/master/FluidR3_GM/acoustic_grand_piano-mp3/';
const samples = {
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

let sampler;
let activeNotes = new Set();

const eventSource = new EventSource('/events');
eventSource.addEventListener('open', () => {
  status.connection.textContent = 'connected';
});
eventSource.addEventListener('error', () => {
  status.connection.textContent = 'disconnected';
});
eventSource.addEventListener('message', (event) => {
  const payload = JSON.parse(event.data);
  status.lastEvent.textContent = JSON.stringify(payload);
  if (payload.type === 'note') {
    status.mode.textContent = payload.mode || '-';
    status.pattern.textContent = payload.pattern || '-';
    playNotes(payload.notes || []);
  } else if (payload.type === 'note_off') {
    stopNotes();
  }
});

function updateActiveNotes() {
  status.activeNotes.textContent = activeNotes.size ? Array.from(activeNotes).join(', ') : 'none';
}

async function createSampler() {
  sampler = new Tone.Sampler({
    urls: samples,
    release: 1.5,
    baseUrl: sampleBase,
    onload: () => {
      status.sampler.textContent = 'ready';
    },
  }).toDestination();
}

function normalizeNoteName(note) {
  return note.replace('↑', '5').replace('4', '4');
}

async function playNotes(notes) {
  if (!sampler) {
    return;
  }
  await Tone.start();
  stopNotes();
  notes.forEach((note) => {
    const normalized = normalizeNoteName(note);
    if (Object.keys(samples).includes(normalized)) {
      sampler.triggerAttack(normalized);
      activeNotes.add(normalized);
    }
  });
  updateActiveNotes();
}

function stopNotes() {
  if (!sampler) {
    return;
  }
  activeNotes.forEach((note) => sampler.triggerRelease(note));
  activeNotes.clear();
  updateActiveNotes();
}

createSampler();

document.body.addEventListener('click', async () => {
  if (Tone.context.state !== 'running') {
    await Tone.start();
    status.sampler.textContent = 'audio unlocked';
  }
});
