import { Platform } from 'react-native';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { File } from 'expo-file-system';

import { api, ApiError, fetchAllPages } from './client';
import { STALE } from './config';
import { readChapter, readList, writeChapter, writeList } from '../data/bibleStore';
import type {
  AppNotification,
  ComingCard,
  ComingCardInput,
  BatchDetail,
  BatchInput,
  BatchQuote,
  BatchRow,
  Receipt,
  ReceiptInput,
  CheckInAttendee,
  CheckInEvent,
  CheckInResult,
  Checkout,
  ClassMemberDetail,
  ClassRoster,
  ManualDetail,
  ArticleDetail,
  ArticleListItem,
  Bookmark,
  Highlight,
  HighlightColor,
  MediaEpisode,
  ProgressCalendar,
  ScriptureSearch,
  EventRegistration,
  EventRegistrationDetail,
  EventRegistrationInput,
  Favorite,
  TeenProfile,
  Identity,
  NotificationPreferences,
  BibleBook,
  ChurchLevel,
  ChurchNode,
  BibleTranslation,
  ScriptureLookup,
  DevotionalDetail,
  DevotionalListItem,
  EventDetail,
  EventLive,
  EventListItem,
  Paginated,
  ProgressSummary,
  StreakRestoreOffer,
  Goal,
  TodayResponse,
  DeskEvent,
  DeskEventDetail,
  DeskFilter,
  DeskRegistration,
} from './types';

/**
 * React Query hooks, one per screen concern.
 *
 * Keys are arrays so a mutation can invalidate a whole family — completing the
 * daily challenge invalidates `today` and `progress` together, because both
 * render the streak.
 */

export const keys = {
  today: ['today'] as const,
  devotional: (id: string) => ['devotional', id] as const,
  devotionals: (params?: string) => ['devotionals', params ?? ''] as const,
  progress: ['progress'] as const,
  // Under `progress`, so whatever moves the streak re-checks the offer too.
  streakRestore: ['progress', 'restore'] as const,
  events: ['events'] as const,
  event: (id: string) => ['event', id] as const,
  eventLive: (id: string) => ['event-live', id] as const,
  notifications: ['notifications'] as const,
  unreadCount: ['notifications', 'unread-count'] as const,
  identity: ['identity'] as const,
  profile: ['profile'] as const,
  drafts: ['devotionals', 'drafts'] as const,
  notificationPrefs: ['notifications', 'preferences'] as const,
  favorites: ['favorites'] as const,
  goals: ['goals'] as const,
  myRegistrations: ['registrations', 'mine'] as const,
  receipts: (registration: string) => ['receipts', registration] as const,
  batches: (status: string) => ['batches', status] as const,
  batch: (id: string) => ['batch', id] as const,
  batchQuote: (event: string, male: number, female: number) =>
    ['batches', 'quote', event, male, female] as const,
  groupEvents: ['events', 'groups'] as const,
  church: (parent: string | null, level: string, search: string) =>
    ['church', parent ?? 'root', level, search] as const,
  translations: ['bible', 'translations'] as const,
  books: ['bible', 'books'] as const,
  chapter: (id: string) => ['bible', 'chapter', id] as const,
  passage: (book: string, chapter: number, translation?: string) =>
    ['bible', 'passage', book, chapter, translation ?? 'default'] as const,
  reference: (text: string) => ['bible', 'reference', text] as const,
  scriptureSearch: (text: string, translation?: string) =>
    ['bible', 'search', text, translation ?? 'default'] as const,
  bookmarks: ['bible', 'bookmarks'] as const,
  /** Every highlight, for the Saved screen. */
  highlights: ['bible', 'highlights'] as const,
  /** The highlights on one chapter, for the reader. */
  chapterHighlights: (chapterId: string) => ['bible', 'highlights', 'chapter', chapterId] as const,
  articles: (params?: string) => ['articles', params ?? ''] as const,
  article: (id: string) => ['article', id] as const,
  episodes: (params?: string) => ['episodes', params ?? ''] as const,
  episode: (id: string) => ['episode', id] as const,
  calendar: (month: string) => ['progress', 'calendar', month] as const,
  lesson: ['console', 'lesson'] as const,
  classRoster: ['console', 'class'] as const,
  classMember: (id: string) => ['console', 'class', id] as const,
  checkInToday: ['console', 'check-in', 'today'] as const,
  deskEvents: ['console', 'desk', 'events'] as const,
  deskEvent: (id: string) => ['console', 'desk', 'event', id] as const,
  deskPeople: (event: string, show: string, search: string, province: string) =>
    ['console', 'desk', 'people', event, show, search, province] as const,
  checkInSearch: (event: string, text: string) =>
    ['console', 'check-in', 'search', event, text] as const,
};

/** DRF paginates some viewsets and not others. Accept either shape. */
function unwrap<T>(payload: Paginated<T> | T[]): T[] {
  return Array.isArray(payload) ? payload : payload.results;
}

/**
 * Retry network blips and 5xx, never 4xx.
 *
 * Retrying a 401 or a 404 burns a teen's data allowance on a request that
 * cannot succeed (15-technical-architecture.md performance budgets).
 */
export function retryTransient(failureCount: number, error: unknown): boolean {
  if (error instanceof ApiError && !error.isTransient) return false;
  return failureCount < 3;
}

// ─── Today ─────────────────────────────────────────────────────────────────

/**
 * The whole Today screen in one request.
 *
 * Public — a signed-out teen gets the devotional and verse with the personal
 * half null, which is what lets Today render before anyone has an account
 * (05-navigation.md: the guest view is a preview of the real product).
 */
export function useToday() {
  return useQuery({
    queryKey: keys.today,
    queryFn: () => api.get<TodayResponse>('/today/'),
    staleTime: STALE.today,
    retry: retryTransient,
  });
}

export function useCompleteChallenge() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () =>
      api.post<{ challenge: string; completed: boolean; already_completed: boolean }>(
        '/today/challenge/complete/',
      ),
    onSuccess: () => {
      // Both surfaces show challenge state and streak.
      qc.invalidateQueries({ queryKey: keys.today });
      qc.invalidateQueries({ queryKey: keys.progress });
    },
  });
}

/**
 * Mark a devotional as read.
 *
 * Idempotent on the server (a read log dedupes it), so a double tap or a retry
 * on a flaky connection cannot count twice. Today and Progress both show the
 * streak this moves.
 */
export function useMarkDevotionalRead() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.post('/content/devotionals/' + id + '/mark_read/'),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: keys.today });
      qc.invalidateQueries({ queryKey: keys.progress });
    },
  });
}

// ─── Content ───────────────────────────────────────────────────────────────

export function useDevotional(id: string | undefined) {
  return useQuery({
    queryKey: keys.devotional(id ?? ''),
    queryFn: () => api.get<DevotionalDetail>('/content/devotionals/' + id + '/'),
    enabled: !!id,
    staleTime: STALE.catalogue,
    retry: retryTransient,
  });
}

/**
 * The Library shelf.
 *
 * `status=published` is pinned deliberately. The viewset widens the queryset for
 * anyone who can manage content — so a teen leader signed into the app was
 * seeing their own unpublished drafts in Library while `/today/`, which only
 * ever serves published content, correctly showed none. Drafts belong in the
 * Console, not in the teen surface, whoever is holding the phone.
 */
export function useDevotionals(search?: string) {
  const params = new URLSearchParams({ status: 'published' });
  if (search) params.set('search', search);

  return useQuery({
    queryKey: keys.devotionals(search),
    queryFn: async () =>
      unwrap(
        await api.get<Paginated<DevotionalListItem>>(
          '/content/devotionals/?' + params.toString(),
        ),
      ),
    staleTime: STALE.catalogue,
    retry: retryTransient,
  });
}

// ─── Progress ──────────────────────────────────────────────────────────────

export function useProgress(enabled = true) {
  return useQuery({
    queryKey: keys.progress,
    queryFn: () => api.get<ProgressSummary>('/progress/summary/'),
    enabled,
    staleTime: STALE.mine,
    retry: retryTransient,
  });
}

/** The streak a teen can have back after a day with no devotional, if any. */
export function useStreakRestore(enabled = true) {
  return useQuery({
    queryKey: keys.streakRestore,
    queryFn: () => api.get<StreakRestoreOffer>('/progress/restore/'),
    enabled,
    staleTime: STALE.mine,
    retry: retryTransient,
  });
}

export function useRestoreStreak() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () =>
      api.post<{ restored: boolean; current_length: number }>('/progress/restore/'),
    onSuccess: () =>
      Promise.all([
        qc.invalidateQueries({ queryKey: keys.today }),
        qc.invalidateQueries({ queryKey: keys.progress }),
      ]),
  });
}

// ─── Goals ─────────────────────────────────────────────────────────────────

const GOALS = '/profiles/goals/';

export function useGoals(enabled = true) {
  return useQuery({
    queryKey: keys.goals,
    queryFn: () => api.get<Goal[]>(GOALS),
    enabled,
    staleTime: STALE.mine,
    retry: retryTransient,
  });
}

/** Adds a goal. Waits for the server: these words are only safe once saved. */
export function useAddGoal() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (text: string) => api.post<Goal>(GOALS, { text }),
    onSuccess: (goal) => {
      qc.setQueryData<Goal[]>(keys.goals, (old = []) => [goal, ...old]);
      return qc.invalidateQueries({ queryKey: keys.goals });
    },
  });
}

/** Ticks a goal, or unticks it. Shows at once and is put back if it fails. */
export function useTickGoal() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, done }: { id: string; done: boolean }) =>
      api.patch<Goal>(`${GOALS}${id}/`, { is_done: done }),
    onMutate: async ({ id, done }) => {
      await qc.cancelQueries({ queryKey: keys.goals });
      const previous = qc.getQueryData<Goal[]>(keys.goals);
      qc.setQueryData<Goal[]>(keys.goals, (old) =>
        old?.map((goal) => (goal.id === id ? { ...goal, is_done: done } : goal)),
      );
      return { previous };
    },
    onError: (_err, _input, context) => {
      if (context?.previous) qc.setQueryData(keys.goals, context.previous);
    },
    onSettled: () => qc.invalidateQueries({ queryKey: keys.goals }),
  });
}

/** Changes a goal's words. */
export function useEditGoal() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, text }: { id: string; text: string }) =>
      api.patch<Goal>(`${GOALS}${id}/`, { text }),
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.goals }),
  });
}

export function useRemoveGoal() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.delete(`${GOALS}${id}/`),
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.goals }),
  });
}

// ─── Events ────────────────────────────────────────────────────────────────

export function useEvents() {
  return useQuery({
    queryKey: keys.events,
    // The router registers `events` inside the `/events/` include, so the path
    // really is doubled. Confirmed against backend/events/urls.py.
    queryFn: async () => unwrap(await api.get<Paginated<EventListItem>>('/events/events/')),
    staleTime: STALE.catalogue,
    retry: retryTransient,
  });
}

export function useEvent(id: string | undefined) {
  return useQuery({
    queryKey: keys.event(id ?? ''),
    queryFn: () => api.get<EventDetail>('/events/events/' + id + '/'),
    enabled: !!id,
    staleTime: STALE.catalogue,
    retry: retryTransient,
  });
}

/**
 * The event as it happens: the timetable, the Bible study outlines and the
 * organisers' updates, in one answer. It is kept on the phone with the rest
 * (`persist.ts`), so opening the event once is enough to have the outlines
 * when the network at the camp is down.
 */
export function useEventLive(id: string | undefined) {
  return useQuery({
    queryKey: keys.eventLive(id ?? ''),
    queryFn: () => api.get<EventLive>('/events/live/' + id + '/'),
    enabled: !!id,
    staleTime: STALE.inbox,
    retry: retryTransient,
  });
}

/**
 * Register for an event.
 *
 * The endpoint requires eleven attendee and guardian fields, so this takes a
 * full payload rather than firing on a bare tap — posting `{}` is what produced
 * the "field required" 400.
 */
export function useRegisterForEvent(id: string | undefined) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (input: EventRegistrationInput) =>
      api.post<EventRegistrationDetail>('/events/events/' + id + '/register/', input),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: keys.events });
      qc.invalidateQueries({ queryKey: keys.myRegistrations });
      qc.invalidateQueries({ queryKey: ['event-live'] });
      if (id) qc.invalidateQueries({ queryKey: keys.event(id) });
    },
  });
}

// ─── Notifications ─────────────────────────────────────────────────────────

export function useNotifications(enabled = true) {
  return useQuery({
    queryKey: keys.notifications,
    queryFn: async () =>
      unwrap(await api.get<Paginated<AppNotification>>('/notifications/inbox/')),
    enabled,
    staleTime: STALE.inbox,
    retry: retryTransient,
  });
}

export function useUnreadCount(enabled = true) {
  return useQuery({
    queryKey: keys.unreadCount,
    queryFn: () => api.get<{ unread_count: number }>('/notifications/inbox/unread_count/'),
    enabled,
    staleTime: STALE.inbox,
    retry: retryTransient,
  });
}

/**
 * Mark notifications read. Omitting `ids` marks all of them.
 *
 * Optimistic: the row should grey out the instant it is tapped. On failure the
 * previous list is restored — a notification wrongly showing as unread is a far
 * gentler failure than a row that silently does nothing.
 */
export function useMarkNotificationsRead() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (ids?: string[]) =>
      api.post<{ marked_read: number; unread_count: number }>(
        '/notifications/inbox/mark_read/',
        ids ? { ids } : {},
      ),
    onMutate: async (ids?: string[]) => {
      await qc.cancelQueries({ queryKey: keys.notifications });
      const previous = qc.getQueryData<AppNotification[]>(keys.notifications);
      qc.setQueryData<AppNotification[]>(keys.notifications, (old) =>
        old?.map((n) => (!ids || ids.includes(n.id) ? { ...n, is_read: true } : n)),
      );
      return { previous };
    },
    onError: (_err, _ids, context) => {
      if (context?.previous) qc.setQueryData(keys.notifications, context.previous);
    },
    onSettled: () => {
      qc.invalidateQueries({ queryKey: keys.notifications });
      qc.invalidateQueries({ queryKey: keys.unreadCount });
    },
  });
}

// ─── Profile & saved items ─────────────────────────────────────────────────

export function useProfile(enabled = true) {
  return useQuery({
    queryKey: keys.profile,
    queryFn: () => api.get<TeenProfile>('/profiles/me/'),
    enabled,
    staleTime: STALE.mine,
    retry: retryTransient,
  });
}

export function useFavorites(enabled = true) {
  return useQuery({
    queryKey: keys.favorites,
    // Every page, not the first twenty: an item on a later page showed as
    // unsaved, and tapping it saved it a second time.
    queryFn: () => fetchAllPages<Favorite>('/profiles/favorites/?page_size=200'),
    enabled,
    staleTime: STALE.mine,
    retry: retryTransient,
  });
}

/**
 * Save or unsave a piece of content.
 *
 * The backend models this generically — `content_type` names the domain and
 * `content_id` the row — so one hook serves devotionals, events and articles.
 * Optimistic, because a bookmark tap must feel instantaneous even on a slow
 * connection; the list is refetched on settle either way.
 */
export function useToggleFavorite() {
  const qc = useQueryClient();

  return useMutation({
    mutationFn: async (input: { contentType: string; contentId: string; saved: boolean }) => {
      if (input.saved) {
        // Custom action rather than DELETE /favorites/{id}/, so the caller
        // never needs to know the favourite row's own id.
        return api.delete('/profiles/favorites/remove/', {
          body: { content_type: input.contentType, content_id: input.contentId },
        });
      }
      return api.post<Favorite>('/profiles/favorites/', {
        content_type: input.contentType,
        content_id: input.contentId,
      });
    },
    onMutate: async (input) => {
      await qc.cancelQueries({ queryKey: keys.favorites });
      const previous = qc.getQueryData<Favorite[]>(keys.favorites);

      qc.setQueryData<Favorite[]>(keys.favorites, (old = []) =>
        input.saved
          ? old.filter((f) => f.content_id !== input.contentId)
          : [
              ...old,
              {
                id: `optimistic-${input.contentId}`,
                profile: '',
                content_type: input.contentType,
                content_id: input.contentId,
                created_at: new Date().toISOString(),
              },
            ],
      );
      return { previous };
    },
    onError: (_err, _input, context) => {
      if (context?.previous) qc.setQueryData(keys.favorites, context.previous);
    },
    onSettled: () => qc.invalidateQueries({ queryKey: keys.favorites }),
  });
}

/**
 * Draw an "I'm coming" card for one of the teen's registrations
 * (`events/coming_card.py`). Nothing is cached: the card comes back in the
 * answer, and a photo chosen for it is not kept on the server.
 */
export function useComingCard() {
  return useMutation({
    mutationFn: async ({ registration, photo, ...choices }: ComingCardInput) => {
      const path = `/events/registrations/${registration}/coming-card/`;
      if (choices.photo_source !== 'upload' || !photo) {
        return api.post<ComingCard>(path, choices);
      }
      const body = new FormData();
      body.append('design', choices.design);
      body.append('phrase', choices.phrase);
      body.append('theme', choices.theme);
      body.append('shape', choices.shape);
      body.append('photo_source', 'upload');
      // As in useUploadAvatar: Expo's fetch sends an expo-file-system File,
      // and the web picker already holds the browser's own.
      const file =
        photo.file ??
        (Platform.OS === 'web'
          ? await (await fetch(photo.uri)).blob()
          : (new File(photo.uri) as unknown as Blob));
      body.append('photo', file, photo.fileName ?? `photo.${extensionFor(photo.mimeType)}`);
      return api.post<ComingCard>(path, body);
    },
  });
}

/** The teen's own registrations, for My Tickets. */
export function useMyRegistrations(enabled = true) {
  return useQuery({
    queryKey: keys.myRegistrations,
    queryFn: async () =>
      unwrap(await api.get<Paginated<EventRegistration>>('/events/registrations/mine/')),
    enabled,
    staleTime: STALE.inbox,
    retry: retryTransient,
  });
}

/**
 * Open Squad's checkout for a ticket.
 *
 * `returnTo` is this app's own address for the ticket. The server keeps it and
 * offers it as the way back on the page Squad ends on.
 */
export function useStartPayment(id: string | undefined) {
  return useMutation({
    mutationFn: (returnTo: string) =>
      api.post<Checkout>('/payments/registrations/' + id + '/checkout/', { return_to: returnTo }),
  });
}

/**
 * Ask the server to ask Squad whether a ticket has been paid for.
 *
 * Squad tells the server by itself, usually within seconds. This is for the
 * moment someone comes back from paying and that has not arrived yet.
 */
export function useCheckPayment(id: string | undefined) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () =>
      api.post<EventRegistration>('/payments/registrations/' + id + '/check/'),
    onSuccess: (fresh) => {
      qc.setQueryData<EventRegistration[]>(keys.myRegistrations, (list) =>
        list?.map((r) => (r.id === fresh.id ? { ...r, ...fresh } : r)),
      );
      if (fresh.payment_status === 'paid') qc.invalidateQueries({ queryKey: keys.events });
    },
  });
}

// ─── Claiming a seat and paying by transfer ───────────────────────────────

/** Said for a 429: the claim endpoint allows a few tries a minute. */
const TOO_MANY = 'Too many tries. Wait a minute, then try again.';

/**
 * Take a seat a coordinator bought, with the code they gave out (an older,
 * six-character code also needs its ticket number). The seat comes back as
 * one of the teen's own tickets.
 */
export function useClaimTicket() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (input: { claim_code: string; registration_id?: string }) => {
      try {
        return await api.post<EventRegistration>('/events/registrations/claim/', input);
      } catch (err) {
        if (err instanceof ApiError && err.status === 429) throw new ApiError(429, TOO_MANY);
        throw err;
      }
    },
    onSuccess: (seat) => {
      qc.setQueryData<EventRegistration[]>(keys.myRegistrations, (list) =>
        list ? [seat, ...list.filter((r) => r.id !== seat.id)] : list,
      );
      qc.invalidateQueries({ queryKey: keys.myRegistrations });
      qc.invalidateQueries({ queryKey: ['event-live'] });
    },
  });
}

/** The transfer receipts sent for one of the teen's tickets, newest first. */
export function useMyReceipts(registration: string | undefined, enabled = true) {
  return useQuery({
    queryKey: keys.receipts(registration ?? ''),
    queryFn: async () =>
      unwrap(
        await api.get<Paginated<Receipt>>('/payments/receipts/?registration=' + registration),
      ),
    enabled: enabled && !!registration,
    staleTime: STALE.inbox,
    retry: retryTransient,
  });
}

/**
 * Send a transfer receipt for a ticket or a group. The picked photo goes the
 * same way the profile photo does (see `useUploadAvatar`).
 */
export function useSendReceipt() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ file: asset, ...fields }: ReceiptInput) => {
      const body = new FormData();
      for (const [key, value] of Object.entries(fields)) {
        if (value) body.append(key, value);
      }
      const name = asset.fileName ?? `receipt.${extensionFor(asset.mimeType)}`;
      const file =
        Platform.OS === 'web'
          ? await (await fetch(asset.uri)).blob()
          : (new File(asset.uri) as unknown as Blob);
      body.append('file', file, name);
      return api.post<Receipt>('/payments/receipts/', body);
    },
    onSuccess: (receipt) => {
      if (receipt.registration) {
        qc.invalidateQueries({ queryKey: keys.receipts(receipt.registration) });
        qc.invalidateQueries({ queryKey: keys.myRegistrations });
        qc.invalidateQueries({ queryKey: ['event-live'] });
      }
      if (receipt.batch) {
        qc.invalidateQueries({ queryKey: keys.batch(receipt.batch) });
        qc.invalidateQueries({ queryKey: ['batches'] });
      }
    },
  });
}

// ─── Groups (coordinators) ─────────────────────────────────────────────────

/** The groups this coordinator can see, newest first. `status` '' is all. */
export function useBatches(status: string, enabled = true) {
  return useQuery({
    queryKey: keys.batches(status),
    queryFn: () =>
      fetchAllPages<BatchRow>('/events/batches/' + (status ? '?status=' + status : ''), {}, 10),
    enabled,
    staleTime: STALE.inbox,
    retry: retryTransient,
  });
}

export function useBatch(id: string | undefined) {
  return useQuery({
    queryKey: keys.batch(id ?? ''),
    queryFn: () => api.get<BatchDetail>('/events/batches/' + id + '/'),
    enabled: !!id,
    staleTime: STALE.inbox,
    retry: retryTransient,
  });
}

/** Upcoming events that take groups and are open for registration now. */
export function useGroupEvents(enabled = true) {
  return useQuery({
    queryKey: keys.groupEvents,
    queryFn: async () =>
      (
        await fetchAllPages<EventListItem>(
          '/events/events/?upcoming=true&ordering=start_datetime',
          {},
          5,
        )
      ).filter(
        (e) =>
          e.group_registration_enabled &&
          e.registration_status === 'open' &&
          // A manager's list includes drafts, which cannot take a group yet.
          e.status === 'published',
      ),
    enabled,
    // Asked again every time the new-group screen opens. An organiser opens
    // an event for groups on the website, then a coordinator comes here for
    // it: a list kept for the catalogue's ten minutes (and between launches)
    // would not have it yet. What was kept still shows while this loads.
    staleTime: 0,
    refetchOnMount: 'always',
    retry: retryTransient,
  });
}

/** What a group of this size costs, group price included. */
export function useBatchQuote(event: string, male: number, female: number) {
  return useQuery({
    queryKey: keys.batchQuote(event, male, female),
    queryFn: () =>
      api.post<BatchQuote>('/events/batches/quote/', {
        event,
        male_count: male,
        female_count: female,
      }),
    enabled: !!event && male + female > 0,
    staleTime: STALE.catalogue,
    retry: retryTransient,
  });
}

export function useCreateBatch() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (input: BatchInput) => api.post<BatchDetail>('/events/batches/', input),
    onSuccess: (batch) => {
      qc.setQueryData(keys.batch(batch.id), batch);
      qc.invalidateQueries({ queryKey: ['batches'] });
      qc.invalidateQueries({ queryKey: keys.events });
    },
  });
}

/** One seat's name, and for a child their age and the parent to call (`PATCH batches/<id>/seats/`). */
export interface SeatName {
  registration_id: string;
  name: string;
  age?: number | null;
  guardian_name?: string;
  guardian_phone?: string;
}

/** Put a name on a seat before anyone claims it: a child's seat is never claimed. */
export function useNameSeat(id: string | undefined) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (seat: SeatName) => {
      const result = await api.patch<{
        updated: number;
        errors: { error: string }[];
        batch: BatchDetail;
      }>('/events/batches/' + id + '/seats/', { seats: [seat] });
      if (!result.updated) throw new Error(result.errors[0]?.error ?? 'That seat could not be named.');
      return result.batch;
    },
    onSuccess: async (batch) => {
      // A refresh already on its way would land after this and put the old
      // names back: stop it before writing what the server just returned.
      await qc.cancelQueries({ queryKey: keys.batch(batch.id) });
      qc.setQueryData(keys.batch(batch.id), batch);
      qc.invalidateQueries({ queryKey: ['console', 'desk'] });
    },
  });
}

/**
 * Squad's page for what a group still owes. `returnTo` is the app's own
 * address for the group: the page Squad ends on links back to it.
 */
export function useBatchCheckout(id: string | undefined) {
  return useMutation({
    mutationFn: (returnTo: string) =>
      api.post<Omit<Checkout, 'pay_link'>>('/payments/batches/' + id + '/checkout/', {
        return_to: returnTo,
      }),
  });
}

/** Ask the server to ask Squad whether the group has been paid for. */
export function useCheckBatchPayment(id: string | undefined) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api.post<BatchDetail>('/payments/batches/' + id + '/check/'),
    onSuccess: (fresh) => {
      qc.setQueryData(keys.batch(fresh.id), fresh);
      qc.invalidateQueries({ queryKey: ['batches'] });
    },
  });
}

// ─── Bible ─────────────────────────────────────────────────────────────────

export function useTranslations() {
  return useQuery({
    queryKey: keys.translations,
    // The server first, because a translation can be added; the phone's copy
    // when the server cannot be reached, so the picker still opens offline.
    queryFn: async () => {
      try {
        const rows = unwrap(await api.get<Paginated<BibleTranslation>>('/bible/translations/'));
        writeList('translations', rows);
        return rows;
      } catch (err) {
        const saved = await readList<BibleTranslation[]>('translations');
        if (saved) return saved;
        throw err;
      }
    },
    staleTime: STALE.scripture,
    gcTime: STALE.scripture,
    // Runs with no signal too: it has somewhere to look besides the network.
    networkMode: 'always',
    retry: retryTransient,
  });
}

/**
 * Every book of the Bible, once.
 *
 * Two things the raw endpoint gets wrong for a picker:
 *
 * 1. It is paginated at 20 rows and ignores `page_size`, so a single request
 *    returned Genesis-to-Numbers and nothing else — John was never in the list.
 * 2. Books are stored per translation, so 66 books across two translations is
 *    132 rows and every name appears twice.
 *
 * So: fetch all pages, then collapse to one row per `osis_code`, in canonical
 * order. `chapter_count` comes along to bound chapter navigation.
 */
export function useBooks() {
  return useQuery({
    queryKey: keys.books,
    queryFn: async () => {
      // The 66 books do not change. Once this phone has the list, it is never
      // asked for again: that was four or more requests on every cold start.
      const saved = await readList<BibleBook[]>('books');
      if (saved?.length) return saved;

      // `page_size` turns seven requests into one on a server that honours
      // it; an older one ignores it and the pages are walked as before.
      const rows = await fetchAllPages<BibleBook>('/bible/books/?page_size=200');

      const byOsis = new Map<string, BibleBook>();
      for (const book of rows) {
        if (!byOsis.has(book.osis_code)) byOsis.set(book.osis_code, book);
      }

      const books = [...byOsis.values()].sort((a, b) => a.book_number - b.book_number);
      if (books.length) writeList('books', books);
      return books;
    },
    staleTime: STALE.scripture,
    gcTime: STALE.scripture,
    // Runs with no signal too: it has somewhere to look besides the network.
    networkMode: 'always',
    retry: retryTransient,
  });
}

/**
 * Saved-state for one content domain, as the screens actually need it.
 *
 * Wraps the favourites list and the toggle into a membership test, so a card
 * asks "is this saved?" rather than searching a list itself. Disabled for
 * guests — the endpoint is authenticated, and a signed-out teen has no saved
 * items to show.
 */
export function useSaved(contentType: string, enabled = true) {
  const favorites = useFavorites(enabled);
  const toggle = useToggleFavorite();

  const ids = new Set(
    (favorites.data ?? [])
      .filter((f) => f.content_type === contentType)
      .map((f) => f.content_id),
  );

  return {
    isSaved: (id: string) => ids.has(id),
    count: ids.size,
    toggle: (id: string) => toggle.mutate({ contentType, contentId: id, saved: ids.has(id) }),
    /** True while the list is still loading, so cards can avoid a flicker. */
    loading: favorites.isPending && enabled,
    /**
     * Saving is unavailable right now.
     *
     * Lets a screen hide the bookmark affordance instead of offering a control
     * that silently fails — the endpoint 500s when the `profiles_favorite`
     * table is missing, and an unreachable feature should look absent, not
     * broken.
     */
    unavailable: favorites.isError,
  };
}

/**
 * A chapter, resolved by address rather than by primary key.
 *
 * The reader knows "John 3", not a chapter UUID, and `/bible/lookup/` takes the
 * address directly — so no list-then-fetch round trip is needed to open a
 * passage from a devotional's Scripture card or a shared link.
 */
export function useScripture(book: string, chapter: number, translation?: string) {
  const params = new URLSearchParams({ book, chapter: String(chapter) });
  if (translation) params.set('translation', translation);

  return useQuery({
    queryKey: keys.passage(book, chapter, translation),
    // The phone first. A chapter read once is kept on the device (see
    // `data/bibleStore.ts`), so opening it again costs no request and needs no
    // signal. Only a chapter this phone has never seen goes to the server.
    queryFn: async () => {
      const saved = await readChapter(book, chapter, translation);
      if (saved) return saved;

      const fetched = await api.get<ScriptureLookup>('/bible/lookup/?' + params.toString());
      // A licensed translation is read online only: its licence has not been
      // checked for keeping text on a device, so it is never written down.
      if (fetched.translation?.source_type !== 'remote') writeChapter(fetched, !translation);
      return fetched;
    },
    // Scripture text is immutable, so once fetched it never needs revalidating.
    staleTime: STALE.scripture,
    gcTime: STALE.scripture,
    // Without this the query waits for a connection before it even looks on
    // the phone, which defeats the point of having the chapter saved.
    networkMode: 'always',
    retry: retryTransient,
  });
}

/**
 * Update the signed-in teen's profile.
 *
 * `PATCH /profiles/me/` takes a partial, so this sends only what changed rather
 * than round-tripping the whole record and risking clobbering a field the
 * screen never showed.
 */
export function useUpdateProfile() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (patch: Partial<TeenProfile>) => api.patch<TeenProfile>('/profiles/me/', patch),
    onSuccess: (updated) => {
      qc.setQueryData(keys.profile, updated);
      qc.invalidateQueries({ queryKey: keys.profile });
    },
  });
}

/**
 * Replace the profile picture.
 *
 * Multipart rather than JSON: `avatar` is an ImageField, so the bytes go up as
 * a file part. React Native builds the part from a local file URI plus a name
 * and mime type — there is no File object to hand it.
 */
export function useUploadAvatar() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (asset: {
      uri: string;
      mimeType?: string;
      fileName?: string;
      /** The web picker hands back the browser File; use it when present. */
      file?: Blob;
    }) => {
      const body = new FormData();
      const name = asset.fileName ?? `avatar.${extensionFor(asset.mimeType)}`;

      // The global fetch here is Expo's, which cannot send React Native's old
      // `{ uri, name, type }` file object: it throws before any request goes
      // out. It sends an expo-file-system `File`, read from the picked image.
      // On the web the picker already has the browser File, and sending that
      // avoids re-reading a blob URL, which some iOS Safari versions refuse.
      const file =
        asset.file ??
        (Platform.OS === 'web'
          ? await (await fetch(asset.uri)).blob()
          : (new File(asset.uri) as unknown as Blob));
      body.append('avatar', file, name);

      return api.patch<TeenProfile>('/profiles/me/', body);
    },
    onSuccess: (updated) => {
      // The update reply carries only the writable fields, so only the new
      // photo is copied across; replacing the whole cached profile with it
      // blanked the name and age until the refetch landed.
      qc.setQueryData<TeenProfile>(keys.profile, (old) =>
        old ? { ...old, avatar: updated.avatar } : old,
      );
      qc.invalidateQueries({ queryKey: keys.profile });
    },
  });
}

function extensionFor(mime: string | undefined): string {
  if (!mime) return 'jpg';
  if (mime.includes('png')) return 'png';
  if (mime.includes('webp')) return 'webp';
  if (mime.includes('heic')) return 'heic';
  return 'jpg';
}

// ─── Notification preferences ──────────────────────────────────────────────

export function useNotificationPreferences(enabled = true) {
  return useQuery({
    queryKey: keys.notificationPrefs,
    queryFn: () => api.get<NotificationPreferences>('/notifications/preferences/'),
    enabled,
    staleTime: STALE.mine,
    retry: retryTransient,
  });
}

/**
 * Change a reminder setting.
 *
 * Optimistic, because a toggle that lags reads as broken. 07-feature-specs
 * describes reminders as a ladder of rungs the server steps down on its own, so
 * the client only ever sets preferences — it never computes which rung is next.
 */
export function useUpdateNotificationPreferences() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (patch: Partial<NotificationPreferences>) =>
      api.patch<NotificationPreferences>('/notifications/preferences/', patch),
    onMutate: async (patch) => {
      await qc.cancelQueries({ queryKey: keys.notificationPrefs });
      const previous = qc.getQueryData<NotificationPreferences>(keys.notificationPrefs);
      if (previous) {
        qc.setQueryData<NotificationPreferences>(keys.notificationPrefs, { ...previous, ...patch });
      }
      return { previous };
    },
    onError: (_err, _patch, context) => {
      if (context?.previous) qc.setQueryData(keys.notificationPrefs, context.previous);
    },
    onSettled: () => qc.invalidateQueries({ queryKey: keys.notificationPrefs }),
  });
}

// ─── Identity & capabilities ───────────────────────────────────────────────

/**
 * The signed-in user's permissions.
 *
 * Long-lived in cache: a teen's role does not change between app launches, and
 * this gates UI on every screen that has a leader affordance.
 */
export function useIdentity(enabled = true) {
  return useQuery({
    queryKey: keys.identity,
    queryFn: () => api.get<Identity>('/identity/me/'),
    enabled,
    staleTime: 30 * 60 * 1000,
    retry: retryTransient,
  });
}

/**
 * Whether the current user holds a permission.
 *
 * Never branches on a role code — 05-navigation.md and the console project
 * notes both require capability checks, because roles are assigned per scope
 * and a role name tells you nothing about what it can do here.
 */
// ─── The registration desk ─────────────────────────────────────────────────

/** Upcoming events with anyone in them this person may see at the desk. */
export function useDeskEvents(enabled = true) {
  return useQuery({
    queryKey: keys.deskEvents,
    queryFn: () => api.get<DeskEvent[]>('/events/desk/events/'),
    enabled,
    staleTime: STALE.inbox,
    retry: retryTransient,
  });
}

export function useDeskEvent(id: string | undefined) {
  return useQuery({
    queryKey: keys.deskEvent(id ?? ''),
    queryFn: () => api.get<DeskEventDetail>('/events/desk/events/' + id + '/'),
    enabled: !!id,
    staleTime: STALE.inbox,
    retry: retryTransient,
  });
}

/** The people for one event. A camp is a few hundred: fetched whole, ten pages at most. */
/**
 * The desk's people for an event. `province` narrows to one province: its
 * code from `by_province` ('guest' for guests, 'none' for "Not given"), or ''
 * for every province.
 */
export function useDeskPeople(
  event: string | undefined,
  show: DeskFilter,
  search: string,
  province = '',
) {
  return useQuery({
    queryKey: keys.deskPeople(event ?? '', show, search, province),
    queryFn: () => {
      const params = new URLSearchParams({ event: event ?? '' });
      if (show) params.set('show', show);
      if (search.trim()) params.set('search', search.trim());
      if (province) params.set('province', province);
      // 200 a page (the server's most), and every page: a camp can be large,
      // and a list that stops part way looks complete when it is not.
      params.set('page_size', '200');
      return fetchAllPages<DeskRegistration>('/events/desk/registrations/?' + params, {}, 100);
    },
    enabled: !!event,
    staleTime: STALE.inbox,
    retry: retryTransient,
  });
}

/** Confirm or decline an application. Refreshes the desk's numbers and lists. */
export function useDecideApplication() {
  const qc = useQueryClient();
  return useMutation({
    /**
     * `approve` confirms the application; `cash` also records money paid at
     * the venue; `group_cash` records it for a coordinator's whole group;
     * `checkin` lets them in. Confirming never checks anyone in.
     */
    mutationFn: ({
      id,
      decision,
      reason,
      amount,
    }: {
      id: string;
      decision: 'approve' | 'decline' | 'cash' | 'group_cash' | 'checkin';
      reason?: string;
      amount?: string;
    }) => {
      const path = '/events/desk/registrations/' + id + '/';
      // A coordinator's group paid in cash: every seat in it, at once.
      if (decision === 'group_cash')
        return api.post<DeskRegistration>(path + 'group-cash/', amount ? { amount } : {});
      if (decision === 'decline') return api.post<DeskRegistration>(path + 'decline/', { reason: reason ?? '' });
      if (decision === 'checkin') return api.post<DeskRegistration>(path + 'checkin/', {});
      if (decision === 'cash')
        return api.post<DeskRegistration>(path + 'approve/', { paid_cash: true, ...(amount ? { amount } : {}) });
      return api.post<DeskRegistration>(path + 'approve/', {});
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['console', 'desk'] });
    },
  });
}

export function useCan(permission: string, enabled = true): boolean {
  const identity = useIdentity(enabled);
  if (!identity.data) return false;
  return identity.data.is_superuser || identity.data.permissions.includes(permission);
}

// ─── Authoring (Console) ───────────────────────────────────────────────────

/**
 * Devotionals awaiting work.
 *
 * The teen Library pins `status=published`; this deliberately asks for the
 * unpublished ones. The endpoint only widens its queryset for users who can
 * manage content, so a teen calling this would simply get nothing back.
 */
export function useDraftDevotionals(enabled = true) {
  return useQuery({
    queryKey: keys.drafts,
    queryFn: async () => {
      // Approved items are still waiting on a publish, so they stay in the queue.
      const [drafts, review, approved] = await Promise.all([
        fetchAllPages<DevotionalListItem>('/content/devotionals/?status=draft&page_size=200'),
        fetchAllPages<DevotionalListItem>(
          '/content/devotionals/?status=in_review&page_size=200',
        ).catch(
          () => [] as DevotionalListItem[],
        ),
        fetchAllPages<DevotionalListItem>(
          '/content/devotionals/?status=approved&page_size=200',
        ).catch(
          () => [] as DevotionalListItem[],
        ),
      ]);
      return [...drafts, ...review, ...approved].sort(
        (a, b) => +new Date(b.date) - +new Date(a.date),
      );
    },
    enabled,
    staleTime: STALE.personal,
    retry: retryTransient,
  });
}

/** Move a devotional through the review workflow. */
export function useDevotionalWorkflow() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({
      id,
      action,
    }: {
      id: string;
      action: 'submit_for_review' | 'approve' | 'reject' | 'publish';
    }) => api.post<DevotionalListItem>(`/content/devotionals/${id}/${action}/`, {}),
    onSuccess: (_data, { id }) => {
      qc.invalidateQueries({ queryKey: keys.drafts });
      qc.invalidateQueries({ queryKey: keys.devotional(id) });
      qc.invalidateQueries({ queryKey: keys.devotionals() });
      // Publishing today's devotional changes what Today shows.
      qc.invalidateQueries({ queryKey: keys.today });
    },
  });
}

/**
 * The sign-up church picker.
 *
 * Public, so it works before an account exists. `level` is the kind of node
 * wanted beneath `parent` — asking a zone for its parishes skips the Area
 * level the sign-up flow does not show. With no parent it lists regions.
 */
export function useChurchNodes(
  parent: string | null,
  level: ChurchLevel,
  search = '',
  enabled = true,
) {
  return useQuery({
    queryKey: keys.church(parent, level, search),
    queryFn: ({ signal }) => {
      const params = new URLSearchParams();
      if (parent) {
        params.set('parent', parent);
        params.set('type', level);
      }
      if (search) params.set('q', search);
      const query = params.toString();
      return api
        .get<{ results: ChurchNode[] }>(
          `/hierarchy/public/children/${query ? `?${query}` : ''}`,
          { anonymous: true, signal },
        )
        .then((body) => body.results);
    },
    enabled,
    staleTime: STALE.catalogue,
    retry: retryTransient,
  });
}

// ─── Library: articles and media ───────────────────────────────────────────

/** Published articles, newest first. */
export function useArticles(search?: string) {
  const params = new URLSearchParams();
  if (search) params.set('search', search);
  const query = params.toString();

  return useQuery({
    queryKey: keys.articles(search),
    queryFn: async () =>
      unwrap(
        await api.get<Paginated<ArticleListItem>>(`/content/articles/${query ? `?${query}` : ''}`),
      ),
    staleTime: STALE.catalogue,
    retry: retryTransient,
  });
}

export function useArticle(id: string | undefined) {
  return useQuery({
    queryKey: keys.article(id ?? ''),
    queryFn: () => api.get<ArticleDetail>('/content/articles/' + id + '/'),
    enabled: !!id,
    staleTime: STALE.catalogue,
    retry: retryTransient,
  });
}

/**
 * Podcast and video episodes, newest first.
 *
 * One list for both kinds: the Library splits it into Listen and Watch by
 * `has_audio` / `has_video`, so an episode published as both appears on both
 * shelves without a second request.
 */
export function useEpisodes(search?: string) {
  const params = new URLSearchParams();
  if (search) params.set('search', search);
  const query = params.toString();

  return useQuery({
    queryKey: keys.episodes(search),
    queryFn: async () =>
      unwrap(
        await api.get<Paginated<MediaEpisode>>(`/media/episodes/${query ? `?${query}` : ''}`),
      ),
    staleTime: STALE.catalogue,
    retry: retryTransient,
  });
}

/**
 * One reading or one episode, as query options rather than a hook, for
 * screens that need several at once (`useQueries` on Saved).
 *
 * The episode detail endpoint names its series differently from the list
 * (`series_detail.title`, not `series_title`), so it is brought into the
 * list's shape here and every screen can treat the two alike.
 */
export function devotionalQuery(id: string) {
  return {
    queryKey: keys.devotional(id),
    queryFn: () => api.get<DevotionalDetail>('/content/devotionals/' + id + '/'),
    staleTime: STALE.catalogue,
    retry: retryTransient,
  };
}

export function episodeQuery(id: string) {
  return {
    queryKey: keys.episode(id),
    queryFn: async (): Promise<MediaEpisode> => {
      const episode = await api.get<MediaEpisode & { series_detail?: { title: string } | null }>(
        '/media/episodes/' + id + '/',
      );
      return { ...episode, series_title: episode.series_title ?? episode.series_detail?.title ?? '' };
    },
    staleTime: STALE.catalogue,
    retry: retryTransient,
  };
}

// ─── Bible: search, sharing, bookmarks, history ────────────────────────────

/**
 * Turn "John 3" or "jn 3:16" into an address the reader can open.
 *
 * Used when another screen links into the Bible with only the words of a
 * reference — the continue-reading card knows "John 3", not an OSIS code.
 */
export function useReference(text: string | undefined) {
  return useQuery({
    queryKey: keys.reference(text ?? ''),
    queryFn: () =>
      api.get<ScriptureLookup>('/bible/lookup/?' + new URLSearchParams({ q: text ?? '' }).toString()),
    enabled: !!text,
    staleTime: STALE.scripture,
    retry: retryTransient,
  });
}

export function useScriptureSearch(text: string, translation?: string) {
  const params = new URLSearchParams({ q: text, limit: '40' });
  if (translation) params.set('translation', translation);

  return useQuery({
    queryKey: keys.scriptureSearch(text, translation),
    queryFn: () => api.get<ScriptureSearch>('/bible/search/?' + params.toString()),
    enabled: text.length >= 2,
    staleTime: STALE.scripture,
    retry: retryTransient,
  });
}

export function useBookmarks(enabled = true) {
  return useQuery({
    queryKey: keys.bookmarks,
    queryFn: () => fetchAllPages<Bookmark>('/bible/bookmarks/?page_size=200'),
    enabled,
    staleTime: STALE.mine,
    retry: retryTransient,
  });
}

/**
 * Save or unsave one verse.
 *
 * A bookmark has nothing to edit, so saving creates the row and unsaving
 * deletes it. The list is refetched afterwards rather than patched by hand:
 * the server's copy carries the verse text the Saved screen shows.
 */
export function useToggleBookmark() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (input: { verseId: string; bookmarkId?: string }) =>
      input.bookmarkId
        ? api.delete('/bible/bookmarks/' + input.bookmarkId + '/')
        : api.post<Bookmark>('/bible/bookmarks/', { verse: input.verseId }),
    onSettled: () => qc.invalidateQueries({ queryKey: keys.bookmarks }),
  });
}

// ─── Bible: highlights ─────────────────────────────────────────────────────

/**
 * Each highlighted verse as the server last confirmed it: its row id and colour.
 *
 * The cache can't answer that once a tap has been drawn ahead of the server: an
 * optimistic row has no real id yet, and its colour may never land. Writes look
 * here instead, and run one at a time (see `scope` below), so a second tap
 * always sees the first one's answer. A failed write paints back from here.
 * A verse with no entry has no highlight, as far as this phone has heard.
 */
const confirmedHighlights = new Map<string, { id: string; color: HighlightColor }>();

function rememberHighlights(rows: Highlight[]) {
  for (const row of rows) confirmedHighlights.set(row.verse, { id: row.id, color: row.color });
}

/**
 * The highlights on one chapter. Small: the reader asks for the page it has
 * open, not for every highlight the teen has ever made.
 */
export function useChapterHighlights(chapterId: string | undefined, enabled = true) {
  return useQuery({
    queryKey: keys.chapterHighlights(chapterId ?? ''),
    queryFn: async () => {
      const rows = await fetchAllPages<Highlight>(
        '/bible/highlights/?' + new URLSearchParams({ chapter: chapterId ?? '' }).toString(),
      );
      rememberHighlights(rows);
      return rows;
    },
    enabled: enabled && !!chapterId,
    staleTime: STALE.mine,
    retry: retryTransient,
  });
}

/** Every highlight, newest first, with its verse's words (the Saved screen). */
export function useHighlights(enabled = true) {
  return useQuery({
    queryKey: keys.highlights,
    queryFn: async () => {
      const rows = await fetchAllPages<Highlight>('/bible/highlights/');
      rememberHighlights(rows);
      return rows;
    },
    enabled,
    staleTime: STALE.mine,
    retry: retryTransient,
  });
}

/** The verse's highlight as the server has it now, or null. */
async function lookUpHighlight(verseId: string): Promise<Highlight | null> {
  const [row] = await fetchAllPages<Highlight>(
    '/bible/highlights/?' + new URLSearchParams({ verse: verseId }).toString(),
  );
  return row ?? null;
}

/** Delete one row; already gone counts as done. */
async function deleteHighlight(id: string): Promise<boolean> {
  try {
    await api.delete('/bible/highlights/' + id + '/');
    return true;
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) return false;
    throw error;
  }
}

/** Create, recolour or clear one verse's highlight, whichever gets it to `color`. */
async function writeHighlight(verseId: string, color: HighlightColor | null): Promise<void> {
  const known = confirmedHighlights.get(verseId);

  if (color === null) {
    // Without a known id, or with one that is gone, the verse may still carry
    // a highlight: one made where the answer was lost on the way back, or one
    // re-made on another device. Ask the server which, rather than assume.
    const deleted = known ? await deleteHighlight(known.id) : false;
    if (!deleted) {
      const current = await lookUpHighlight(verseId);
      if (current) await deleteHighlight(current.id);
    }
    confirmedHighlights.delete(verseId);
    return;
  }

  if (known) {
    try {
      await api.patch<Highlight>('/bible/highlights/' + known.id + '/', { color });
      confirmedHighlights.set(verseId, { id: known.id, color });
      return;
    } catch (error) {
      if (!(error instanceof ApiError && error.status === 404)) throw error;
      confirmedHighlights.delete(verseId);
    }
  }

  try {
    const made = await api.post<Highlight>('/bible/highlights/', { verse: verseId, color });
    confirmedHighlights.set(verseId, { id: made.id, color });
  } catch (error) {
    if (!(error instanceof ApiError && error.status === 400)) throw error;
    // One highlight per verse: this one was made somewhere this phone has not
    // heard about yet. Find it and recolour it instead.
    const existing = await lookUpHighlight(verseId);
    if (!existing) throw error;
    await api.patch<Highlight>('/bible/highlights/' + existing.id + '/', { color });
    confirmedHighlights.set(verseId, { id: existing.id, color });
  }
}

type HighlightWrite = { verseId: string; chapterId?: string; color: HighlightColor | null };

/**
 * Show one verse in `color` (or with no highlight) in every list that holds it.
 * A verse that gains a highlight joins its chapter's list when the chapter is
 * known; Saved waits for its refetch, which brings the verse's words with it.
 */
function paintHighlight(
  qc: ReturnType<typeof useQueryClient>,
  { verseId, chapterId, color }: HighlightWrite,
) {
  qc.setQueriesData<Highlight[]>({ queryKey: keys.highlights }, (old) =>
    old
      ?.filter((h) => color !== null || h.verse !== verseId)
      .map((h) => (h.verse === verseId && color ? { ...h, color } : h)),
  );
  if (chapterId && color) {
    qc.setQueryData<Highlight[]>(keys.chapterHighlights(chapterId), (old = []) =>
      old.some((h) => h.verse === verseId)
        ? old
        : [...old, { id: `optimistic-${verseId}`, verse: verseId, color }],
    );
  }
}

const HIGHLIGHT_MUTATION = ['bible', 'highlight'] as const;

/**
 * Highlight a verse in a colour, or clear it with `null`.
 *
 * Drawn at once, before the server answers: a highlight is a pen stroke and
 * must feel like one. The writes go out one at a time, in the order tapped, so
 * flicking yellow → green → blue ends blue on the server as well as on screen.
 * The chapter is refetched only once the last write has landed, or a refetch
 * in between would briefly paint an older colour back.
 */
export function useSetHighlight(options: { onError?: () => void } = {}) {
  const qc = useQueryClient();
  const { onError } = options;
  return useMutation({
    mutationKey: HIGHLIGHT_MUTATION,
    scope: { id: 'bible-highlight' },
    /**
     * `chapterId` is the chapter the verse is on, when the caller knows it (the
     * reader does). Without it a new highlight is not drawn ahead of the
     * server, but recolouring and clearing still are, wherever it is shown.
     */
    mutationFn: (input: HighlightWrite) => writeHighlight(input.verseId, input.color),
    onMutate: async (input) => {
      await qc.cancelQueries({ queryKey: keys.highlights });
      paintHighlight(qc, input);
    },
    // Here rather than on each `mutate` call: a later call replaces an earlier
    // one's callbacks, so a failure queued behind another tap would go unsaid.
    onError: (_error, input) => {
      // Paint back what the server is known to hold, unless a later tap on the
      // same verse is still on its way: that one decides what shows. Done
      // here, not left to the refetch, because with no signal that fails too.
      const later = qc
        .getMutationCache()
        .findAll({ mutationKey: HIGHLIGHT_MUTATION, status: 'pending' })
        .filter((m) => (m.state.variables as HighlightWrite | undefined)?.verseId === input.verseId);
      if (later.length <= 1) {
        paintHighlight(qc, {
          ...input,
          color: confirmedHighlights.get(input.verseId)?.color ?? null,
        });
      }
      onError?.();
    },
    onSettled: () => {
      // This mutation still counts as running while it settles. Refetching
      // while a later tap is in flight would paint an older colour back.
      if (qc.isMutating({ mutationKey: HIGHLIGHT_MUTATION }) > 1) return;
      qc.invalidateQueries({ queryKey: keys.highlights });
    },
  });
}

/**
 * Tell the server a chapter was read.
 *
 * This is what moves "Continue reading" on Today and the chapter count on Me.
 * Every call also writes one entry to the teen's activity history, so the
 * reader calls it once per chapter, never on every visit.
 */
export function useRecordChapterRead() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (chapterId: string) =>
      api.post('/bible/reading-history/record/', { chapter: chapterId }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: keys.today });
      qc.invalidateQueries({ queryKey: keys.progress });
    },
  });
}

// ─── Progress calendar ─────────────────────────────────────────────────────

/** The days of one month the teen did something on. `month` is "YYYY-MM". */
export function useProgressCalendar(month: string, enabled = true) {
  return useQuery({
    queryKey: keys.calendar(month),
    queryFn: () => api.get<ProgressCalendar>('/progress/calendar/?month=' + month),
    enabled,
    staleTime: STALE.mine,
    retry: retryTransient,
  });
}

// ─── Teacher tools ─────────────────────────────────────────────────────────

/**
 * This week's lesson, in the teacher's edition.
 *
 * `manuals/current/` knows which manual belongs to this week, and sends the
 * teacher's notes with it to someone holding `content.view`. An older server
 * answered with the teen edition whoever asked, so if the notes are missing a
 * second request fetches them from the detail route. A week with nothing
 * published is `null`, not an error: it is a normal state the screen has
 * words for.
 */
export function useCurrentLesson(enabled = true) {
  return useQuery({
    queryKey: keys.lesson,
    queryFn: async () => {
      let current: ManualDetail;
      try {
        current = await api.get<ManualDetail>('/content/manuals/current/');
      } catch (err) {
        if (err instanceof ApiError && err.status === 404) return null;
        throw err;
      }
      // A server that knows the caller may see the teacher's edition sends it
      // in that first answer, and there is nothing more to ask for.
      if ('has_teacher_edition' in current) return current;
      try {
        return await api.get<ManualDetail>(`/content/manuals/${current.id}/`);
      } catch {
        // The lesson itself is worth showing even if the teacher's half fails.
        return current;
      }
    },
    enabled,
    staleTime: STALE.catalogue,
    retry: retryTransient,
  });
}

/** The class list with this week's reading (identity/class_views.py). */
export function useClassRoster(enabled = true) {
  return useQuery({
    queryKey: keys.classRoster,
    queryFn: () => api.get<ClassRoster>('/identity/class/'),
    enabled,
    staleTime: STALE.personal,
    retry: retryTransient,
  });
}

export function useClassMember(id: string | undefined) {
  return useQuery({
    queryKey: keys.classMember(id ?? ''),
    queryFn: () => api.get<ClassMemberDetail>(`/identity/class/${id}/`),
    enabled: !!id,
    staleTime: STALE.personal,
    retry: retryTransient,
  });
}

/** Events on today that this person may check people in to. Often none. */
export function useCheckInToday(enabled = true) {
  return useQuery({
    queryKey: keys.checkInToday,
    queryFn: async () =>
      (await api.get<{ events: CheckInEvent[] }>('/events/checkin/today/')).events,
    enabled,
    staleTime: STALE.personal,
    retry: retryTransient,
  });
}

/**
 * Send one ticket code to be checked in.
 *
 * A plain function rather than a mutation hook: the scanner also replays
 * scans it saved while offline, from outside any component's render.
 */
export function scanTicket(event: string, code: string, method: 'qr_scan' | 'manual') {
  return api.post<CheckInResult>('/events/checkin/scan/', { event, code, method });
}

/** Find a ticket by name or number. Needs two letters before it asks. */
export function useCheckInSearch(event: string | undefined, text: string) {
  const query = text.trim();
  return useQuery({
    queryKey: keys.checkInSearch(event ?? '', query),
    queryFn: async () =>
      (
        await api.get<{ results: CheckInAttendee[] }>(
          `/events/checkin/search/?event=${event}&q=${encodeURIComponent(query)}`,
        )
      ).results,
    enabled: !!event && query.length >= 2,
    staleTime: 15 * 1000,
    retry: retryTransient,
  });
}
