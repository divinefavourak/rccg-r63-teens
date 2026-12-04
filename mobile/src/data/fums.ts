/**
 * API.Bible's fair-use reporting (FUMS), for the web app only.
 *
 * NLT, NKJV and The Message come from API.Bible, which asks every web page
 * that shows their text to report it: one request to fums.api.bible with the
 * `fums_token` the server passes on with the chapter, an anonymous id for this
 * browser and one for this visit (docs.api.bible/guides/fair-use). An app from
 * the app stores with no web side is exempt, so on a phone this does nothing.
 *
 * Nothing about the teen is sent: no account id, no name. A failed report is
 * dropped; it must never get in the way of reading.
 */
import { Platform } from 'react-native';

const DEVICE_KEY = 'faithtribe.fumsDevice';

function randomId(): string {
  try {
    return crypto.randomUUID();
  } catch {
    return `${Date.now().toString(36)}${Math.random().toString(36).slice(2)}`;
  }
}

/** A new one each time the app is opened: API.Bible's "session". */
const SESSION = randomId();

/** Kept in this browser, so API.Bible can count devices rather than visits. */
function deviceId(): string {
  try {
    let id = localStorage.getItem(DEVICE_KEY);
    if (!id) {
      id = randomId();
      localStorage.setItem(DEVICE_KEY, id);
    }
    return id;
  } catch {
    // Private mode or storage turned off: this visit stands in for the device.
    return SESSION;
  }
}

/** Report that a chapter from API.Bible is on screen. A no-op without a token. */
export function reportScriptureView(token: string | null | undefined): void {
  if (Platform.OS !== 'web' || !token) return;
  const query = new URLSearchParams({ t: token, dId: deviceId(), sId: SESSION });
  // `no-cors`: the answer is a tracking pixel nobody needs to read.
  fetch(`https://fums.api.bible/f3?${query.toString()}`, { mode: 'no-cors', keepalive: true }).catch(
    () => {},
  );
}
