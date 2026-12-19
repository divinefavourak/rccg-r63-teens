import { useEffect } from 'react';
import { AppState, type AppStateStatus } from 'react-native';
import * as Updates from 'expo-updates';

/**
 * Over-the-air updates: a JavaScript change published with `npm run update`
 * reaches installed apps without a new APK.
 *
 * Expo already checks once at launch and applies what it downloads at the
 * next launch. People rarely close the app, though, so this also checks each
 * time the app comes back to the screen, and downloads quietly. A downloaded
 * update is applied the next time the app comes back from the background:
 * a moment when nobody is half-way through typing something.
 *
 * Off in development (Metro serves the code) and on the web (Vercel does).
 */
export function useOverTheAirUpdates() {
  useEffect(() => {
    if (__DEV__ || !Updates.isEnabled) return;

    let ready = false;
    let checking = false;

    const check = async () => {
      if (checking || ready) return;
      checking = true;
      try {
        const found = await Updates.checkForUpdateAsync();
        if (found.isAvailable) {
          const fetched = await Updates.fetchUpdateAsync();
          ready = fetched.isNew;
        }
      } catch {
        // Offline or Expo unreachable: try again next time.
      } finally {
        checking = false;
      }
    };

    let previous: AppStateStatus = AppState.currentState;
    const subscription = AppState.addEventListener('change', (next) => {
      const returning = previous !== 'active' && next === 'active';
      previous = next;
      if (!returning) return;
      if (ready) {
        Updates.reloadAsync().catch(() => {});
      } else {
        void check();
      }
    });

    void check();
    return () => subscription.remove();
  }, []);
}
