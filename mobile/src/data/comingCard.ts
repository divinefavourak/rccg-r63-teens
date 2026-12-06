import { Platform } from 'react-native';
import * as Clipboard from 'expo-clipboard';
import { File, Paths } from 'expo-file-system';
import * as Sharing from 'expo-sharing';

import type { ComingCard } from '../api/types';

/** What happened when the teen tapped Share, for the line under the button. */
export type ShareOutcome = 'shared' | 'downloaded' | 'unavailable';

export interface ShareResult {
  outcome: ShareOutcome;
  /** Whether the caption made it onto the clipboard. When not, the screen shows it to copy by hand. */
  copied: boolean;
}

/**
 * Hand an "I'm coming" card to the phone's share sheet.
 *
 * The words and link are copied first, every time. Android's share sheet
 * takes a picture or words, not both, and WhatsApp drops the words when a
 * picture comes with them; with them copied, the teen pastes them as the
 * caption wherever the picture lands.
 *
 * On Android the card is written to the cache and shared as a file. In a
 * browser (the web app on an iPhone) it goes to the Web Share sheet where
 * files can be shared, and is downloaded where they cannot, as on a desktop.
 */
export async function shareComingCard(card: ComingCard): Promise<ShareResult> {
  const copied = await Clipboard.setStringAsync(card.share_text).then(
    (ok) => ok !== false,
    () => false,
  );
  return { outcome: await shareImage(card), copied };
}

async function shareImage(card: ComingCard): Promise<ShareOutcome> {
  if (Platform.OS === 'web') return shareOnWeb(card);

  const base64 = card.image.slice(card.image.indexOf(',') + 1);
  const file = new File(Paths.cache, card.filename);
  if (file.exists) file.delete();
  file.create();
  file.write(base64, { encoding: 'base64' });

  if (!(await Sharing.isAvailableAsync())) return 'unavailable';
  await Sharing.shareAsync(file.uri, {
    mimeType: 'image/jpeg',
    dialogTitle: 'Share your card',
  });
  return 'shared';
}

async function shareOnWeb(card: ComingCard): Promise<ShareOutcome> {
  const blob = await (await fetch(card.image)).blob();
  // `File` here is expo-file-system's; the browser's is on globalThis.
  const BrowserFile = globalThis.File;
  const picture = new BrowserFile([blob], card.filename, { type: 'image/jpeg' });

  if (typeof navigator !== 'undefined' && navigator.canShare?.({ files: [picture] })) {
    try {
      await navigator.share({ files: [picture], text: card.share_text });
      return 'shared';
    } catch (err) {
      // Closing the sheet is a choice, not a failure.
      if (err instanceof Error && err.name === 'AbortError') return 'shared';
    }
  }

  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = card.filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
  return 'downloaded';
}
