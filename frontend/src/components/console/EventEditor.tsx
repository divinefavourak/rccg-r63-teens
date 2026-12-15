/**
 * Create or edit an event.
 *
 * Only six fields are genuinely required by the model — title, event_type,
 * description, start_datetime, end_datetime, venue. Everything else is
 * `blank=True`, `null=True` or has a default, so the form asks for those six up
 * front and folds the rest into optional sections. A form that demands
 * twenty-odd fields for a Saturday youth service is a form nobody fills in.
 *
 * `scope_node` defaults to the Console's current scope. That is the field that
 * decides who can see and manage the event afterwards (`events/scoping.py`), so
 * leaving it unset would create an event visible everywhere — almost never what
 * was meant.
 */
import { useState } from 'react';
import api from '../../api/axios';
import { Btn, Modal } from './primitives';
import { MarkdownField } from './MarkdownField';
import { useConsoleAuth } from '../../context/ConsoleAuthContext';

/** `Event.EventType` choices. */
// `Event.EventType` in events/models.py. The backend refuses anything else,
// so this list is that list and nothing more.
const EVENT_TYPES = [
  ['service', 'Service'],
  ['hangout', 'Hangout'],
  ['campout', 'Camp out'],
  ['conference', 'Conference'],
  ['retreat', 'Retreat'],
  ['workshop', 'Workshop'],
  ['outreach', 'Outreach'],
  ['concert', 'Concert'],
  ['webinar', 'Webinar'],
  ['other', 'Other'],
] as const;

/** What each field is called on the form, for an error that names it. */
const FIELD_NAMES: Record<string, string> = {
  event_type: 'Type',
  description: 'Description',
  short_description: 'Short description',
  theme: 'Theme',
  start_datetime: 'Starts',
  end_datetime: 'Ends',
  venue: 'Venue',
  address: 'Address',
  city: 'City',
  state: 'State',
  price: 'Price',
  max_attendees: 'Capacity',
  registration_status: 'Registration',
  status: 'Status',
  scope_node: 'Scope',
  cover_image: 'Cover image',
  slug: 'Title',
  payment_method: 'How people pay',
  bank_name: 'Bank',
  bank_account_number: 'Account number',
  bank_account_name: 'Account name',
  payment_instructions: 'Payment instructions',
  group_discount_threshold: 'Group size for the group price',
  group_discount_price: 'Group price',
};

export interface EventDraft {
  id?: string;
  title?: string;
  event_type?: string;
  description?: string;
  short_description?: string;
  theme?: string;
  start_datetime?: string;
  end_datetime?: string;
  venue?: string;
  address?: string;
  city?: string;
  state?: string;
  is_free?: boolean;
  bedspaces_enabled?: boolean;
  price?: string | number | null;
  max_attendees?: number | null;
  registration_status?: string;
  status?: string;
  /** `online` is the gateway; `manual` a transfer to the account below. */
  payment_method?: 'online' | 'manual';
  bank_name?: string;
  bank_account_number?: string;
  bank_account_name?: string;
  payment_instructions?: string;
  group_registration_enabled?: boolean;
  group_registration_only?: boolean;
  applications_enabled?: boolean;
  group_discount_threshold?: number | null;
  group_discount_price?: string | number | null;
}

/** `<input type="datetime-local">` wants `YYYY-MM-DDTHH:mm`, ISO gives more. */
const toLocalInput = (iso?: string) => (iso ? iso.slice(0, 16) : '');

type WhoRegisters = 'teens' | 'both' | 'coordinators';

const WHO_REGISTERS: { value: WhoRegisters; label: string; hint: string }[] = [
  {
    value: 'both',
    label: 'Teens or their coordinator',
    hint: 'Teens register themselves, or a coordinator registers a group and hands out codes.',
  },
  {
    value: 'coordinators',
    label: 'Coordinators only',
    hint: 'Coordinators register and pay for their group. Teens can’t register; they claim their ticket with a code.',
  },
  {
    value: 'teens',
    label: 'Teens only',
    hint: 'Each teen registers in the app. No group registration.',
  },
];

const Field = ({
  label,
  hint,
  children,
  required,
}: {
  label: string;
  hint?: string;
  children: React.ReactNode;
  required?: boolean;
}) => (
  <label className="block">
    <span className="block text-[12px] font-medium uppercase leading-4 tracking-[0.06em] text-console-muted">
      {label}
      {required && <span className="ml-0.5 text-console-danger">*</span>}
    </span>
    {children}
    {hint && (
      <span className="mt-0.5 block text-[12px] leading-4 text-console-subtle">
        {hint}
      </span>
    )}
  </label>
);

const inputCls =
  'mt-1 w-full rounded-console-md border-2 border-transparent bg-console-tinted px-3.5 py-2.5 text-[16px] leading-6 text-console-text outline-none transition-colors focus:border-console-text';

export const EventEditor = ({
  event,
  onClose,
  onSaved,
}: {
  event?: EventDraft;
  onClose: () => void;
  onSaved: () => void;
}) => {
  const { scopeNode } = useConsoleAuth();
  const editing = Boolean(event?.id);

  const [form, setForm] = useState<EventDraft>({
    title: event?.title ?? '',
    event_type: event?.event_type ?? 'service',
    description: event?.description ?? '',
    short_description: event?.short_description ?? '',
    theme: event?.theme ?? '',
    start_datetime: toLocalInput(event?.start_datetime),
    end_datetime: toLocalInput(event?.end_datetime),
    venue: event?.venue ?? '',
    address: event?.address ?? '',
    city: event?.city ?? '',
    state: event?.state ?? '',
    is_free: event?.is_free ?? true,
    bedspaces_enabled: event?.bedspaces_enabled ?? false,
    price: event?.price ?? '',
    max_attendees: event?.max_attendees ?? null,
    registration_status: event?.registration_status ?? 'open',
    status: event?.status ?? 'draft',
    payment_method: event?.payment_method ?? 'online',
    bank_name: event?.bank_name ?? '',
    bank_account_number: event?.bank_account_number ?? '',
    bank_account_name: event?.bank_account_name ?? '',
    payment_instructions: event?.payment_instructions ?? '',
    group_registration_enabled: event?.group_registration_enabled ?? true,
    group_registration_only: event?.group_registration_only ?? false,
    applications_enabled: event?.applications_enabled ?? false,
    group_discount_threshold: event?.group_discount_threshold ?? null,
    group_discount_price: event?.group_discount_price ?? '',
  });
  const [showMore, setShowMore] = useState(false);
  /*
    Optional cover image. The model field was required until now, which is why
    creating an event from here failed with "No file was submitted." — it is
    optional on both sides, and events are the one surface where real ministry
    photography belongs (docs/09-design-principles.md).
  */
  const [coverImage, setCoverImage] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [errors, setErrors] = useState<Record<string, string>>({});

  const set = <K extends keyof EventDraft>(key: K, value: EventDraft[K]) =>
    setForm((f) => ({ ...f, [key]: value }));

  const required = ['title', 'description', 'start_datetime', 'end_datetime', 'venue'] as const;
  const missing = required.filter((k) => !String(form[k] ?? '').trim());
  const endsBeforeStart =
    form.start_datetime && form.end_datetime
      ? form.end_datetime < form.start_datetime
      : false;
  // A transfer needs somewhere to transfer to. The server says the same.
  const manual = !form.is_free && form.payment_method === 'manual';
  const whoRegisters: WhoRegisters = form.group_registration_only
    ? 'coordinators'
    : form.group_registration_enabled
      ? 'both'
      : 'teens';
  const bankMissing =
    manual &&
    !(form.bank_name?.trim() && form.bank_account_number?.trim() && form.bank_account_name?.trim());
  const ready = missing.length === 0 && !endsBeforeStart && !bankMissing;

  const save = async () => {
    setBusy(true);
    setErrors({});
    try {
      const payload: Record<string, unknown> = {
        ...form,
        // datetime-local has no timezone; the backend stores in Africa/Lagos
        // terms, so send it as-is rather than converting to UTC and shifting
        // every event by an hour.
        start_datetime: form.start_datetime,
        end_datetime: form.end_datetime,
        // A free event with a price is contradictory; the model allows both, so
        // the form resolves it rather than storing something incoherent.
        price: form.is_free ? null : form.price || null,
        max_attendees: form.max_attendees || null,
        // Both or neither: the server refuses one without the other.
        group_discount_threshold: form.group_discount_threshold || null,
        group_discount_price: form.group_discount_threshold
          ? form.group_discount_price || null
          : null,
        scope_node: scopeNode?.id ?? null,
      };

      // Only switch to multipart when there is actually a file. A JSON body is
      // simpler for the common case, and DRF's ImageField rejects the empty
      // string a multipart form would otherwise send for "no image".
      let body: unknown = payload;
      let config: { headers?: Record<string, string> } = {};
      if (coverImage) {
        const fd = new FormData();
        for (const [k, v] of Object.entries(payload)) {
          if (v === null || v === undefined) continue;
          fd.append(k, String(v));
        }
        fd.append('cover_image', coverImage);
        body = fd;
        config = { headers: { 'Content-Type': 'multipart/form-data' } };
      }

      if (editing) await api.patch(`/events/events/${event!.id}/`, body, config);
      else await api.post('/events/events/', body, config);

      onSaved();
    } catch (err: unknown) {
      const data = (err as { response?: { data?: Record<string, unknown> } })
        ?.response?.data;
      // DRF returns {field: [messages]} — surface them next to their fields
      // instead of collapsing everything into one banner.
      const mapped: Record<string, string> = {};
      if (data && typeof data === 'object') {
        for (const [k, v] of Object.entries(data)) {
          mapped[k] = Array.isArray(v) ? String(v[0]) : String(v);
        }
      }
      // Kept in the console too, so a refusal can be read back afterwards.
      console.error('The server refused this event:', data ?? err);
      // The server's own words, with what was sent. An earlier version of this
      // replaced the reason with a guess, which hid the one fact needed.
      if (mapped.scope_node) {
        mapped.scope_node = `${mapped.scope_node} (sent ${scopeNode?.name ?? 'no scope'}, id ${scopeNode?.id ?? 'none'})`;
      }
      setErrors(
        Object.keys(mapped).length
          ? mapped
          : { __all__: "We couldn't reach the server. Check your connection and try again." },
      );
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal
      title={editing ? `Edit ${event?.title}` : 'New event'}
      subtitle={
        scopeNode
          ? `Scoped to ${scopeNode.name} — everyone at or below it will see this.`
          : undefined
      }
      onClose={onClose}
      width={620}
      footer={
        <>
          <Btn variant="ghost" onClick={onClose}>
            Cancel
          </Btn>
          <Btn variant="primary" disabled={!ready || busy} onClick={save}>
            {busy ? 'Saving…' : editing ? 'Save changes' : 'Create event'}
          </Btn>
        </>
      }
    >
      {/* Every refusal the server sent, by the field's name on this form.
          Only the title's is repeated beside its field. */}
      {Object.keys(errors).length > 0 && (
        <div
          role="alert"
          className="mb-3 rounded-console-lg bg-console-danger-bg px-3.5 py-3 text-[14px] leading-5 text-console-text"
        >
          <p className="font-semibold">This event wasn't saved.</p>
          <ul className="mt-1 list-disc pl-5">
            {Object.entries(errors).map(([field, message]) => (
              <li key={field}>
                {field === '__all__' || field === 'detail' || field === 'non_field_errors'
                  ? message
                  : `${FIELD_NAMES[field] ?? field.replace(/_/g, ' ')}: ${message}`}
              </li>
            ))}
          </ul>
        </div>
      )}

      <div className="space-y-3">
        <Field label="Title" required>
          <input
            autoFocus
            value={form.title}
            onChange={(e) => set('title', e.target.value)}
            className={inputCls}
            placeholder="Teens Camp 2026"
          />
          {errors.title && (
            <span className="mt-0.5 block text-[12px] text-console-danger">
              {errors.title}
            </span>
          )}
        </Field>

        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Type" required>
            <select
              value={form.event_type}
              onChange={(e) => set('event_type', e.target.value)}
              className={inputCls}
            >
              {EVENT_TYPES.map(([v, l]) => (
                <option key={v} value={v}>
                  {l}
                </option>
              ))}
            </select>
          </Field>

          <Field label="Venue" required>
            <input
              value={form.venue}
              onChange={(e) => set('venue', e.target.value)}
              className={inputCls}
              placeholder="Redemption Camp"
            />
          </Field>
        </div>

        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Starts" required>
            <input
              type="datetime-local"
              value={form.start_datetime}
              onChange={(e) => set('start_datetime', e.target.value)}
              className={inputCls}
            />
          </Field>
          <Field label="Ends" required>
            <input
              type="datetime-local"
              value={form.end_datetime}
              onChange={(e) => set('end_datetime', e.target.value)}
              className={inputCls}
            />
            {endsBeforeStart && (
              <span className="mt-0.5 block text-[12px] text-console-danger">
                The end has to come after the start.
              </span>
            )}
          </Field>
        </div>

        {/* Not a <Field>: that is a <label>, which would pass a click in the
            preview on to the Bold button. */}
        <div>
          <label
            htmlFor="event-description"
            className="block text-[12px] font-medium uppercase leading-4 tracking-[0.06em] text-console-muted"
          >
            Description<span className="ml-0.5 text-console-danger">*</span>
          </label>
          <MarkdownField
            id="event-description"
            rows={6}
            value={form.description ?? ''}
            onChange={(next) => set('description', next)}
            className={inputCls}
            placeholder="What is this, who is it for, and why should a teen come?"
          />
          <span className="mt-0.5 block text-[12px] leading-4 text-console-subtle">
            What is this, who is it for, and why should a teen come? Teens see it
            formatted in the app, and the first lines go under the flier when the
            event is shared.
          </span>
        </div>

        {/* Off unless the organiser turns it on. The hostels themselves are
            set up from the event's Registrations screen once it is saved. */}
        <div className="rounded-console-md border border-console-border p-3">
          <label className="flex items-center gap-2 text-[14px] text-console-body">
            <input
              type="checkbox"
              checked={Boolean(form.bedspaces_enabled)}
              onChange={(e) => set('bedspaces_enabled', e.target.checked)}
            />
            People sleep over, and need a bedspace
          </label>
          {form.bedspaces_enabled && (
            <p className="mt-1 text-[12px] font-medium leading-4 text-console-muted">
              Beds are given out automatically as people register. Add the
              hostels under Registrations after you save. Running out of beds
              does not close registration.
            </p>
          )}
        </div>

        <div className="rounded-console-md border border-console-border p-3">
          <label className="flex items-center gap-2 text-[14px] text-console-body">
            <input
              type="checkbox"
              checked={form.is_free}
              onChange={(e) => set('is_free', e.target.checked)}
            />
            This event is free
          </label>
          {!form.is_free && (
            <div className="mt-2 space-y-3">
              <Field label="Price (₦)">
                <input
                  type="number"
                  min="0"
                  step="0.01"
                  value={String(form.price ?? '')}
                  onChange={(e) => set('price', e.target.value)}
                  className={inputCls}
                />
              </Field>

              <fieldset>
                <legend className="block text-[12px] font-medium uppercase leading-4 tracking-[0.06em] text-console-muted">
                  How people pay
                </legend>
                <div className="mt-1 grid gap-2 sm:grid-cols-2">
                  {(
                    [
                      ['online', 'Online', 'Card, transfer or USSD through the payment gateway. Confirmed automatically.'],
                      ['manual', 'Bank transfer', 'To your account. People upload the receipt and someone checks it.'],
                    ] as const
                  ).map(([value, label, hint]) => (
                    <label
                      key={value}
                      className={`flex cursor-pointer gap-2 rounded-console-md border-2 p-3 ${form.payment_method === value ? 'border-console-text' : 'border-console-border'}`}
                    >
                      <input
                        type="radio"
                        name="payment_method"
                        className="mt-1"
                        checked={form.payment_method === value}
                        onChange={() => set('payment_method', value)}
                      />
                      <span>
                        <span className="block text-[14px] font-semibold text-console-text">{label}</span>
                        <span className="block text-[12px] leading-4 text-console-muted">{hint}</span>
                      </span>
                    </label>
                  ))}
                </div>
              </fieldset>

              {manual && (
                <div className="space-y-3 rounded-console-md border border-console-border p-3">
                  <div className="grid gap-3 sm:grid-cols-2">
                    <Field label="Bank" required>
                      <input
                        value={form.bank_name}
                        onChange={(e) => set('bank_name', e.target.value)}
                        className={inputCls}
                        placeholder="Zenith Bank"
                      />
                    </Field>
                    <Field label="Account number" required>
                      <input
                        inputMode="numeric"
                        value={form.bank_account_number}
                        onChange={(e) =>
                          set('bank_account_number', e.target.value.replace(/\D/g, ''))
                        }
                        className={inputCls}
                        maxLength={20}
                        placeholder="0123456789"
                      />
                    </Field>
                  </div>
                  <Field label="Account name" required>
                    <input
                      value={form.bank_account_name}
                      onChange={(e) => set('bank_account_name', e.target.value)}
                      className={inputCls}
                    />
                  </Field>
                  <Field
                    label="Payment instructions"
                    hint="Optional. For example: use your group reference as the narration."
                  >
                    <textarea
                      rows={2}
                      value={form.payment_instructions}
                      onChange={(e) => set('payment_instructions', e.target.value)}
                      className={inputCls}
                    />
                  </Field>
                </div>
              )}
            </div>
          )}
        </div>

        {/* Who registers, as one choice: two switches underneath
            (`group_registration_enabled`, `group_registration_only`), but three
            ways an event can run, and the third must not hide behind the second. */}
        <fieldset className="rounded-console-md border border-console-border p-3">
          <legend className="px-1 text-[12px] font-medium uppercase leading-4 tracking-[0.06em] text-console-muted">
            Who registers
          </legend>
          <div className="grid gap-2 sm:grid-cols-3">
            {WHO_REGISTERS.map(({ value, label, hint }) => (
              <label
                key={value}
                className={`flex cursor-pointer gap-2 rounded-console-md border-2 p-3 ${whoRegisters === value ? 'border-console-text' : 'border-console-border'}`}
              >
                <input
                  type="radio"
                  name="who_registers"
                  className="mt-1"
                  checked={whoRegisters === value}
                  onChange={() => {
                    set('group_registration_enabled', value !== 'teens');
                    set('group_registration_only', value === 'coordinators');
                  }}
                />
                <span>
                  <span className="block text-[14px] font-semibold text-console-text">{label}</span>
                  <span className="block text-[12px] leading-4 text-console-muted">{hint}</span>
                </span>
              </label>
            ))}
          </div>
          {/* Applications: anyone applies in the app, and the coordinator for
              their province, or the registration department for a guest,
              confirms them (`events/applications.py`). Works with any of the
              three above, and lets people in even when only coordinators
              register groups. */}
          <label className="mt-3 flex cursor-pointer gap-2 rounded-console-md border border-console-border p-3">
            <input
              type="checkbox"
              className="mt-1"
              checked={!!form.applications_enabled}
              onChange={(e) => set('applications_enabled', e.target.checked)}
            />
            <span>
              <span className="block text-[14px] font-semibold text-console-text">
                People can apply themselves
              </span>
              <span className="block text-[12px] leading-4 text-console-muted">
                Anyone applies in the app, guests from other regions too. Their province coordinator
                confirms them, or the registration department for a guest. An application holds a
                place, and is paid for once it is confirmed.
              </span>
            </span>
          </label>
          {form.group_registration_enabled && !form.is_free && (
            <div className="mt-3 grid gap-3 sm:grid-cols-2">
              <Field label="Group price from" hint="People in a group. Optional.">
                <input
                  type="number"
                  min="2"
                  value={form.group_discount_threshold ?? ''}
                  onChange={(e) =>
                    set(
                      'group_discount_threshold',
                      e.target.value ? Number(e.target.value) : null,
                    )
                  }
                  className={inputCls}
                />
              </Field>
              <Field label="Group price per person (₦)">
                <input
                  type="number"
                  min="0"
                  step="0.01"
                  disabled={!form.group_discount_threshold}
                  value={String(form.group_discount_price ?? '')}
                  onChange={(e) => set('group_discount_price', e.target.value)}
                  className={inputCls}
                />
              </Field>
            </div>
          )}
        </fieldset>

        <button
          type="button"
          onClick={() => setShowMore((v) => !v)}
          className="text-[12px] font-medium text-console-action hover:underline"
        >
          {showMore ? 'Fewer options' : 'More options'}
        </button>

        {showMore && (
          <div className="space-y-3 rounded-console-md bg-console-tinted p-3">
            <Field
              label="Cover image"
              hint={
                coverImage
                  ? `${coverImage.name} — shown on the event card and the share preview.`
                  : 'Optional. Shown on the event card and the share preview.'
              }
            >
              <input
                type="file"
                accept="image/*"
                onChange={(e) => setCoverImage(e.target.files?.[0] ?? null)}
                className="mt-1 block w-full text-[12px] text-console-body file:mr-3 file:rounded-console-sm file:border-0 file:bg-console-action-light file:px-3 file:py-1.5 file:text-[12px] file:font-medium file:text-console-action"
              />
            </Field>

            <Field
              label="Theme"
              hint="For example “Transfiguration”. Printed in gold on the “I will be attending” posters teens share. Leave it empty to show the title."
            >
              <input
                value={form.theme}
                onChange={(e) => set('theme', e.target.value)}
                className={inputCls}
                maxLength={120}
              />
            </Field>

            <Field label="Short description" hint="One line, used in listings.">
              <input
                value={form.short_description}
                onChange={(e) => set('short_description', e.target.value)}
                className={inputCls}
                maxLength={500}
              />
            </Field>

            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="City">
                <input
                  value={form.city}
                  onChange={(e) => set('city', e.target.value)}
                  className={inputCls}
                />
              </Field>
              <Field label="State">
                <input
                  value={form.state}
                  onChange={(e) => set('state', e.target.value)}
                  className={inputCls}
                />
              </Field>
            </div>

            <Field label="Address">
              <textarea
                rows={2}
                value={form.address}
                onChange={(e) => set('address', e.target.value)}
                className={inputCls}
              />
            </Field>

            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="Capacity" hint="Leave blank for no limit.">
                <input
                  type="number"
                  min="1"
                  value={form.max_attendees ?? ''}
                  onChange={(e) =>
                    set(
                      'max_attendees',
                      e.target.value ? Number(e.target.value) : null,
                    )
                  }
                  className={inputCls}
                />
              </Field>
              <Field label="Registration">
                <select
                  value={form.registration_status}
                  onChange={(e) => set('registration_status', e.target.value)}
                  className={inputCls}
                >
                  <option value="not_open">Not open yet</option>
                  <option value="open">Open</option>
                  <option value="closed">Closed</option>
                  <option value="full">Full</option>
                </select>
              </Field>
            </div>

            <Field
              label="Status"
              hint="Draft is only visible to staff. Published is live to teens."
            >
              <select
                value={form.status}
                onChange={(e) => set('status', e.target.value)}
                className={inputCls}
              >
                <option value="draft">Draft</option>
                <option value="published">Published</option>
                <option value="archived">Archived</option>
              </select>
            </Field>
          </div>
        )}

        {missing.length > 0 && (
          <p className="text-[12px] text-console-subtle">
            Still needed: {missing.join(', ').replace(/_/g, ' ')}.
          </p>
        )}
        {bankMissing && (
          <p className="text-[12px] text-console-subtle">
            Still needed: the bank, account number and account name people transfer to.
          </p>
        )}
      </div>
    </Modal>
  );
};

export default EventEditor;
