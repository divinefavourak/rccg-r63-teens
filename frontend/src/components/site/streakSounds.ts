/*
  The streak moment's sounds on the website: a tick for each step of the count,
  rising up a pentatonic scale as the number climbs, and a whoosh-and-chime when
  it lands. The same files as the app (public/sounds/*.wav, made for this
  project, no third-party audio).

  Web Audio rather than <audio> elements: a tick has to start on the frame the
  number changes, and an <audio> element can lag or drop when restarted fast.
  Browsers only let audio start after the person has interacted with the page,
  so the context is created and unlocked on their first tap or click.
*/

const TICK_URLS = Array.from({ length: 8 }, (_, i) => `/sounds/tick-${i}.wav`);
const LAND_URL = '/sounds/land.wav';

let ctx: AudioContext | null = null;
let ticks: AudioBuffer[] = [];
let land: AudioBuffer | null = null;
let loading = false;

const context = (): AudioContext | null => {
    if (ctx) return ctx;
    const Ctor = window.AudioContext ?? (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!Ctor) return null;
    ctx = new Ctor();
    return ctx;
};

const load = async (url: string, audio: AudioContext) => {
    const res = await fetch(url);
    return audio.decodeAudioData(await res.arrayBuffer());
};

/** Fetch and decode the sounds, and unlock audio on the next tap or click. */
export const warmStreakSounds = () => {
    if (loading || typeof window === 'undefined') return;
    loading = true;
    const unlock = () => {
        const audio = context();
        if (!audio) return;
        audio.resume().catch(() => {});
        Promise.all(TICK_URLS.map((u) => load(u, audio)))
            .then((buffers) => {
                ticks = buffers;
            })
            .catch(() => {});
        load(LAND_URL, audio)
            .then((buffer) => {
                land = buffer;
            })
            .catch(() => {});
    };
    window.addEventListener('pointerdown', unlock, { once: true, capture: true });
    window.addEventListener('keydown', unlock, { once: true, capture: true });
};

const play = (buffer: AudioBuffer | null | undefined, volume: number) => {
    if (!buffer || !ctx || ctx.state !== 'running') return;
    const source = ctx.createBufferSource();
    const gain = ctx.createGain();
    gain.gain.value = volume;
    source.buffer = buffer;
    source.connect(gain).connect(ctx.destination);
    source.start();
};

/** One step of the count; `progress` (0–1) picks how high the note is. */
export const playTick = (progress: number) =>
    play(ticks[Math.min(ticks.length - 1, Math.floor(progress * ticks.length))], 0.6);

export const playLand = () => play(land, 0.9);
