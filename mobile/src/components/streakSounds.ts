import { useCallback, useEffect, useMemo, useRef } from 'react';
import { createAudioPlayer, setAudioModeAsync, type AudioPlayer } from 'expo-audio';

import { MEDIA_AUDIO_MODE, usePlayer } from '../state/player';

/**
 * The streak moment's sounds: a tick for each step of the count, rising up a
 * pentatonic scale as the number climbs (any two of them sound fine together),
 * and a whoosh-and-chime when it lands. Made for this app
 * (`assets/sounds/*.wav`, synthesised, no third-party audio).
 *
 * The phone's silent switch is respected. The app's media player sets
 * `playsInSilentMode` so talks play on silent; that is right for a talk and
 * wrong for a celebration in church or class. So while the moment is open the
 * mode is switched to respect silent (and to mix with other apps, never pause
 * them), and the media mode is put back when it closes. If a talk is playing
 * right now, the moment stays quiet instead of fighting it.
 */
const TICKS = [
  require('../../assets/sounds/tick-0.wav'),
  require('../../assets/sounds/tick-1.wav'),
  require('../../assets/sounds/tick-2.wav'),
  require('../../assets/sounds/tick-3.wav'),
  require('../../assets/sounds/tick-4.wav'),
  require('../../assets/sounds/tick-5.wav'),
  require('../../assets/sounds/tick-6.wav'),
  require('../../assets/sounds/tick-7.wav'),
];
const LAND = require('../../assets/sounds/land.wav');

type Players = { ticks: AudioPlayer[]; land: AudioPlayer };

/** A sound is a nicety: a failure here (iOS can refuse the session) must never stop the count. */
function restart(player: AudioPlayer, volume: number) {
  try {
    player.volume = volume;
    player.seekTo(0).catch(() => {});
    player.play();
  } catch {
    // Carry on in silence.
  }
}

export function useStreakSounds() {
  const media = usePlayer();
  const players = useRef<Players | null>(null);

  useEffect(() => {
    // Decided once, when the moment opens.
    if (media.player.playing) return;
    let closed = false;
    let loaded: Players | null = null;
    // No sound until the silent-respecting mode is in place: if switching
    // fails, the media mode (which plays on silent) is still on, so stay quiet.
    setAudioModeAsync({ playsInSilentMode: false, interruptionMode: 'mixWithOthers', shouldPlayInBackground: false })
      .then(() => {
        if (closed) return;
        loaded = { ticks: TICKS.map((s) => createAudioPlayer(s)), land: createAudioPlayer(LAND) };
        players.current = loaded;
      })
      .catch(() => {});
    return () => {
      closed = true;
      players.current = null;
      loaded?.ticks.forEach((p) => p.remove());
      loaded?.land.remove();
      // Put the media mode back however setup ended, even mid-way.
      setAudioModeAsync(MEDIA_AUDIO_MODE).catch(() => {});
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  /** One step of the count; `progress` (0–1) picks how high the note is. */
  const tick = useCallback((progress: number) => {
    const ticks = players.current?.ticks;
    if (!ticks) return;
    restart(ticks[Math.min(ticks.length - 1, Math.floor(progress * ticks.length))], 0.75);
  }, []);

  const land = useCallback(() => {
    const p = players.current?.land;
    if (p) restart(p, 1);
  }, []);

  // Stable, so the count (which depends on it) never restarts mid-way.
  return useMemo(() => ({ tick, land }), [tick, land]);
}
