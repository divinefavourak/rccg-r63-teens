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
  ComingCardDesign,
  ComingCardPhrase,
  ComingCardShape,
  ComingCardTheme,
} from '../../src/api/types';
import { Icon } from '../../src/components/Icon';
import { shareComingCard, type ShareResult } from '../../src/data/comingCard';
import { useAuth } from '../../src/state/auth';
import { Button } from '../../src/ui/Button';
import { ChipRow } from '../../src/ui/inputs';
import { BackHeader, EmptyState, Skeleton } from '../../src/ui/screen';
import { useTokens } from '../../src/theme/ThemeProvider';

const DESIGNS: { value: ComingCardDesign; label: string }[] = [
  { value: 'badge', label: 'Badge' },
  { value: 'poster', label: 'Poster' },
  { value: 'classic', label: 'Simple' },
];

const PHRASES: { value: ComingCardPhrase; label: string }[] = [
  { value: 'attending', label: 'I will be attending' },
  { value: 'coming', label: 'I’m coming!' },
  { value: 'there', label: 'I’ll be there!' },
];

const SHAPES: { value: ComingCardShape; label: string }[] = [
  { value: 'story', label: 'Status or story' },
  { value: 'post', label: 'Post' },
];

/** Width over height of each shape, for the preview. */
const ASPECT: Record<ComingCardShape, number> = { story: 9 / 16, post: 4 / 5 };

const PHOTOS: { value: ComingCardPhotoSource; label: string }[] = [
  { value: 'profile', label: 'My profile photo' },
  { value: 'upload', label: 'Another photo' },
  { value: 'none', label: 'No photo' },
];

/** The server's THEMES, in the same order; the swatches only need the colour. */
const THEMES: { value: ComingCardTheme; label: string; colour: string }[] = [
  { value: 'red', label: 'Red', colour: '#E63946' },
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

  // The badge on a lanyard, in crimson, by default; the poster and the simple card are a tap away.
  const [design, setDesign] = useState<ComingCardDesign>('badge');
  const [phrase, setPhrase] = useState<ComingCardPhrase>('attending');
  const [theme, setTheme] = useState<ComingCardTheme>('red');
  const [shape, setShape] = useState<ComingCardShape>('story');
  const [source, setSource] = useState<ComingCardPhotoSource>('profile');
  const [picked, setPicked] = useState<Picked | null>(null);
  const [pickError, setPickError] = useState<string | null>(null);

  const draw = useComingCard();
  const { mutate } = draw;
  const [result, setResult] = useState<ShareResult | null>(null);
  const [sharing, setSharing] = useState(false);
  /** Bumped by Try again, to ask for the same card once more. */
  const [attempt, setAttempt] = useState(0);
  /** Bumped with each photo chosen, so a new one counts as a new choice. */
  const [pickedCount, setPickedCount] = useState(0);

  // The choices as one value. The last card drawn is kept with the choices it
  // was drawn for: after a failed change it stays on screen, faded, but it is
  // not what the teen asked for, so it cannot be shared.
  const choices = `${design}|${phrase}|${theme}|${shape}|${source}|${source === 'upload' ? pickedCount : 0}`;
  const [drawn, setDrawn] = useState<{ choices: string; card: ComingCard } | null>(null);
  const card = drawn?.card ?? null;
  const ready = drawn?.choices === choices && !draw.isPending;

  // Only the newest answer counts: tapping through the colours sends several
  // requests, and they need not come back in order.
  const latest = useRef(0);
  useEffect(() => {
    if (!ticket) return;
    if (source === 'upload' && !picked) return;
    const ask = ++latest.current;
    setResult(null);
    mutate(
      {
        registration: ticket.id,
        design,
        phrase,
        theme,
        shape,
        photo_source: source,
        photo: source === 'upload' ? (picked ?? undefined) : undefined,
      },
      {
        onSuccess: (answer) => {
          if (ask === latest.current) setDrawn({ choices, card: answer });
        },
      },
    );
    // `attempt` is here only so Try again asks once more.
  }, [ticket, design, phrase, theme, shape, source, picked, choices, attempt, mutate]);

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
    setPickedCount((n) => n + 1);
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
    if (!card || !ready) return;
    setSharing(true);
    try {
      setResult(await shareComingCard(card));
    } catch {
      setResult({ outcome: 'unavailable', copied: false });
    } finally {
      setSharing(false);
    }
  }, [card, ready]);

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
    // A failed load is not a missing ticket: offer to try again, as the ticket screen does.
    const unloaded = !isGuest && mine.isError;
    return (
      <View className="flex-1 bg-surf-base">
        <BackHeader title="Tell your friends" onBack={back} />
        <View className="flex-1 justify-center">
          <EmptyState
            drawing="sitting"
            message={
              isGuest
                ? 'Log in to make your card.'
                : unloaded
                  ? 'We couldn’t load your ticket. Check your connection, then try again.'
                  : 'That ticket is not on this account.'
            }
            actionLabel={isGuest ? 'Log in' : unloaded ? 'Try again' : 'See events'}
            onAction={() =>
              isGuest ? router.push('/log-in') : unloaded ? mine.refetch() : router.replace('/tribe')
            }
          />
        </View>
      </View>
    );
  }

  const failed = draw.isError && !draw.isPending;
  const noProfilePhoto = source === 'profile' && card && !card.used_photo && ready;
  const retry = (
    <Button
      label="Try again"
      variant="secondary"
      onPress={() => setAttempt((n) => n + 1)}
      className="h-12 self-center px-6"
    />
  );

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

        {/* The preview, at the card's own shape. A story is held to a phone's
            width so the whole of it fits on screen with the choices below. */}
        <View
          className="w-full self-center overflow-hidden rounded-3xl bg-surf-sunken"
          style={{ aspectRatio: ASPECT[shape], maxWidth: shape === 'story' ? 300 : undefined }}
        >
          {card ? (
            <Image
              source={card.image}
              contentFit="cover"
              accessibilityLabel={`Your card: ${PHRASES.find((p) => p.value === phrase)?.label} ${ticket.event_detail?.title ?? ''}`}
              style={{ width: '100%', height: '100%', opacity: ready ? 1 : 0.55 }}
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
              {retry}
            </View>
          )}
        </View>

        {failed && card && (
          <View className="gap-2">
            <Text accessibilityLiveRegion="polite" className="font-ui-md text-[14px] leading-5 text-feedback-error">
              {draw.error instanceof Error ? draw.error.message : 'That change did not go through.'} The
              faded card is your last one, not this change.
            </Text>
            {retry}
          </View>
        )}

        <View className="gap-2">
          <Text className="font-ui-sb text-[14px] leading-5 text-ink-2">Design</Text>
          <ChipRow wrap options={DESIGNS} value={design} onChange={setDesign} />
        </View>

        <View className="gap-2">
          <Text className="font-ui-sb text-[14px] leading-5 text-ink-2">What it says</Text>
          <ChipRow wrap options={PHRASES} value={phrase} onChange={setPhrase} />
        </View>

        <View className="gap-2">
          <Text className="font-ui-sb text-[14px] leading-5 text-ink-2">Size</Text>
          <ChipRow wrap options={SHAPES} value={shape} onChange={setShape} />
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
          <View accessibilityRole="radiogroup" className="flex-row flex-wrap gap-3">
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
        {!!result && (
          <View className="gap-1">
            <Text
              accessibilityLiveRegion="polite"
              className="text-center font-ui text-[14px] leading-5 text-ink-2"
            >
              {result.outcome === 'downloaded'
                ? 'Card saved.'
                : result.outcome === 'unavailable'
                  ? 'Sharing isn’t available here.'
                  : 'Card ready to post.'}{' '}
              {result.copied
                ? 'The words and link are copied: paste them as your caption.'
                : 'We couldn’t copy the caption, so here it is to copy:'}
            </Text>
            {!result.copied && (
              <Text selectable className="text-center font-ui-md text-[14px] leading-5 text-ink-1">
                {card?.share_text}
              </Text>
            )}
          </View>
        )}
        <Button
          label="Share my card"
          icon={<Icon name="shareUp" size={20} color={tokens.onInk} />}
          onPress={onShare}
          disabled={!ready}
          loading={sharing}
          className="w-full"
        />
      </View>
    </View>
  );
}
