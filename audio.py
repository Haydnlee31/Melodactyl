import numpy as np
import sounddevice as sd

SAMPLE_RATE = 44100
PLUCK_DECAY = 0.996
INSTRUMENTS = ['sine', 'square', 'triangle', 'sawtooth', 'piano', 'grand_piano', 'electric_piano', 'guitar']


def _generate_wave(frequency, t, instrument):
    phase = 2 * np.pi * frequency * t
    if instrument == 'square':
        return np.sign(np.sin(phase))
    if instrument == 'triangle':
        return 2 / np.pi * np.arcsin(np.sin(phase))
    if instrument == 'sawtooth':
        return 2 * (frequency * t - np.floor(0.5 + frequency * t))
    if instrument in ('piano', 'grand_piano'):
        attack_time = 0.008
        sustain_level = 0.84
        decay_speed = 0.8
        attack_env = np.minimum(1.0, t / attack_time)
        sustain_env = sustain_level + (1.0 - sustain_level) * np.exp(-t * decay_speed)
        env = attack_env * sustain_env

        partials = [1.0, 0.72, 0.52, 0.35, 0.24, 0.16, 0.10, 0.06]
        stretch = [1.0, 2.007, 3.015, 4.023, 5.034, 6.049, 7.067, 8.088]
        wave = np.zeros_like(t)
        for amp, factor in zip(partials, stretch):
            wave += amp * np.sin(2 * np.pi * frequency * factor * t)

        hammer = 0.06 * np.random.normal(size=t.shape) * np.exp(-140.0 * t)
        body = 0.58 * np.tanh(wave + hammer)
        return body * env
    if instrument == 'electric_piano':
        attack = np.minimum(1.0, t * 90.0)
        mod = np.sin(2 * np.pi * frequency * 1.98 * t)
        carrier = np.sin(phase + 0.5 * mod)
        wave = carrier + 0.35 * np.sin(2 * phase) + 0.2 * np.sin(3 * phase)
        return attack * 0.6 * np.tanh(wave)
    return np.sin(phase)


def _sine_callback(outdata, frames, time, status, state):
    freqs = state.get('frequencies', [])
    if not freqs or all(f <= 0 for f in freqs):
        outdata[:] = np.zeros((frames, 1), dtype=np.float32)
        return

    instrument = state.get('instrument', 'sine')
    wave = np.zeros(frames, dtype=np.float32)

    if instrument == 'guitar':
        strings = state.get('guitar_strings', {})
        if not strings:
            outdata[:] = np.zeros((frames, 1), dtype=np.float32)
            return

        for string_state in strings.values():
            buf = string_state['buffer']
            pos = string_state['pos']
            N = buf.shape[0]
            for i in range(frames):
                sample = buf[pos]
                next_sample = PLUCK_DECAY * 0.5 * (sample + buf[(pos + 1) % N])
                buf[pos] = next_sample
                wave[i] += sample
                pos = (pos + 1) % N
            string_state['pos'] = pos

        wave *= state['amplitude'] / max(len(strings), 1)
    else:
        t = state.get('note_time', 0.0) + np.arange(frames) / SAMPLE_RATE
        for frequency in freqs:
            wave += _generate_wave(frequency, t, instrument)
        wave *= state['amplitude'] / max(len(freqs), 1)
        state['phase'] = (state['phase'] + frames) % SAMPLE_RATE
        state['note_time'] = state.get('note_time', 0.0) + frames / SAMPLE_RATE

    outdata[:, 0] = wave.astype(np.float32)


class TonePlayer:
    def __init__(self, sample_rate=SAMPLE_RATE, instrument='sine'):
        self.state = {
            'frequencies': [],
            'amplitude': 0.2,
            'phase': 0,
            'note_time': 0.0,
            'instrument': instrument,
            'guitar_strings': {},
        }
        self.stream = sd.OutputStream(
            samplerate=sample_rate,
            channels=1,
            dtype='float32',
            callback=lambda outdata, frames, time, status: _sine_callback(outdata, frames, time, status, self.state),
        )
        self.stream.start()

    def set_instrument(self, instrument):
        if instrument not in INSTRUMENTS:
            raise ValueError(f'Unsupported instrument: {instrument}')
        if instrument == 'piano':
            instrument = 'grand_piano'
        self.state['instrument'] = instrument
        self.state['guitar_strings'] = {}

    def set_frequency(self, frequency, amplitude=0.2):
        self.set_frequencies([frequency], amplitude=amplitude)

    def set_frequencies(self, frequencies, amplitude=0.2):
        freqs = [float(f) for f in frequencies if f > 0]
        self.state['amplitude'] = float(amplitude)
        if freqs == self.state.get('frequencies', []):
            return
        self.state['frequencies'] = freqs
        self.state['phase'] = 0
        self.state['note_time'] = 0.0
        if self.state['instrument'] == 'guitar':
            self.state['guitar_strings'] = {}
            for frequency in freqs:
                period = max(2, int(round(SAMPLE_RATE / frequency)))
                noise = np.random.uniform(-1.0, 1.0, period).astype(np.float32)
                self.state['guitar_strings'][frequency] = {
                    'buffer': noise,
                    'pos': 0,
                }
        else:
            self.state['guitar_strings'] = {}

    def stop(self):
        self.state['frequencies'] = []
        self.state['guitar_strings'] = {}

    def close(self):
        self.stop()
        if self.stream:
            self.stream.stop()
            self.stream.close()


if __name__ == '__main__':
    player = TonePlayer()
    try:
        player.set_frequency(440.0)
        sd.sleep(500)
    finally:
        player.close()
