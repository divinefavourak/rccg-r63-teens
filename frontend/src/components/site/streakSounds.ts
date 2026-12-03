/*
  The streak moment's sounds on the website: a tick for each step of the count,
  rising up a pentatonic scale as the number climbs, and a whoosh-and-chime when
  it lands. The same files as the app (public/sounds/*.wav, made for this
  project, no third-party audio).

  Web Audio rather than <audio> elements: a tick has to start on the frame the
  number changes, and an <audio> element can lag or drop when restarted fast.

  Browsers only let audio start after a gesture that grants "activation": a
  mouse press, a key, or the END of a touch (pointerup), not its start. So the
  context is resumed on each of those until it is running, and the files are
  fetched once, on the first of them, whichever it is.
*/

const TICK_URLS = Array.from({ length: 8 }, (_, i) => `/sounds/tick-${i}.wav`);
const LAND_URL = '/sounds/land.wav';
/** How late a cue may still play if its file is still arriving (ms). A late tick sounds wrong. */
const TICK_PATIENCE = 120;
const LAND_PATIENCE = 1500;

let ctx: AudioContext | null = null;
/** By index, so one file that fails does not silence the rest. */
const ticks: (AudioBuffer | undefined)[] = [];
let land: AudioBuffer | undefined;
/**
 * One load job per file, started once and shared by every gesture and cue. Each
 * settles to whether its file arrived, so a cue can wait on exactly its own.
 */
let tickJobs: Promise<boolean>[] = [];
let landJob: Promise<boolean> | null = null;
let listening = false;

const context = (): AudioContext | null => {
    if (ctx) return ctx;
    const Ctor =
        window.AudioContext ?? (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!Ctor) return null;
    ctx = new Ctor();
    return ctx;
};

const load = async (url: string, audio: AudioContext) => {
    const res = await fetch(url);
    if (!res.ok) throw new Error(`${url}: ${res.status}`);
    return audio.decodeAudioData(await res.arrayBuffer());
};

const loadAssets = (audio: AudioContext) => {
    if (landJob) return;
    tickJobs = TICK_URLS.map((url, i) =>
        load(url, audio).then(
            (buffer) => {
                ticks[i] = buffer;
                return true;
            },
            () => false,
        ),
    );
    landJob = load(LAND_URL, audio).then(
        (buffer) => {
            land = buffer;
            return true;
        },
        () => false,
    );
};

/** Resolves when the first of these files arrives (never, if none do). */
const firstOf = (jobs: Promise<boolean>[]) =>
    new Promise<void>((resolve) => jobs.forEach((job) => job.then((ok) => ok && resolve())));

const EVENTS = ['pointerdown', 'pointerup', 'keydown'] as const;

const stopListening = () => {
    EVENTS.forEach((type) => window.removeEventListener(type, unlock, true));
    listening = false;
};

function unlock(event: Event) {
    // A touch only grants activation when it ends; its pointerdown would be refused.
    if (event.type === 'pointerdown' && (event as PointerEvent).pointerType !== 'mouse') return;
    const audio = context();
    if (!audio) return stopListening();
    loadAssets(audio);
    audio
        .resume()
        .then(() => {
            if (audio.state === 'running') stopListening();
        })
        .catch(() => {});
}

/** Fetch and decode the sounds, and unlock audio on the next gesture that allows it. */
export const warmStreakSounds = () => {
    if (listening || typeof window === 'undefined' || ctx?.state === 'running') return;
    listening = true;
    EVENTS.forEach((type) => window.addEventListener(type, unlock, true));
};

const start = (audio: AudioContext, buffer: AudioBuffer, volume: number) => {
    const source = audio.createBufferSource();
    const gain = audio.createGain();
    gain.gain.value = volume;
    source.buffer = buffer;
    source.connect(gain).connect(audio.destination);
    source.start();
};

/**
 * Play a cue now, or as soon as its file and the audio context are ready,
 * unless that is more than `patience` ms late.
 */
const play = (
    pick: () => AudioBuffer | undefined,
    arrival: () => Promise<unknown> | null,
    volume: number,
    patience: number,
) => {
    const audio = ctx;
    if (!audio) return;
    const asked = performance.now();
    const go = () => {
        const buffer = pick();
        if (!buffer) return;
        const inTime = () => performance.now() - asked <= patience;
        if (audio.state === 'running') {
            if (inTime()) start(audio, buffer, volume);
            return;
        }
        audio
            .resume()
            .then(() => {
                if (audio.state === 'running' && inTime()) start(audio, buffer, volume);
            })
            .catch(() => {});
    };
    if (pick()) go();
    else arrival()?.then(go);
};

/** The note for this point in the count, or the nearest one that loaded. */
const tickFor = (progress: number) => () => {
    const want = Math.min(TICK_URLS.length - 1, Math.floor(progress * TICK_URLS.length));
    for (let d = 0; d < TICK_URLS.length; d++) {
        const buffer = ticks[want - d] ?? ticks[want + d];
        if (buffer) return buffer;
    }
    return undefined;
};

/** One step of the count; `progress` (0–1) picks how high the note is. */
export const playTick = (progress: number) =>
    // No tick has arrived yet: wait for whichever comes first (tickFor picks the nearest).
    play(tickFor(progress), () => (tickJobs.length ? firstOf(tickJobs) : null), 0.6, TICK_PATIENCE);

/** Waits on the landing file alone, so slow ticks never hold it back. */
export const playLand = () =>
    play(
        () => land,
        () => landJob,
        0.9,
        LAND_PATIENCE,
    );
