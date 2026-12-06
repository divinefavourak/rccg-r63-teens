import { useCallback, useEffect, useRef, useState } from 'react';
import { Pressable, ScrollView, Text, View } from 'react-native';
import { useLocalSearchParams, useRouter } from 'expo-router';
import { Image } from 'expo-image';
import * as ImagePicker from 'expo-image-picker';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { useComingCard, useMyRegistrations } from '../../src/api/queries';
import type {
  ComingCard,
  ComingCardInput,
  ComingCardPhotoSource,
  ComingCardPhrase,
  ComingCardTheme,
} from '../../src/api/types';
import { Icon } from '../../src/components/Icon';
import { shareComingCard, type ShareOutcome } from '../../src/data/comingCard';
import { useAuth } from '../../src/state/auth';
import { Button } from '../../src/ui/Button';
import { ChipRow } from '../../src/ui/inputs';
import { BackHeader, EmptyState, Skeleton } from '../../src/ui/screen';
import { useTokens } from '../../src/theme/ThemeProvider';

const PHRASES: { value: ComingCardPhrase; label: string }[] = [
  { value: 'coming', label: 'I’m coming!' },
  { value: 'there', label: 'I’ll be there!' },
];

const PHOTOS: { value: ComingCardPhotoSource; label: string }[] = [
  { value: 'profile', label: 'My profile photo' },
  { value: 'upload', label: 'Another photo' },
  { value: 'none', label: 'No photo' },
];

/** The server's THEMES, in the same order; the swatches only need the colour. */
const THEMES: { value: ComingCardTheme; label: string; colour: string }[] = [
  { value: 'green', label: 'Green', colour: '#10B981' },
  { value: 'amber', label: 'Amber', colour: '#FFC857' },
  { value: 'violet', label: 'Violet', colour: '#B9A5FF' },
  { value: 'pink', label: 'Pink', colour: '#FF7BAC' },
  { value: 'sky', label: 'Sky', colour: '#8EC5FF' },
];

/** The server refuses anything larger (`coming_card.MAX_PHOTO_BYTES`). */
const MAX_PHOTO_BYTES = 8 * 1024 * 1024;

type Picked = NonNullable<ComingCardInput['photo']>;

/**
 * "I'm coming": a picture a teen posts to their status once they have
 * registered, with their face, the event and its link on it.
 *
 * The server draws it (`events/coming_card.py`), so this screen is only the
 * choices and a preview: the words at the top, whose photo, and the colour.
 * Each change asks for a fresh card; a photo chosen here is sent with that
 * request and not kept.
 */
export default function ComingCardScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const router = useRouter();
  const insets = useSafeAreaInsets();
  const tokens = useTokens();
  const { isGuest } = useAuth();

  const mine = useMyRegistrations(!isGuest);
  const ticket = (mine.data ?? []).find((r) => r.id === id);

  const [phrase, setPhrase] = useState<ComingCardPhrase>('coming');
  const [theme, setTheme] = useState<ComingCardTheme>('green');
  const [source, setSource] = useState<ComingCardPhotoSource>('profile');
  const [picked, setPicked] = useState<Picked | null>(null);
  const [pickError, setPickError] = useState<string | null>(null);

  const draw = useComingCard();
  const { mutate } = draw;
  const [card, setCard] = useState<ComingCard | null>(null);
  const [outcome, setOutcome] = useState<ShareOutcome | null>(null);
  const [sharing, setSharing] = useState(false);

  // Only the newest answer counts: tapping through the colours sends several
  // requests, and they need not come back in order.
  const latest = useRef(0);
  useEffect(() => {
    if (!ticket) return;
    if (source === 'upload' && !picked) return;
    const ask = ++latest.current;
    setOutcome(null);
    mutate(
      {
        registration: ticket.id,
        phrase,
        theme,
        photo_source: source,
        photo: source === 'upload' ? (picked ?? undefined) : undefined,
      },
      { onSuccess: (answer) => ask === latest.current && setCard(answer) },
    );
  }, [ticket, phrase, theme, source, picked, mutate]);

  const pickPhoto = useCallback(async () => {
    setPickError(null);
    let result: ImagePicker.ImagePickerResult;
    try {
      result = await ImagePicker.launchImageLibraryAsync({
        mediaTypes: ['images'],
        allowsEditing: true,
        aspect: [1, 1],
        quality: 0.85,
      });
    } catch {
      setPickError('We could not open your photos. Try again, or open Faith Tribe in Safari.');
      return;
    }
    const asset = result.canceled ? null : result.assets[0];
    if (!asset) return;
    if (asset.fileSize && asset.fileSize > MAX_PHOTO_BYTES) {
      setPickError('That photo is larger than 8 MB. Choose a smaller one.');
      return;
    }
    setPicked({
      uri: asset.uri,
      mimeType: asset.mimeType,
      fileName: asset.fileName ?? undefined,
      file: asset.file,
    });
    setSource('upload');
  }, []);

  const chooseSource = useCallback(
    (next: ComingCardPhotoSource) => {
      // "Another photo" opens the picker; it only takes effect once one is chosen.
      if (next === 'upload' && !picked) {
        pickPhoto();
        return;
      }
      setSource(next);
    },
    [picked, pickPhoto],
  );

  const onShare = useCallback(async () => {
    if (!card) return;
    setSharing(true);
    try {
      setOutcome(await shareComingCard(card));
    } catch {
      setOutcome('unavailable');
    } finally {
      setSharing(false);
    }
  }, [card]);

  const back = useCallback(
    () => (router.canGoBack() ? router.back() : router.replace({ pathname: '/ticket/[id]', params: { id } })),
    [router, id],
  );

  if (mine.isPending && !isGuest) {
    return (
      <View className="flex-1 bg-surf-base">
        <BackHeader title="Tell your friends" onBack={back} />
        <View className="px-5 pt-4">
          <Skeleton height={420} radius={24} />
        </View>
      </View>
    );
  }

  if (!ticket) {
    return (
      <View className="flex-1 bg-surf-base">
        <BackHeader title="Tell your friends" onBack={back} />
        <View className="flex-1 justify-center">
          <EmptyState
            drawing="sitting"
            message={isGuest ? 'Log in to make your card.' : 'That ticket is not on this account.'}
            actionLabel={isGuest ? 'Log in' : 'See events'}
            onAction={() => (isGuest ? router.push('/log-in') : router.replace('/tribe'))}
          />
        </View>
      </View>
    );
  }

  const failed = draw.isError && !draw.isPending;
  const noProfilePhoto = source === 'profile' && card && !card.used_photo && !draw.isPending;

  return (
    <View className="flex-1 bg-surf-base">
      <BackHeader title="Tell your friends" onBack={back} />

      <ScrollView
        showsVerticalScrollIndicator={false}
        contentContainerStyle={{ gap: 20, paddingHorizontal: 20, paddingTop: 8, paddingBottom: 24 }}
      >
        <View className="gap-1">
          <Text
            accessibilityRole="header"
            className="font-ui-xb text-[28px] leading-9 tracking-[-0.56px] text-ink-1"
          >
            You’re going. Say so!
          </Text>
          <Text className="font-ui text-[16px] leading-6 text-ink-2">
            Make a card for your status and bring a friend to{' '}
            {ticket.event_detail?.title ?? 'the event'}.
          </Text>
        </View>

        {/* The preview, at the card's own 4:5. */}
        <View className="w-full overflow-hidden rounded-3xl bg-surf-sunken" style={{ aspectRatio: 4 / 5 }}>
          {card ? (
            <Image
              source={card.image}
              contentFit="cover"
              accessibilityLabel={`Your card: ${PHRASES.find((p) => p.value === phrase)?.label} ${ticket.event_detail?.title ?? ''}`}
              style={{ width: '100%', height: '100%', opacity: draw.isPending ? 0.55 : 1 }}
              transition={150}
            />
          ) : failed ? null : (
            <View className="absolute inset-0 items-center justify-center">
              <Text className="font-ui-md text-[15px] leading-6 text-ink-3">Drawing your card…</Text>
            </View>
          )}
          {failed && !card && (
            <View className="absolute inset-0 items-center justify-center gap-3 p-6">
              <Text className="text-center font-ui text-[15px] leading-6 text-ink-2">
                {draw.error instanceof Error ? draw.error.message : 'We couldn’t make your card.'}
              </Text>
            </View>
          )}
        </View>

        {failed && card && (
          <Text accessibilityLiveRegion="polite" className="font-ui-md text-[14px] leading-5 text-feedback-error">
            {draw.error instanceof Error ? draw.error.message : 'That change did not go through. Try again.'}
          </Text>
        )}

        <View className="gap-2">
          <Text className="font-ui-sb text-[14px] leading-5 text-ink-2">What it says</Text>
          <ChipRow wrap options={PHRASES} value={phrase} onChange={setPhrase} />
        </View>

        <View className="gap-2">
          <Text className="font-ui-sb text-[14px] leading-5 text-ink-2">Photo</Text>
          <ChipRow wrap options={PHOTOS} value={source} onChange={chooseSource} />
          {source === 'upload' && (
            <Button
              label="Choose a different photo"
              variant="tertiary"
              icon={<Icon name="camera" size={18} color={tokens.ink} />}
              onPress={pickPhoto}
              className="self-start"
            />
          )}
          {!!pickError && (
            <Text className="font-ui-md text-[14px] leading-5 text-feedback-error">{pickError}</Text>
          )}
          {noProfilePhoto && (
            <Text className="font-ui text-[14px] leading-5 text-ink-2">
              You haven’t added a profile photo yet, so your card shows your initial. Choose
              another photo, or add one in Settings.
            </Text>
          )}
        </View>

        <View className="gap-2">
          <Text className="font-ui-sb text-[14px] leading-5 text-ink-2">Colour</Text>
          <View accessibilityRole="radiogroup" className="flex-row gap-3">
            {THEMES.map((option) => {
              const selected = option.value === theme;
              return (
                <Pressable
                  key={option.value}
                  accessibilityRole="radio"
                  accessibilityLabel={option.label}
                  accessibilityState={{ selected }}
                  onPress={() => setTheme(option.value)}
                  hitSlop={4}
                  className={`h-11 w-11 items-center justify-center rounded-full ${
                    selected ? 'border-[3px] border-ink' : ''
                  }`}
                  style={{ backgroundColor: option.colour }}
                >
                  {selected && <Icon name="check" size={20} color="#1C1916" />}
                </Pressable>
              );
            })}
          </View>
        </View>
      </ScrollView>

      <View className="gap-2 px-5 pt-3" style={{ paddingBottom: Math.max(insets.bottom, 16) }}>
        {!!outcome && (
          <Text
            accessibilityLiveRegion="polite"
            className="text-center font-ui text-[14px] leading-5 text-ink-2"
          >
            {outcome === 'downloaded'
              ? 'Card saved. The words and link are copied: paste them when you post it.'
              : outcome === 'unavailable'
                ? 'Sharing isn’t available here. The words and link are copied.'
                : 'The words and link are copied too: paste them as your caption.'}
          </Text>
        )}
        <Button
          label="Share my card"
          icon={<Icon name="shareUp" size={20} color={tokens.onInk} />}
          onPress={onShare}
          disabled={!card || draw.isPending}
          loading={sharing}
          className="w-full"
        />
      </View>
    </View>
  );
}
