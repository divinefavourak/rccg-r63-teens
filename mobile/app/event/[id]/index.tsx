import { useCallback, useEffect, useState } from 'react';
import { Platform, ScrollView, Share, Text, View } from 'react-native';
import * as Clipboard from 'expo-clipboard';
import { useLocalSearchParams, useRouter } from 'expo-router';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { ApiError } from '../../../src/api/client';
import { useEvent, useMyRegistrations } from '../../../src/api/queries';
import { EventLiveBlock } from '../../../src/components/EventLive';
import { EventPhoto } from '../../../src/components/EventPieces';
import { Icon } from '../../../src/components/Icon';
import { Markdown } from '../../../src/components/Markdown';
import { PhotoViewer } from '../../../src/components/PhotoViewer';
import {
  closedLabel,
  isClosed,
  isLive,
  isPast,
  priceLabel,
  shareMessage,
  startOf,
  whenLabel,
  whereLabel,
} from '../../../src/data/events';
import { useAuth } from '../../../src/state/auth';
import { EVENT_PHOTO, Object3D } from '../../../src/ui/art';
import { Button } from '../../../src/ui/Button';
import { DateBadge, FactChip, PopCard, PopEyebrow } from '../../../src/ui/cards';
import { Press } from '../../../src/ui/Press';
import { BackHeader, EmptyState, GuestBanner, Skeleton } from '../../../src/ui/screen';
import { ELEVATION } from '../../../src/theme/tokens';

/**
 * Event detail.
 *
 * Anyone can read it; registering is the one thing here that needs an account,
 * so that is where a guest is asked to sign up (05-navigation.md). A pushed
 * screen rather than a modal, so Android's back gesture is left alone.
 */
export default function EventDetailScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const router = useRouter();
  const insets = useSafeAreaInsets();
  const { isGuest } = useAuth();
  const [photoOpen, setPhotoOpen] = useState(false);
  const [copied, setCopied] = useState(false);

  const query = useEvent(id);
  const mine = useMyRegistrations(!isGuest);
  const event = query.data;
  const registration = (mine.data ?? []).find((r) => r.event === id && isLive(r));

  const back = useCallback(
    () => (router.canGoBack() ? router.back() : router.replace('/tribe')),
    [router],
  );

  // The link carries the flier with it: a chat app draws its preview from the
  // page it points to, and that page sends whoever taps it on into the app.
  const onShare = useCallback(() => {
    if (!event) return;
    const message = shareMessage(event);
    // A desktop browser often has no share sheet, where Share.share would
    // quietly do nothing. Copy it instead, and say so.
    if (Platform.OS === 'web' && typeof navigator !== 'undefined' && !navigator.share) {
      Clipboard.setStringAsync(message).then(() => setCopied(true), () => {});
      return;
    }
    Share.share({ message }).catch(() => {});
  }, [event]);

  useEffect(() => {
    if (!copied) return;
    const timer = setTimeout(() => setCopied(false), 2500);
    return () => clearTimeout(timer);
  }, [copied]);

  if (query.isPending) {
    return (
      <View className="flex-1 bg-surf-base">
        <BackHeader title="Event" onBack={back} />
        <View className="gap-4 px-5 pt-2">
          <Skeleton height={208} radius={28} />
          <Skeleton width={120} height={24} radius={8} />
          <Skeleton width="80%" height={40} radius={8} />
          <Skeleton width={200} height={40} radius={999} />
          <Skeleton width={180} height={40} radius={999} />
          <Skeleton height={100} />
        </View>
      </View>
    );
  }

  // A link can name an event that is gone. Never a dead end: say so, and
  // offer the way back (05-navigation.md).
  if (!event) {
    const gone = query.error instanceof ApiError && query.error.status === 404;
    return (
      <View className="flex-1 bg-surf-base">
        <BackHeader title="Event" onBack={back} />
        <View className="flex-1 justify-center">
          <EmptyState
            drawing="sitting"
            message={
              gone
                ? 'That event is not here any more. See what else is coming up.'
                : 'We couldn’t load this event. Check your connection, then try again.'
            }
            actionLabel={gone ? 'Back to Tribe' : 'Try again'}
            onAction={() => (gone ? router.replace('/tribe') : query.refetch())}
          />
        </View>
      </View>
    );
  }

  const where = whereLabel(event);
  const price = priceLabel(event);
  const taken = event.registration_count;
  const places = event.max_attendees;
  const bring = (event.what_to_bring ?? []).filter(Boolean);
  const about = event.description || event.short_description;
  const started = startOf(event).getTime() <= Date.now() && !isPast(event);

  return (
    <View className="flex-1 bg-surf-base">
      <BackHeader
        title="Event"
        onBack={back}
        action={{ icon: 'shareUp', label: 'Share this event', onPress: onShare }}
      />

      <ScrollView
        showsVerticalScrollIndicator={false}
        contentContainerStyle={{ gap: 16, paddingHorizontal: 20, paddingTop: 8, paddingBottom: 24 }}
      >
        {copied && (
          <View
            accessibilityLiveRegion="polite"
            className="flex-row items-center gap-2 self-center rounded-full bg-ink px-4 py-2"
          >
            <Icon name="check" size={16} color="#FFFFFF" />
            <Text className="font-ui-sb text-[14px] leading-5 text-on-ink">
              Link copied. Paste it anywhere.
            </Text>
          </View>
        )}

        {isGuest && (
          <GuestBanner
            title="Want to come?"
            body="Sign up to register and get your ticket."
            onSignUp={() => router.push('/sign-up')}
          />
        )}

        {/* Once the event is on, what is happening comes before what it is. */}
        {started && <EventLiveBlock eventId={event.id} />}

        <Press
          onPress={() => setPhotoOpen(true)}
          accessibilityLabel={`View the photo for ${event.title} full screen`}
          accessibilityRole="button"
          className="w-full"
        >
          <EventPhoto event={event} style={{ width: '100%', height: 208, borderRadius: 28 }} />
          <View style={{ position: 'absolute', left: 16, top: 16 }}>
            <DateBadge date={startOf(event)} />
          </View>
          {/* The photo is a control, not decoration. Without a visible cue a
              teen has no reason to try tapping it. */}
          <View
            pointerEvents="none"
            className="absolute h-10 w-10 items-center justify-center rounded-full bg-black/55"
            style={{ right: 14, bottom: 14 }}
          >
            <Icon name="expand" size={20} color="#FFFFFF" />
          </View>
        </Press>

        {!!event.organizer_name && (
          <View className="self-start rounded-sm bg-surf-sunken px-2 py-1">
            <Text className="font-ui-md text-[12px] leading-4 text-ink-2">{event.organizer_name}</Text>
          </View>
        )}

        <Text
          accessibilityRole="header"
          className="font-ui-xb text-[32px] leading-10 tracking-[-0.64px] text-ink-1"
        >
          {event.title}
        </Text>

        <View className="flex-row flex-wrap gap-2">
          <FactChip icon="calendar" colour="amber">
            {whenLabel(event)}
          </FactChip>
          {!!where && (
            <FactChip icon="mapPin" colour="sky">
              {where}
            </FactChip>
          )}
          <FactChip icon="ticket" colour="lime">
            {price}
          </FactChip>
        </View>

        {(taken > 0 || !!places) && (
          <View className="w-full gap-3 rounded-2xl bg-surf-raised p-4" style={ELEVATION.card}>
            <Text className="font-ui-sb text-[16px] leading-6 text-ink-1">
              {places ? `${taken} of ${places} places taken` : `${taken} going`}
            </Text>
            {!!places && (
              <View
                accessibilityRole="progressbar"
                accessibilityValue={{ min: 0, max: places, now: Math.min(taken, places) }}
                className="h-2 w-full overflow-hidden rounded-full bg-surf-sunken"
              >
                <View
                  className="h-2 rounded-full bg-pop-green"
                  style={{ width: `${Math.min(1, taken / places) * 100}%` }}
                />
              </View>
            )}
          </View>
        )}

        {!!about && <Markdown source={about} />}

        {!started && <EventLiveBlock eventId={event.id} />}

        {bring.length > 0 && (
          <PopCard colour="violet" className="w-full gap-1">
            <PopEyebrow>What to bring</PopEyebrow>
            <Text className="pr-20 font-ui-sb text-[16px] leading-6 text-pop-on">
              {bring.join(', ')}
            </Text>
            <View pointerEvents="none" style={{ position: 'absolute', right: 12, top: 4 }}>
              <Object3D name="gift" size={72} />
            </View>
          </PopCard>
        )}
      </ScrollView>

      <PhotoViewer
        visible={photoOpen}
        source={event.cover_image || EVENT_PHOTO}
        label={`Photo for ${event.title}`}
        onClose={() => setPhotoOpen(false)}
      />

      {/* The one action, docked where a thumb reaches it. */}
      <View className="px-5 pt-3" style={{ paddingBottom: Math.max(insets.bottom, 16) }}>
        {registration ? (
          <Button
            label="View your ticket"
            onPress={() => router.push({ pathname: '/ticket/[id]', params: { id: registration.id } })}
            className="w-full"
          />
        ) : event.applications_enabled && !isClosed(event) ? (
          // Anyone applies, from a province here or as a guest; a coordinator
          // or the registration department confirms it. A code from a
          // coordinator still works for whoever has one.
          <View className="gap-2">
            {isGuest ? (
              <Button label="Sign up to apply" onPress={() => router.push('/sign-up')} className="w-full" />
            ) : (
              <Button
                label={event.is_free ? 'Apply to come' : `Apply to come · ${price}`}
                onPress={() => router.push({ pathname: '/event/[id]/register', params: { id } })}
                className="w-full"
              />
            )}
            {!isGuest && event.group_registration_enabled && (
              <Button
                label="I have a code from my coordinator"
                variant="tertiary"
                onPress={() => router.push('/ticket/claim')}
                className="w-full"
              />
            )}
          </View>
        ) : event.group_registration_only ? (
          // Coordinators register everyone; a teen only claims. Still open
          // once registration closes: claiming is how a paid seat reaches them.
          <View className="gap-2">
            <Text className="text-center font-ui text-[14px] leading-5 text-ink-2">
              Your coordinator registers you for this event. Ask them for your code.
            </Text>
            <Button
              label={isGuest ? 'Sign up to claim your ticket' : 'I have a code from my coordinator'}
              onPress={() => router.push(isGuest ? '/sign-up' : '/ticket/claim')}
              className="w-full"
            />
          </View>
        ) : isClosed(event) ? (
          <Button label={closedLabel(event)} disabled className="w-full" />
        ) : isGuest ? (
          <Button label="Sign up to register" onPress={() => router.push('/sign-up')} className="w-full" />
        ) : (
          <View className="gap-2">
            <Button
              label={`Register · ${price}`}
              onPress={() => router.push({ pathname: '/event/[id]/register', params: { id } })}
              className="w-full"
            />
            {/* A coordinator may have registered the teen in a group already:
                then there is nothing to pay, only a code to enter. */}
            {event.group_registration_enabled && (
              <Button
                label="I have a code from my coordinator"
                variant="tertiary"
                onPress={() => router.push('/ticket/claim')}
                className="w-full"
              />
            )}
          </View>
        )}
      </View>
    </View>
  );
}
