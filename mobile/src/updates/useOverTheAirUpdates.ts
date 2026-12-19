import { useEffect, useRef } from 'react';
import { Alert, AppState, type AppStateStatus } from 'react-native';
import * as Updates from 'expo-updates';

/**
 * Over-the-air updates: a JavaScript change published with `npm run update`
 * reaches installed apps without a new APK.
 *
 * Expo already checks once at launch and applies what it downloads at the
 * next launch. People rarely close the app, though, so this also checks each
 * time the app comes back to the screen, and downloads quietly.
 *
 * A downloaded update, whether this hook fetched it or Expo's own launch
 * check did, is offered the next time the app comes back to the screen. It
 * asks rather than restarting on its own: coming back to the app does not
 * mean nothing is half-done (a receipt being filled in while the bank app
 * was open, say). "Later" leaves it for the next launch, which applies it
 * anyway, and it does not ask again for the same update.
 *
 * Off in development (Metro serves the code) and on the web (Vercel does).
 */
export function useOverTheAirUpdates() {
  const enabled = !__DEV__ && Updates.isEnabled;
  const { isUpdatePending, downloadedUpdate } = Updates.useUpdates();

  const pending = useRef(false);
  const updateId = useRef<string | undefined>(undefined);
  pending.current = enabled && isUpdatePending;
  updateId.current = downloadedUpdate?.updateId;

  useEffect(() => {
    if (!enabled) return;

    let checking = false;
    let asking = false;
    let offered: string | undefined;

    const check = async () => {
      if (checking || pending.current) return;
      checking = true;
      try {
        const found = await Updates.checkForUpdateAsync();
        if (found.isAvailable) await Updates.fetchUpdateAsync();
      } catch {
        // Offline or Expo unreachable: try again next time.
      } finally {
        checking = false;
      }
    };

    const offer = () => {
      const id = updateId.current ?? 'pending';
      if (asking || offered === id) return;
      asking = true;
      offered = id;
      Alert.alert(
        'A new version is ready',
        'Restart Faith Tribe now to use it? Anything you are typing will be lost.',
        [
          { text: 'Later', style: 'cancel', onPress: () => { asking = false; } },
          {
            text: 'Restart',
            onPress: () => {
              asking = false;
              Updates.reloadAsync().catch(() => {});
            },
          },
        ],
        { cancelable: true, onDismiss: () => { asking = false; } },
      );
    };

    let previous: AppStateStatus = AppState.currentState;
    const subscription = AppState.addEventListener('change', (next) => {
      const returning = previous !== 'active' && next === 'active';
      previous = next;
      if (!returning) return;
      if (pending.current) offer();
      else void check();
    });

    void check();
    return () => subscription.remove();
  }, [enabled]);
}
