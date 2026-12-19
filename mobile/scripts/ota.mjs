#!/usr/bin/env node
/**
 * Publishes the app's JavaScript and images to installed phones, without a
 * new APK:
 *
 *   npm run update -- "Streak fire colours"
 *
 * The update goes to the `production` channel, which every production APK
 * built since over-the-air updates were added listens to. The phone downloads
 * it in the background and offers to restart into it the next time the app
 * comes back to the screen (or uses it at the next launch).
 *
 * Only JavaScript and assets travel this way. A change to native code (a new
 * Expo module or React Native library, a permission, the icon, app.json's
 * plugins) needs a new APK: bump "version" in app.json, then build. The
 * runtime version follows "version", so an update never lands on an APK
 * whose native code it does not match.
 */
import { execFileSync } from 'node:child_process';

const message = process.argv.slice(2).join(' ').trim();
if (!message) {
  console.error('Say what changed: npm run update -- "Streak fire colours"');
  process.exit(1);
}

execFileSync(
  'npx',
  [
    'eas-cli', 'update',
    '--channel', 'production',
    // Required from Expo SDK 55: which EAS environment's variables to use.
    '--environment', 'production',
    '--message', message,
    '--non-interactive',
  ],
  {
    stdio: 'inherit',
    // Bundled into the update, exactly as the production build profile does.
    env: { ...process.env, EXPO_PUBLIC_API_URL: 'https://api.thefaithtribe.live/api/v1' },
  },
);
