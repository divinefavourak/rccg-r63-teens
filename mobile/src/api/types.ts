/**
 * Response shapes, transcribed from the Django serializers in `../backend`.
 *
 * Written by hand rather than generated: `manage.py spectacular` reports 278
 * errors on this schema because the hand-rolled `APIView`s (Today, Progress,
 * Bible search) declare no serializer_class, so the generated types would be
 * `unknown` exactly where the app needs them most.
 *
 * Source of truth for each block is named in its comment. When the backend
 * serializer changes, this file changes with it.
 */

// ─── Auth (users/views.py CustomTokenObtainPairView) ───────────────────────

export interface AuthUser {
  id: string;
  username: string;
  email: string;
  first_name: string;
  last_name: string;
  gender?: string | null;
  is_verified?: boolean;
  /** Absolute URL, or null until the teen adds a photo. */
  profile_picture?: string | null;
  /** In `+234…` form. */
  phone?: string | null;
  /** Where the teen worships, as free text copied from the tree at sign-up. */
  province?: string | null;
  province_display?: string | null;
  zone?: string | null;
  area?: string | null;
  parish?: string | null;
  /**
   * False for an account made with Google or a code, which never set a
   * password: deleting it is confirmed by typing DELETE instead.
   */
  has_password?: boolean;
}

export interface LoginResponse {
  access: string;
  refresh: string;
  user: AuthUser;
  needs_gender: boolean;
}

/** One row of the public church picker (hierarchy/views.py PublicChildrenView). */
export type ChurchLevel = 'region' | 'province' | 'zone' | 'area' | 'parish';

export interface ChurchNode {
  id: string;
  name: string;
  node_type: ChurchLevel;
}

// ─── Today (today/serializers.py) ──────────────────────────────────────────

/** The devotional *card* — the body arrives separately from /content/. */
export interface TodayDevotional {
  id: string;
  title: string;
  date: string;
  author: string;
  excerpt: string;
  reading_time_minutes: number;
}

/** content/serializers.py MemoryVerseSerializer. */
export interface MemoryVerse {
  id: string;
  devotional: string | null;
  devotional_date: string | null;
  is_primary: boolean;
  reference_display: string;
  /** Resolves the override-or-Scripture rule server-side. */
  text: string;
  text_override: string | null;
  translation: string | null;
  translation_code: string | null;
  /** Copyright line licensed translations require. */
  attribution: string | null;
  start_verse: string | null;
  end_verse: string | null;
}

/** An address into the reader, not resolved text. */
export interface TodayScriptureReference {
  reference_display: string;
  kind: string;
  book_osis: string;
  chapter_number: number;
  start_verse_number: number | null;
  end_verse_number: number | null;
}

export interface TodayChallenge {
  id: string;
  title: string;
  description: string;
  challenge_date: string;
}

/** No deficit, no "days missed" — 12-gamification.md forbids shaming copy. */
export interface StreakState {
  current_length: number;
  longest_length: number;
  last_active_on: string | null;
}

/** bible/serializers.py ContinueReadingSerializer. */
export interface ContinueReading {
  /** The chapter's id. */
  chapter: string;
  chapter_detail: {
    id: string;
    number: number;
    /** "John 3" */
    reference: string;
    translation_code: string | null;
  };
  translation_code: string | null;
  verse_number: number | null;
}

/**
 * `GET /today/` — the whole screen in one call.
 *
 * Public: a guest gets the devotional, verse and challenge with the personal
 * half null. A pipeline gap is a 200 with `has_devotional: false`, never a 404.
 */
export interface TodayResponse {
  date: string;
  greeting: string;

  has_devotional: boolean;
  devotional: TodayDevotional | null;
  devotional_completed: boolean;

  memory_verse: MemoryVerse | null;
  scripture_references: TodayScriptureReference[];

  challenge: TodayChallenge | null;
  challenge_completed: boolean;

  streak: StreakState | null;
  grace_balance: number;
  continue_reading: ContinueReading | null;
}

// ─── Content (content/serializers.py) ──────────────────────────────────────

export interface DevotionalDetail {
  id: string;
  date: string;
  title: string;
  slug: string;
  author: string | null;

  /** The structured Scripture layer; may be null while the legacy strings hold. */
  memory_verse: MemoryVerse | null;
  scripture_references: TodayScriptureReference[];
  discussion_questions: { id: string; devotional: string; text: string; order: number }[];

  /**
   * The Open Heavens sections, as imported.
   *
   * Every one of these is optional per devotional, and a real entry usually
   * fills only some — so the reader renders each on its own presence rather
   * than assuming a fixed template.
   */
  memory_verse_passage: string | null;
  memory_verse_content: string | null;
  anchor_scripture: string | null;
  scripture_text: string | null;
  bible_text_passage: string | null;
  bible_text_content: string | null;
  content: string;
  key_point: string | null;
  action_point: string | null;
  prayer: string | null;
  confession: string | null;
  bible_in_one_year: string | null;
  /**
   * Present in the API but deliberately not rendered: the importer has been
   * filling it with a mojibake copy of the whole message rather than a hymn.
   */
  hymn: string | null;

  cover_image: string | null;
  has_audio: boolean;
  audio_url: string | null;
}

export interface DevotionalListItem {
  id: string;
  date: string;
  title: string;
  slug: string;
  memory_verse_passage: string | null;
  memory_verse_content: string | null;
  cover_image: string | null;
  has_audio: boolean;
  view_count: number;
  status: string;
  published_at: string | null;
}

// ─── Progress (progress/serializers.py) ────────────────────────────────────

export interface ProgressSummary {
  current_streak: number;
  longest_streak: number;
  last_active_on: string | null;
  grace_balance: number;
  devotionals_completed: number;
  chapters_read: number;
  books_read: number;
}

/** `GET /progress/restore/`. `length` is null when there is nothing to restore. */
export interface StreakRestoreOffer {
  length: number | null;
  days: string[];
}

// ─── Goals (profiles/serializers.py GoalSerializer) ────────────────────────

export interface Goal {
  id: string;
  text: string;
  is_done: boolean;
  created_at: string;
}

// ─── Events (events/serializers.py EventListSerializer) ────────────────────

export interface EventListItem {
  id: string;
  title: string;
  slug: string;
  event_type: string;
  short_description: string | null;
  start_datetime: string;
  end_datetime: string | null;
  venue: string | null;
  city: string | null;
  cover_image: string | null;
  is_virtual: boolean;
  is_free: boolean;
  price: string | null;
  current_price: string | null;
  registration_status: string;
  registration_count: number;
  max_attendees: number | null;
  spots_remaining: number | null;
  is_upcoming: boolean;
  is_featured: boolean;
  status: string;
  /** `online` pays on Squad; `manual` is a bank transfer and a receipt. */
  payment_method?: 'online' | 'manual';
  /** Whether coordinators can register groups for it. */
  group_registration_enabled?: boolean;
  /** Only coordinators register; a teen claims a seat with a code instead. */
  group_registration_only?: boolean;
  /**
   * People apply for themselves, and a coordinator (or the registration
   * department, for a guest) confirms them. Overrides `group_registration_only`
   * for someone without a code. Absent from a server older than it.
   */
  applications_enabled?: boolean;
  /**
   * The page to share it by: the flier as a chat preview, then on into the
   * app or the web app. Absent from a server older than it.
   */
  share_url?: string;
}

export interface EventDetail extends EventListItem {
  /** Written in the small Markdown of `data/markdown.ts`. */
  description: string | null;
  address: string | null;
  virtual_link: string | null;
  organizer_name: string | null;
  /** A plain list of items; empty when the organiser gave none. */
  what_to_bring: string[] | null;
  is_full: boolean;
  requires_guardian_consent: boolean;
  min_age: number | null;
  max_age: number | null;
  /** Where a transfer goes, on a `manual` event. Blank otherwise. */
  bank_name?: string;
  bank_account_number?: string;
  bank_account_name?: string;
  payment_instructions?: string;
}

// ─── During an event (events/programme.py) ─────────────────────────────────

export type CampSection = 'children' | 'teens';

export interface LiveOutline {
  id: string;
  section: CampSection;
  title: string;
  passages: string;
  memory_verse: string;
  /** This and the two below: the small Markdown of `data/markdown.ts`. */
  body: string;
  questions: string;
  /** The teacher's edition. The server leaves it out for everyone else. */
  teacher_notes?: string;
  updated_at: string;
}

export interface LiveSession {
  id: string;
  title: string;
  starts_at: string;
  ends_at: string | null;
  venue: string;
  note: string;
  /** Whose it is; blank is everyone's. */
  section: CampSection | '';
  /** Only those this person may read. */
  outlines: LiveOutline[];
}

export interface LiveUpdate {
  id: string;
  title: string;
  body: string;
  created_at: string;
}

export interface EventLive {
  event: string;
  is_registered: boolean;
  can_teach: boolean;
  sessions: LiveSession[];
  updates: LiveUpdate[];
}

// ─── Notifications (notifications/serializers.py) ──────────────────────────

export interface AppNotification {
  id: string;
  notification_type: string;
  rung: string | null;
  title: string;
  body: string;
  deep_link: string | null;
  data: Record<string, unknown> | null;
  is_read: boolean;
  read_at: string | null;
  pushed_at: string | null;
  created_at: string;
}

// ─── Bible (bible/serializers.py) ──────────────────────────────────────────

export interface BibleTranslation {
  id: string;
  code: string;
  name: string;
  /**
   * `remote`: a licensed translation (NIV, AMP, NASB, TPT) read online through
   * the server from YouVersion. Its chapters are never kept on the phone.
   */
  source_type?: 'local' | 'remote';
  attribution?: string | null;
  /** Whether the licence allows keeping the text on a device. */
  is_offline_capable?: boolean;
  /** True when the licence requires `copyright_notice` wherever the text is shown. */
  attribution_required?: boolean;
  copyright_notice?: string | null;
}

export interface BibleBook {
  id: string;
  translation: string;
  translation_code: string;
  /** 'Gen', 'John' — the canonical address segment. `osis` is not a field. */
  osis_code: string;
  book_number: number;
  name: string;
  abbreviation: string;
  testament: string;
  /** Bounds chapter navigation, so next/prev cannot walk past the end. */
  chapter_count: number;
}

export interface BibleVerse {
  id: string;
  /** Null for a licensed verse whose book the self-hosted text lacks. */
  chapter: string | null;
  number: number;
  text: string;
  reference: string;
  /**
   * The last verse of a joined block: The Message prints Lamentations 3:1-3 as
   * one block, so `number` 1, `last` 3. Absent from older servers and from
   * stored verses, where it is `number`: use `lastOf`.
   */
  last?: number;
  /**
   * False for a licensed verse (NIV, AMP…) with no matching verse in the
   * self-hosted text: it can be read, copied and shared, not saved or highlighted.
   */
  can_mark?: boolean;
}

export interface BibleChapterDetail {
  id: string;
  number: number;
  reference: string;
  translation_code: string | null;
  verses: BibleVerse[];
}

/** The four muted colours (bible/models.py Highlight.Color). No meaning is imposed. */
export type HighlightColor = 'yellow' | 'green' | 'blue' | 'pink';

/** A highlighted verse (bible/serializers.py HighlightSerializer). One per verse. */
export interface Highlight {
  id: string;
  verse: string;
  color: HighlightColor;
  verse_detail?: {
    id: string;
    number: number;
    text: string;
    reference: string;
    translation_code: string | null;
  } | null;
  created_at?: string;
  updated_at?: string;
}

/** A saved verse or chapter (bible/serializers.py BookmarkSerializer). */
export interface Bookmark {
  id: string;
  verse: string | null;
  chapter: string | null;
  verse_detail: {
    id: string;
    number: number;
    text: string;
    reference: string;
    translation_code: string | null;
  } | null;
  /** "John 3:16", or "John 3" for a whole chapter. */
  target_reference: string;
  created_at: string;
}

/**
 * `GET /bible/search/` — one field, two answers. A `reference` result is a
 * passage to open; a `keyword` result is a list of hits grouped by book.
 */
export interface ScriptureSearch {
  query: string;
  kind: 'reference' | 'keyword';
  reference?: string;
  /** OSIS code, on a reference result. */
  book?: string;
  chapter?: number;
  verses?: BibleVerse[];
  results?: { osis_code: string; name: string; testament: string; verses: BibleVerse[] }[];
  total?: number;
}

/** `GET /bible/share/` — the words the licence allows, ready to send. */
export interface VerseShare {
  reference: string;
  text: string;
  translation_code: string;
  attribution: string;
  share_text: string;
  copy_text: string;
}

// ─── DRF pagination envelope ───────────────────────────────────────────────

export interface Paginated<T> {
  count: number;
  next: string | null;
  previous: string | null;
  results: T[];
}

// ─── Profile (profiles/serializers.py TeenProfileSerializer) ───────────────

export interface TeenProfile {
  id: string;
  user: string;
  user_email: string;
  user_username: string;
  full_name: string;
  first_name: string;
  last_name: string;
  phone: string;

  date_of_birth: string | null;
  age: number | null;
  age_group: string | null;
  gender: string | null;
  bio: string | null;
  avatar: string | null;

  province: string | null;
  zone: string | null;
  area: string | null;
  parish: string | null;

  guardian_name: string | null;
  guardian_phone: string | null;
  guardian_email: string | null;
  guardian_relationship: string | null;
  department: string | null;

  emergency_contact_name: string | null;
  emergency_contact_phone: string | null;
  emergency_contact_relationship: string | null;

  medical_conditions: string | null;
  allergies: string | null;
  medications: string | null;
  dietary_restrictions: string | null;
  blood_group: string | null;

  devotionals_read_count: number;
  events_attended_count: number;
  streak_days: number;
  longest_streak: number;
  last_active_at: string | null;
}

/**
 * A saved item (profiles/serializers.py FavoriteSerializer).
 *
 * Generic by design: `content_type` names the domain ('devotional', 'event',
 * 'article') and `content_id` the row, so one table serves every "Saved" list.
 */
export interface Favorite {
  id: string;
  profile: string;
  content_type: string;
  content_id: string;
  created_at: string;
}

// ─── Event registration (events/serializers.py) ────────────────────────────

/**
 * One of the teen's own registrations, with its event
 * (`EventRegistrationDetailSerializer`). `registration_id` is the human code
 * printed on the ticket and encoded in its QR.
 */
/** A tribe at an event (`events/tribes.py`): its name, shown in its colour. */
export interface TribeBrief {
  id: string;
  name: string;
  /** '#RRGGBB' */
  colour: string;
  /** The colour to write on `colour`; absent from servers before it was sent. */
  ink?: string;
}

export interface EventRegistration {
  id: string;
  registration_id: string;
  /**
   * Their tribe at the event, from the moment they have one, confirmed or not.
   * Null before; absent from servers before tribes were added.
   */
  tribe?: TribeBrief | null;
  event: string;
  event_detail: EventListItem | null;
  attendee_name: string;
  /** pending · confirmed · cancelled · waitlisted · checked_in · attended · no_show */
  status: string;
  /** not_required · pending · paid · refunded · failed */
  payment_status: string;
  amount_due: string | null;
  amount_paid: string | null;
  payment_reference: string | null;
  /** The server's word on whether to offer Pay. Never worked out here. */
  can_pay: boolean;
  /** When an unpaid place is released, or null when no clock is running. */
  pay_by: string | null;
  /** Goes in the link a parent pays from. Null when there is nothing to pay. */
  pay_token: string | null;
  /** The whole link a parent pays from. Absent from servers before it was added. */
  pay_link?: string | null;
  checked_in_at: string | null;
  created_at: string;
  /** The coordinator's group this seat belongs to; null for a teen's own sign-up. */
  batch?: string | null;
  /** When a seat from a group was claimed on this account. */
  claimed_at?: string | null;
  /** not_needed · awaiting · approved · declined. Absent from older servers. */
  approval_status?: ApprovalStatus;
  /** From outside the region: no province here. */
  is_guest?: boolean;
  guest_church?: string;
  /**
   * Where they sleep, on an event with bedspaces (`_bed_payload`). Null when
   * the event has none, or has run out. `is_firm` is false while a paid event
   * is still owed for: the bed is held, not yet theirs.
   */
  bed?: { code: string; hostel: string; is_firm: boolean } | null;
}

/** `POST /payments/registrations/<id>/checkout/`: Squad's page for a ticket. */
export interface Checkout {
  reference: string;
  authorization_url: string;
  amount: string;
  pay_link: string;
}

/**
 * `GET /bible/lookup/` — resolve a reference to its verses.
 *
 * Takes either free text (`?q=jn 3:16`) or a structured address
 * (`?book=John&chapter=3`), and returns one shape either way. An unimported
 * passage yields an empty `verses` list rather than a 404 — the address is
 * valid even before the text lands.
 */
export interface ScriptureLookup {
  translation: BibleTranslation;
  book: string;
  book_name: string;
  chapter: number;
  start_verse: number | null;
  end_verse: number | null;
  /** The canonical rendering of the address; never format one locally. */
  reference: string;
  verses: BibleVerse[];
  /**
   * API.Bible's fair-use token (NLT, NKJV, The Message): the web app reports it
   * when it shows these verses (`data/fums.ts`). Null for every other source.
   */
  fums_token?: string | null;
}

/**
 * What `POST /events/events/{id}/register/` requires.
 *
 * Eleven fields are mandatory (`EventRegistrationCreateSerializer`), which is
 * why a bare `{}` returned 400 "field required". Most can be prefilled from the
 * teen's own profile, so the form asks them to confirm rather than to type.
 */
export interface EventRegistrationInput {
  attendee_name: string;
  attendee_email: string;
  attendee_phone: string;
  attendee_age: number;
  /** Left out for a guest: the server sets it. */
  attendee_province?: string;
  /** From another region or church. Needs `guest_church`. */
  is_guest?: boolean;
  guest_church?: string;
  attendee_parish: string;
  guardian_name: string;
  guardian_phone: string;
  guardian_email: string;
  guardian_relationship: string;

  // Optional, but worth carrying when the profile already knows them.
  attendee_gender?: string;
  attendee_date_of_birth?: string;
  attendee_zone?: string;
  attendee_area?: string;
  guardian_consent?: boolean;
  emergency_contact_name?: string;
  emergency_contact_phone?: string;
  emergency_contact_relationship?: string;
  medical_conditions?: string;
  allergies?: string;
  dietary_restrictions?: string;
  notes?: string;
}

/** The registration response has the same shape as a row of "mine". */
export type EventRegistrationDetail = EventRegistration;

/**
 * Reminder settings (notifications/serializers.py).
 *
 * The "rungs" are the habit-reminder ladder from
 * `docs/07-feature-specifications.md` #10: morning, afternoon, evening, final.
 * The server steps a teen down the ladder on its own and stops entirely once
 * the day's devotional is done — `active_rungs` and `last_stepped_down_at` are
 * read-only reports of that, never things the client sets.
 */
export interface NotificationPreferences {
  intensity: string;

  habit_reminders_enabled: boolean;
  event_notifications_enabled: boolean;
  announcements_enabled: boolean;
  system_notifications_enabled: boolean;

  morning_rung_enabled: boolean;
  afternoon_rung_enabled: boolean;
  evening_rung_enabled: boolean;
  final_rung_enabled: boolean;

  /** "07:00:00" */
  morning_at: string;
  afternoon_at: string;
  evening_at: string;
  final_at: string;

  quiet_hours_start: string | null;
  quiet_hours_end: string | null;
  timezone: string;

  readonly active_rungs: number;
  readonly last_stepped_down_at: string | null;
}

/**
 * `GET /identity/me/` — who the user is and what they may do.
 *
 * `permissions` is the authority for every capability check in the app.
 * 05-navigation.md is explicit that role-gated items are *invisible* to those
 * without the role, and that capability comes from permissions rather than a
 * role code — so nothing in the client branches on a role string.
 */
export interface Identity {
  id: string;
  username: string;
  email: string;
  first_name: string;
  last_name: string;
  is_superuser: boolean;
  permissions: string[];
  memberships: Membership[];
  role_assignments: RoleAssignment[];
}

/** Where a person holds a role (identity RoleAssignmentSerializer), trimmed. */
export interface RoleAssignment {
  id: string;
  node: string;
  node_detail: { id: string; name: string; node_type?: string } | null;
  role_detail?: { name?: string } | null;
  is_active: boolean;
}

/** Where a person belongs in the church tree (identity MembershipSerializer). */
export interface Membership {
  id: string;
  organization_node: string;
  organization_node_detail: ChurchNode | null;
  is_primary: boolean;
}

/** Permission codes, as registered in `identity/permissions_registry.py`. */
/** Where an application stands (`EventRegistration.Approval`). */
export type ApprovalStatus = 'not_needed' | 'awaiting' | 'approved' | 'declined';

// ─── The registration desk (events/desk_views.py) ─────────────────────────

/** The numbers at the top of the desk (`applications.totals`). */
export interface DeskTotals {
  total: number;
  /** Everyone coming, or applying to: pending, confirmed and arrived. */
  holding_a_place: number;
  applied: number;
  awaiting: number;
  approved: number;
  declined: number;
  confirmed: number;
  pending: number;
  waitlisted: number;
  cancelled: number;
  checked_in: number;
  paid: number;
  guests: number;
  male: number;
  female: number;
  groups: number;
}

export interface DeskEvent {
  id: string;
  title: string;
  event_type: string;
  start_datetime: string;
  end_datetime: string;
  venue: string;
  max_attendees: number | null;
  registration_status: string;
  applications_enabled: boolean;
  is_free: boolean;
  totals: DeskTotals;
}

export interface DeskEventDetail extends DeskEvent {
  by_province: { province: string; name: string; count: number; awaiting: number }[];
  can_approve: boolean;
  can_check_in: boolean;
  /** The registration department and the regional coordinator see everyone. */
  whole_event: boolean;
}

/** A row of `desk/registrations/` (`EventRegistrationListSerializer`). */
export interface DeskRegistration {
  id: string;
  registration_id: string;
  /** Their tribe, in its colour; null until they have one. */
  tribe?: TribeBrief | null;
  event: string;
  event_title: string;
  approval_status: ApprovalStatus;
  is_guest: boolean;
  guest_church: string;
  node_name: string | null;
  registration_type: string;
  attendee_name: string;
  attendee_email: string;
  attendee_phone: string;
  attendee_age: number | null;
  attendee_province: string;
  attendee_parish: string;
  attendee_gender: string;
  guardian_phone: string;
  status: string;
  payment_status: string;
  batch_reference: string | null;
  created_at: string;
  amount_due?: string | null;
  checked_in_at?: string | null;
  /** Whether the caller may confirm or decline it now. */
  can_decide: boolean;
  /** Still owes for a paid event: the desk can record money paid at the venue. */
  can_take_cash: boolean;
  /** Confirmed and paid, not yet in: the desk can let them in. A separate step. */
  can_check_in: boolean;
  /** A coordinator's group seat: what the whole group still owes, or null. */
  group_balance?: string | null;
  /** The registration department may take the group's money in cash, for every seat at once. */
  can_take_group_cash?: boolean;
}

/** Which people the desk list shows. */
export type DeskFilter =
  | 'awaiting' | 'coming' | 'confirmed' | 'owing' | 'checked_in' | 'guests' | 'applied' | 'declined' | '';

export const PERM = {
  contentView: 'content.view',
  contentManage: 'content.manage',
  contentPublish: 'content.publish',
  eventsView: 'events.view',
  eventsManage: 'events.manage',
  eventsCheckin: 'events.checkin',
  profilesView: 'profiles.view',
  paymentsReconcile: 'payments.reconcile',
  membershipsView: 'memberships.view',
  membershipsManage: 'memberships.manage',
  usersManage: 'users.manage',
  rolesView: 'roles.view',
  rolesAssign: 'roles.assign',
  registrationsView: 'registrations.view',
  registrationsApprove: 'registrations.approve',
} as const;

// ─── People, for leaders (identity/serializers.py, users/serializers.py) ───

/** Every level of the tree, where `ChurchLevel` is only the ones a teen picks. */
export type NodeType = 'national' | ChurchLevel | 'department';

export interface NodeRef {
  id: string;
  name: string;
  node_type: NodeType;
}

/** `UserRefSerializer`: enough to name someone in a list. */
export interface PersonRef {
  id: string;
  username: string;
  display_name: string;
  email: string;
  is_active: boolean;
}

/** `MembershipSerializer`: where someone belongs. Belonging, not authority. */
export interface PersonMembership {
  id: string;
  user: string;
  user_detail: PersonRef | null;
  organization_node: string;
  organization_node_detail: NodeRef | null;
  is_primary: boolean;
  is_active: boolean;
  joined_at: string;
  /** Said "I teach" at sign-up and nobody has answered yet; null otherwise. */
  asked_to_teach_at?: string | null;
}

/** `RoleSerializer`. What a role may do, and where it may be held. */
export interface LeaderRole {
  id: string;
  code: string;
  label: string;
  description: string;
  allowed_node_types: NodeType[];
  permissions: string[];
  is_active: boolean;
}

/** `RoleAssignmentSerializer`: a role someone holds, and where. */
export interface PersonRole {
  id: string;
  user: string;
  role: string;
  role_detail: LeaderRole | null;
  node: string;
  node_detail: NodeRef | null;
  is_active: boolean;
  start_date: string;
}

/** `UserSerializer`, the fields a leader may read and correct. */
export interface PersonAccount {
  id: string;
  username: string;
  email: string;
  first_name: string;
  last_name: string;
  phone: string | null;
  gender: string | null;
  is_active: boolean;
}

/** `/hierarchy/nodes/`: the caller's part of the tree and the way up to it. */
export interface TreeNode {
  id: string;
  name: string;
  node_type: NodeType;
  path: string;
  depth: number;
  is_active?: boolean;
  /** Inside the caller's authority, rather than an ancestor shown for context. */
  selectable: boolean;
  parent_id: string | null;
}

// ─── Library (content/serializers.py, media/serializers.py) ────────────────

export interface ArticleListItem {
  id: string;
  title: string;
  slug: string;
  excerpt: string | null;
  /** faith · relationships · education · health · lifestyle · testimonies · news */
  category: string;
  author_name: string | null;
  cover_image: string | null;
  read_time_minutes: number | null;
  is_featured: boolean;
  published_at: string | null;
}

export interface ArticleDetail extends ArticleListItem {
  content: string;
  author_bio: string | null;
}

/** One podcast or video episode (MediaEpisodeListSerializer). */
export interface MediaEpisode {
  id: string;
  series: string | null;
  series_title: string;
  episode_number: number | null;
  title: string;
  description: string | null;
  thumbnail: string | null;
  /** audio · video · both */
  media_type: string;
  has_audio: boolean;
  has_video: boolean;
  audio_url: string | null;
  audio_file: string | null;
  video_url: string | null;
  video_file: string | null;
  duration_seconds: number | null;
  published_at: string | null;
  is_featured: boolean;
}

// ─── Progress calendar (progress/views.py CalendarView) ────────────────────

export interface ProgressCalendar {
  /** "2026-10" */
  month: string;
  /** ISO dates the teen did something on, oldest first. */
  active_days: string[];
}

// ─── Teacher tools (content, identity/class_views.py, events/checkin.py) ───

/**
 * A weekly teaching manual (content/serializers.py ManualDetailSerializer).
 *
 * The four teacher fields only arrive for someone holding `content.view`; for
 * anyone else the server leaves them out, so they are optional here.
 */
export interface ManualDetail {
  id: string;
  series_detail: { id: string; title: string } | null;
  week_number: number;
  week_start_date: string;
  week_end_date: string;
  title: string;
  theme: string;
  memory_verse: string;
  memory_verse_text: string;
  /** JSON lists: usually strings, sometimes small objects. See `data/lesson.ts`. */
  lesson_objectives: unknown[];
  lesson_content: string;
  key_takeaways: unknown[];
  discussion_questions: unknown[];
  practical_application: string;
  activity_suggestions: unknown[];
  opening_prayer_points: unknown[];
  closing_prayer: string;

  has_teacher_edition?: boolean;
  teacher_notes?: string;
  teacher_resources?: unknown[];
  discussion_guide?: string;
}

/** One teen in a leader's class (identity/class_views.py). */
export interface ClassMember {
  id: string;
  name: string;
  age: number | null;
  photo: string | null;
  parish: string;
  /** Monday first. A day still to come is simply false. */
  week: boolean[];
  days_this_week: number;
  read_today: boolean;
  /** ISO date of the last day they read anything, or null. */
  last_read_on: string | null;
}

export interface ClassRoster {
  today: string;
  week_start: string;
  /** Everyone in the class; `members` is capped at 300. */
  total: number;
  read_today: number;
  members: ClassMember[];
}

export interface ClassMemberDetail extends ClassMember {
  today: string;
  guardian_name: string;
  guardian_phone: string;
  guardian_relationship: string;
}

/** An event that is on today and that this person may check people in to. */
export interface CheckInEvent {
  id: string;
  title: string;
  start_datetime: string;
  end_datetime: string;
  venue: string;
  city: string;
  is_free: boolean;
  max_attendees: number | null;
  registered: number;
  checked_in: number;
}

export interface CheckInAttendee {
  registration_id: string;
  name: string;
  parish: string;
  photo: string | null;
  status: string;
  payment_status: string;
}

export type CheckInOutcome =
  | 'checked_in'
  | 'already_checked_in'
  | 'not_found'
  | 'wrong_event'
  | 'not_paid'
  | 'not_approved'
  | 'cancelled'
  | 'waitlisted';

/**
 * What a scan turned out to be (events/checkin.py `scan`).
 *
 * Always a 200: a cancelled ticket is an answer for the volunteer, not a
 * failed request. Only the fields that belong to the outcome are present.
 */
export interface CheckInResult {
  outcome: CheckInOutcome;
  attendee: CheckInAttendee | null;
  counts: { registered: number; checked_in: number };
  checked_in_at?: string | null;
  checked_in_by?: string;
  other_event?: { title: string; start_datetime: string };
  cancelled_at?: string | null;
  refunded?: boolean;
  amount_due?: string | null;
}

// ─── Groups and receipts (events/serializers.py, payments/serializers.py) ──

export type BatchStatus = 'awaiting_payment' | 'under_review' | 'part_paid' | 'paid' | 'cancelled';
export type ReceiptStatus = 'submitted' | 'verified' | 'rejected';

/** A transfer receipt someone sent (`PaymentReceiptSerializer`), trimmed. */
export interface Receipt {
  id: string;
  batch: string | null;
  registration: string | null;
  submitted_by_name: string;
  amount_claimed: string;
  paid_on: string;
  payer_name: string;
  bank_reference: string;
  file_name: string;
  status: ReceiptStatus;
  amount_verified: string | null;
  review_note: string;
  created_at: string;
}

/** A coordinator's group (`RegistrationBatchSerializer`). */
export interface BatchRow {
  id: string;
  reference: string;
  event: string;
  event_title: string;
  event_start: string;
  payment_method: 'online' | 'manual';
  node: string;
  node_detail: { id: string; name: string; node_type: string } | null;
  created_by_name: string;
  contact_email: string;
  contact_phone: string;
  male_count: number;
  female_count: number;
  headcount: number;
  unit_price: string;
  amount_due: string;
  amount_paid: string;
  balance: string;
  status: BatchStatus;
  receipts_waiting: number;
  paid_at: string | null;
  created_at: string;
}

/** One place in a group (`BatchSeatSerializer`). */
export interface Seat {
  id: string;
  registration_id: string;
  /** Only sent to the group's coordinators: it is what proves a seat is yours. */
  claim_code?: string;
  attendee_gender: string;
  attendee_name: string;
  attendee_phone?: string;
  /** A child's seat, named by the coordinator and never claimed: age and who to call. */
  attendee_age?: number | null;
  guardian_name?: string;
  guardian_phone?: string;
  status: string;
  payment_status: string;
  claimed: boolean;
  claimed_at: string | null;
}

/** `RegistrationBatchDetailSerializer`. */
export interface BatchDetail extends BatchRow {
  notes: string;
  seats: Seat[];
  receipts: Receipt[];
  bank_details: {
    bank_name: string;
    account_number: string;
    account_name: string;
    instructions: string;
  } | null;
  can_pay_online: boolean;
  can_send_receipt: boolean;
  /** The group's coordinators: ticket numbers to share, with codes where a seat has one. */
  can_share_tickets?: boolean;
}

/** `POST /events/batches/quote/`. */
export interface BatchQuote {
  headcount: number;
  unit_price: string;
  amount_due: string;
  group_discount_applied: boolean;
  regular_price: string;
}

export interface BatchInput {
  event: string;
  node: string;
  male_count: number;
  female_count: number;
  contact_email: string;
  contact_phone: string;
  consent_attested: boolean;
}

/** What `POST /payments/receipts/` takes, beside the file. */
export interface ReceiptInput {
  registration?: string;
  batch?: string;
  amount: string;
  paid_on: string;
  payer_name: string;
  bank_reference: string;
  file: { uri: string; mimeType?: string; fileName?: string };
}

/** What a coming card says at the top (`events/coming_card.py` PHRASES). */
export type ComingCardPhrase = 'attending' | 'coming' | 'there';
/** A poster like a programme flier, or the plain colour-block card. */
export type ComingCardDesign = 'badge' | 'poster' | 'classic';
/** The card's background, one of the app's colour-block colours. */
export type ComingCardTheme = 'red' | 'green' | 'amber' | 'violet' | 'pink' | 'sky';
/** Full screen for a status or story (9:16), or 4:5 for a feed post. */
export type ComingCardShape = 'story' | 'post';
/** Whose face goes on it: the teen's own photo, one chosen for the card, or their initial. */
export type ComingCardPhotoSource = 'profile' | 'upload' | 'none';

/** An "I'm coming" card, drawn by the server for one of the teen's registrations. */
export interface ComingCard {
  /** The card as a `data:image/jpeg;base64,…` URL. */
  image: string;
  filename: string;
  /** The words to post with it, ending with the event's link. */
  share_text: string;
  share_url: string;
  /** False when the profile photo was asked for but there is none: the card shows an initial. */
  used_photo: boolean;
}

export interface ComingCardInput {
  registration: string;
  design: ComingCardDesign;
  phrase: ComingCardPhrase;
  theme: ComingCardTheme;
  shape: ComingCardShape;
  photo_source: ComingCardPhotoSource;
  /** Only with `photo_source: 'upload'`. */
  photo?: { uri: string; mimeType?: string; fileName?: string; file?: Blob };
}
