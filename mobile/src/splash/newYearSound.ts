import { useCallback, useEffect, useRef } from 'react';
import { createAudioPlayer, setAudioModeAsync, type AudioPlayer } from 'expo-audio';
import type { SharedValue } from 'react-native-reanimated';

import { MEDIA_AUDIO_MODE } from '../state/player';

/**
 * The New Year animation's soundtrack: one recording, written to the
 * animation's own timeline, so whatever moment the animation is at is the
 * moment to play from. Made for this app, no third-party audio.
 *
 * Like the streak moment (`streakSounds.ts`) it respects the phone's silent
 * switch and mixes with other apps' sound rather than stopping it. Browsers
 * refuse sound before the first tap, so on the web it usually stays silent.
 */
const SOUNDTRACK = require('../../assets/sounds/new-year.mp3');
const VOLUME = 0.9;
/** How long the end takes to fade when the animation leaves before it does. */
const FADE_MS = 600;

/** Fades out, then lets go of the player and puts the media mode back. */
function letGo(player: AudioPlayer | null) {
  let step = 0;
  const STEPS = 12;
  const timer = setInterval(() => {
    step += 1;
    try {
      if (player) player.volume = VOLUME * Math.max(0, 1 - step / STEPS);
    } catch {
      // Already gone; still finish below.
    }
    if (player && step < STEPS) return;
    clearInterval(timer);
    try {
      player?.remove();
    } catch {
      // Nothing left to release.
    }
    setAudioModeAsync(MEDIA_AUDIO_MODE).catch(() => {});
  }, FADE_MS / STEPS);
}

/**
 * Plays along with `time` while `on`. Returns `skipTo`, for when a tap hurries
 * the animation to a later moment.
 */
export function useNewYearSound(on: boolean, time: SharedValue<number>) {
  const playing = useRef<AudioPlayer | null>(null);

  useEffect(() => {
    if (!on) return;
    let closed = false;
    let player: AudioPlayer | null = null;
    // No sound until the silent-respecting mode is in place: the media mode
    // plays even on silent, which is wrong for a greeting in church.
    setAudioModeAsync({
      playsInSilentMode: false,
      interruptionMode: 'mixWithOthers',
      shouldPlayInBackground: false,
    })
      .then(() => {
        if (closed) return;
        const loading = createAudioPlayer(SOUNDTRACK);
        player = loading;
        loading.volume = VOLUME;
        const start = () => {
          if (closed || playing.current) return;
          playing.current = loading;
          // Loading took a moment: join the animation where it has got to.
          loading.seekTo(time.value).catch(() => {});
          loading.play();
        };
        if (loading.isLoaded) start();
        else {
          loading.addListener('playbackStatusUpdate', (status) => {
            if (status.isLoaded) start();
          });
        }
      })
      // Sound is a nicety: the animation goes on without it.
      .catch(() => {});
    return () => {
      closed = true;
      playing.current = null;
      letGo(player);
    };
  }, [on, time]);

  return useCallback(
    (seconds: number) => {
      // Already past it: let the celebration ring on.
      if (time.value >= seconds) return;
      playing.current?.seekTo(seconds).catch(() => {});
      // In a browser this tap is also what first allows any sound.
      playing.current?.play();
    },
    [time],
  );
}
