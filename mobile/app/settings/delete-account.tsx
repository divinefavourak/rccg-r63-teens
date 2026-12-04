import { useCallback, useEffect, useState } from 'react';
import { ScrollView, Text, View } from 'react-native';
import { useRouter } from 'expo-router';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { ApiError } from '../../src/api/client';
import { Icon } from '../../src/components/Icon';
import { useAuth } from '../../src/state/auth';
import { Button } from '../../src/ui/Button';
import { TextField } from '../../src/ui/inputs';
import { BackHeader, KeyboardView } from '../../src/ui/screen';
import { useTokens } from '../../src/theme/ThemeProvider';

/** What goes, said plainly before anyone types anything. */
const GOES = [
  'Your profile, photo and sign-in',
  'Your streak, progress and saved items',
  'Places you hold for free events',
];

/**
 * Delete account (`POST /auth/me/delete/`).
 *
 * At once and for good, which the screen says before it asks for anything.
 * Confirmed with the password; an account made with Google or a code has none,
 * so it types DELETE instead. A paid ticket is not lost: it stays booked under
 * the name and email it was bought with.
 */
export default function DeleteAccountScreen() {
  const router = useRouter();
  const insets = useSafeAreaInsets();
  const tokens = useTokens();
  const { user, deleteAccount, refreshUser } = useAuth();

  // An account card remembered before `has_password` existed does not say
  // which confirmation the server wants, so ask it before offering either.
  const known = typeof user?.has_password === 'boolean';
  const usesPassword = user?.has_password === true;
  const [checkFailed, setCheckFailed] = useState(false);
  const check = useCallback(() => {
    setCheckFailed(false);
    refreshUser().catch(() => setCheckFailed(true));
  }, [refreshUser]);
  useEffect(() => {
    if (!known) check();
    // Once, on opening; "Try again" calls it after that.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const [value, setValue] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const ready =
    known && (usesPassword ? value.length > 0 : value.trim().toUpperCase() === 'DELETE');
  const back = () => (router.canGoBack() ? router.back() : router.replace('/settings'));

  const remove = useCallback(async () => {
    setBusy(true);
    setError(null);
    try {
      await deleteAccount(usesPassword ? { password: value } : { confirm: 'DELETE' });
      // Signed out now: Today is where a guest starts.
      router.replace('/');
    } catch (err) {
      setBusy(false);
      setError(
        err instanceof ApiError && err.status !== 0 && err.status < 500
          ? err.message
          : 'Could not reach Faith Tribe. Check your connection and try again.',
      );
    }
  }, [deleteAccount, usesPassword, value, router]);

  return (
    <View className="flex-1 bg-surf-base">
      <BackHeader title="Delete account" onBack={back} />

      <KeyboardView>
        <ScrollView
          showsVerticalScrollIndicator={false}
          keyboardShouldPersistTaps="handled"
          keyboardDismissMode="on-drag"
          contentContainerStyle={{ gap: 16, paddingHorizontal: 20, paddingTop: 8, paddingBottom: 24 }}
        >
          <View className="gap-2">
            <Text
              accessibilityRole="header"
              className="font-ui-xb text-[32px] leading-10 tracking-[-0.64px] text-ink-1"
            >
              Delete your account
            </Text>
            <Text className="font-ui text-[16px] leading-6 text-ink-2">
              This happens straight away and cannot be undone.
            </Text>
          </View>

          <View className="w-full gap-3 rounded-xl bg-surf-sunken p-4">
            <Text className="font-ui-sb text-[16px] leading-6 text-ink-1">What is deleted</Text>
            {GOES.map((line) => (
              <View key={line} className="flex-row items-start gap-3">
                <Icon name="close" size={20} color={tokens.text2} />
                <Text className="flex-1 font-ui text-[14px] leading-5 text-ink-1">{line}</Text>
              </View>
            ))}
            <View className="flex-row items-start gap-3 pt-1">
              <Icon name="ticket" size={20} color={tokens.text2} />
              <Text className="flex-1 font-ui text-[14px] leading-5 text-ink-1">
                A ticket you have paid for still works at the door. It stays booked under the
                name and email you bought it with.
              </Text>
            </View>
          </View>

          {!known ? (
            <View accessibilityLiveRegion="polite" className="w-full gap-3">
              <Text className="font-ui text-[14px] leading-5 text-ink-2">
                {checkFailed
                  ? 'We could not check your account. Check your connection and try again.'
                  : 'Checking your account…'}
              </Text>
              {checkFailed && <Button label="Try again" variant="secondary" onPress={check} />}
            </View>
          ) : usesPassword ? (
            <TextField
              label="Your password"
              value={value}
              onChange={(v) => {
                setValue(v);
                setError(null);
              }}
              secureTextEntry
              autoCapitalize="none"
              autoComplete="current-password"
              textContentType="password"
              error={error ?? undefined}
              hint="To be sure it is you."
            />
          ) : (
            <TextField
              label="Type DELETE to confirm"
              value={value}
              onChange={(v) => {
                setValue(v);
                setError(null);
              }}
              autoCapitalize="characters"
              placeholder="DELETE"
              error={error ?? undefined}
              hint="You signed up without a password, so this confirms it instead."
            />
          )}
        </ScrollView>

        <View className="gap-1 px-5 pt-3" style={{ paddingBottom: Math.max(insets.bottom, 16) }}>
          <Button
            label="Delete my account"
            variant="danger"
            onPress={remove}
            loading={busy}
            disabled={!ready}
            className="w-full"
          />
          <Button label="Keep my account" variant="tertiary" onPress={back} className="w-full" />
        </View>
      </KeyboardView>
    </View>
  );
}
