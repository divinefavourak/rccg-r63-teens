/**
 * What goes on during an event: its timetable, the Bible study outlines and
 * the updates sent to everyone there (`events/programme.py`).
 *
 * An outline belongs to something on the timetable, and there is one for the
 * children and one for the teens. Publishing it puts it in the app at once.
 * The teacher's notes go to teachers only; the server leaves them out of what
 * a teen's phone is sent.
 *
 * Times go to and fro as they read at the camp ("2026-12-22T09:00"); the
 * server puts them in the event's time zone.
 */
import { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { ArrowLeft, BookOpen, Pencil, Plus, Send, Trash2 } from 'lucide-react';
import api from '../../api/axios';
import { MarkdownField } from '../../components/console/MarkdownField';
import {
  AlertBanner,
  Badge,
  Btn,
  Card,
  CardHeader,
  ErrorState,
  Modal,
  TableSkeleton,
} from '../../components/console/primitives';
import { ScreenShell } from '../../components/console/ScreenShell';

type Section = 'children' | 'teens';

interface Outline {
  section: Section;
  title: string;
  passages: string;
  memory_verse: string;
  body: string;
  questions: string;
  teacher_notes: string;
  is_published: boolean;
}

interface Session {
  id: string;
  title: string;
  starts_at: string;
  ends_at: string | null;
  venue: string;
  note: string;
  section: Section | '';
  outlines: Outline[];
}

interface Update {
  id: string;
  title: string;
  body: string;
  created_at: string;
}

interface ProgrammeData {
  sessions: Session[];
  updates: Update[];
  people_to_tell: number;
}

const SECTIONS: { id: Section; label: string; who: string }[] = [
  { id: 'children', label: 'Children', who: 'up to 12' },
  { id: 'teens', label: 'Teens', who: '13 and over' },
];

const inputCls =
  'mt-1 w-full rounded-console-md border-2 border-transparent bg-console-tinted px-3.5 py-2.5 text-[16px] leading-6 text-console-text outline-none transition-colors focus:border-console-text';
const labelCls = 'block text-[14px] font-semibold leading-5 text-console-text';

/** The first thing the server said was wrong, in its own words. */
function errorText(error: unknown): string {
  const data = (error as { response?: { data?: unknown } })?.response?.data;
  if (data && typeof data === 'object') {
    const first = Object.values(data as Record<string, unknown>)[0];
    const words = Array.isArray(first) ? first[0] : first;
    if (typeof words === 'string') return words;
  }
  return 'That did not save. Check your connection and try again.';
}

/** The clock time as written in the string: it is already the camp's own time. */
const clock = (iso: string) => iso.slice(11, 16);
const dayOf = (iso: string) =>
  new Date(`${iso.slice(0, 10)}T12:00:00`).toLocaleDateString('en-GB', {
    weekday: 'long',
    day: 'numeric',
    month: 'long',
  });

export const Programme = ({
  event,
  onBack,
}: {
  event: { id: string; title: string; start_datetime?: string; status: string };
  onBack: () => void;
}) => {
  const qc = useQueryClient();
  const key = ['event-programme', event.id];
  const query = useQuery({
    queryKey: key,
    queryFn: async () => (await api.get<ProgrammeData>(`/events/programme/${event.id}/`)).data,
  });
  const reload = () => qc.invalidateQueries({ queryKey: key });

  const [editing, setEditing] = useState<Session | 'new' | null>(null);
  const [writing, setWriting] = useState<{ session: Session; section: Section } | null>(null);
  const [removing, setRemoving] = useState<
    { path: string; title: string; warning: string } | null
  >(null);
  const [notice, setNotice] = useState<string | null>(null);

  const data = query.data;
  const days: { day: string; sessions: Session[] }[] = [];
  for (const session of data?.sessions ?? []) {
    const day = dayOf(session.starts_at);
    const last = days[days.length - 1];
    if (last?.day === day) last.sessions.push(session);
    else days.push({ day, sessions: [session] });
  }

  return (
    <ScreenShell
      crumb={`Events  /  ${event.title}  /  Programme`}
      title="Programme"
      subtitle={`The timetable, Bible study outlines and updates for ${event.title}.`}
      hideScope
      actions={
        <>
          <Btn size="md" onClick={onBack}>
            <ArrowLeft size={16} /> All events
          </Btn>
          <Btn variant="primary" size="md" onClick={() => setEditing('new')}>
            <Plus size={16} /> Add to timetable
          </Btn>
        </>
      }
    >
      {notice && (
        <AlertBanner
          kind="success"
          className="mb-4"
          action={
            <Btn variant="soft" size="md" onClick={() => setNotice(null)}>
              Dismiss
            </Btn>
          }
        >
          {notice}
        </AlertBanner>
      )}

      {query.isPending ? (
        <Card>
          <TableSkeleton rows={5} />
        </Card>
      ) : !data ? (
        <Card>
          <ErrorState message="We couldn't load the programme." onRetry={() => query.refetch()} />
        </Card>
      ) : (
        <div className="grid items-start gap-4 xl:grid-cols-[2fr_1fr]">
          <div className="flex flex-col gap-4">
            {days.length === 0 && (
              <Card>
                <p className="p-5 text-[14px] leading-5 text-console-body">
                  Nothing is on the timetable yet. Add each thing as it happens: worship, meals,
                  Bible study. A Bible study then gets an outline for the children and one for the
                  teens.
                </p>
              </Card>
            )}
            {days.map(({ day, sessions }) => (
              <Card key={day}>
                <CardHeader>
                  <span className="text-[14px] font-semibold text-console-text">{day}</span>
                </CardHeader>
                <ul className="divide-y divide-console-border">
                  {sessions.map((session) => (
                    <li key={session.id} className="flex flex-wrap items-start gap-3 p-4">
                      <span className="w-24 shrink-0 text-[14px] font-semibold leading-5 tabular-nums text-console-text">
                        {clock(session.starts_at)}
                        {session.ends_at && ` – ${clock(session.ends_at)}`}
                      </span>
                      <div className="min-w-[180px] flex-1">
                        <p className="flex flex-wrap items-center gap-2 text-[14px] font-semibold leading-5 text-console-text">
                          {session.title}
                          {session.section && (
                            <Badge>{session.section === 'children' ? 'Children' : 'Teens'}</Badge>
                          )}
                        </p>
                        {(session.venue || session.note) && (
                          <p className="text-[13px] leading-5 text-console-muted">
                            {[session.venue, session.note].filter(Boolean).join(' · ')}
                          </p>
                        )}
                        <div className="mt-2 flex flex-wrap gap-2">
                          {SECTIONS.filter((s) => !session.section || s.id === session.section || session.outlines.some((o) => o.section === s.id)).map((s) => {
                            const outline = session.outlines.find((o) => o.section === s.id);
                            return (
                              <Btn
                                key={s.id}
                                variant="soft"
                                onClick={() => setWriting({ session, section: s.id })}
                              >
                                <BookOpen size={14} />
                                {outline
                                  ? `${s.label} outline · ${outline.is_published ? 'Published' : 'Draft'}`
                                  : `Write outline for ${s.label.toLowerCase()}`}
                              </Btn>
                            );
                          })}
                        </div>
                      </div>
                      <span className="flex gap-1.5">
                        <Btn
                          variant="ghost"
                          aria-label={`Edit ${session.title}`}
                          onClick={() => setEditing(session)}
                        >
                          <Pencil size={14} />
                        </Btn>
                        <Btn
                          variant="ghost"
                          aria-label={`Remove ${session.title}`}
                          onClick={() =>
                            setRemoving({
                              path: `/events/programme/sessions/${session.id}/`,
                              title: `Remove ${session.title}?`,
                              warning: session.outlines.length
                                ? 'Its outlines go with it. This cannot be undone.'
                                : 'It comes off the timetable in the app.',
                            })
                          }
                        >
                          <Trash2 size={14} />
                        </Btn>
                      </span>
                    </li>
                  ))}
                </ul>
              </Card>
            ))}
          </div>

          <Updates
            eventId={event.id}
            published={event.status === 'published'}
            data={data}
            onSent={(text) => {
              setNotice(text);
              reload();
            }}
            onRemove={(update) =>
              setRemoving({
                path: `/events/programme/updates/${update.id}/`,
                title: `Take down "${update.title}"?`,
                warning:
                  'It goes from the event page. Notifications already sent stay in people’s inboxes.',
              })
            }
          />
        </div>
      )}

      {editing && (
        <SessionEditor
          eventId={event.id}
          session={editing === 'new' ? null : editing}
          firstDay={data?.sessions[data.sessions.length - 1]?.starts_at ?? event.start_datetime ?? ''}
          onClose={() => setEditing(null)}
          onSaved={() => {
            setEditing(null);
            reload();
          }}
        />
      )}
      {writing && (
        <OutlineEditor
          session={writing.session}
          section={writing.section}
          onClose={() => setWriting(null)}
          onSaved={(text) => {
            setWriting(null);
            setNotice(text);
            reload();
          }}
        />
      )}
      {removing && (
        <RemoveDialog
          {...removing}
          onClose={() => setRemoving(null)}
          onRemoved={() => {
            setRemoving(null);
            reload();
          }}
        />
      )}
    </ScreenShell>
  );
};

// ─── Updates ───────────────────────────────────────────────────────────────

const Updates = ({
  eventId,
  published,
  data,
  onSent,
  onRemove,
}: {
  eventId: string;
  published: boolean;
  data: ProgrammeData;
  onSent: (notice: string) => void;
  onRemove: (update: Update) => void;
}) => {
  const [title, setTitle] = useState('');
  const [body, setBody] = useState('');
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  const people = `${data.people_to_tell.toLocaleString()} ${data.people_to_tell === 1 ? 'person' : 'people'}`;

  const send = async () => {
    setBusy(true);
    setFailure(null);
    try {
      await api.post(`/events/programme/${eventId}/updates/`, { title: title.trim(), body: body.trim() });
      setTitle('');
      setBody('');
      onSent(`Your update is in the app, and notifications are going out to ${people}.`);
    } catch (error) {
      setFailure(errorText(error));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card>
      <CardHeader>
        <span className="text-[14px] font-semibold text-console-text">Send an update</span>
      </CardHeader>
      <div className="flex flex-col gap-3 p-4">
        {failure && <AlertBanner kind="error">{failure}</AlertBanner>}
        <label className={labelCls}>
          What changed
          <input
            value={title}
            maxLength={100}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="Lunch has moved to 2pm"
            className={inputCls}
          />
        </label>
        <label className={labelCls}>
          More about it (optional)
          <textarea
            value={body}
            maxLength={1000}
            rows={3}
            onChange={(e) => setBody(e.target.value)}
            className={inputCls}
          />
        </label>
        <p className="text-[13px] leading-5 text-console-muted">
          {published
            ? `Goes to ${people} with an account and a place at this event. During someone's quiet hours it waits in their inbox without a sound.`
            : 'Publish the event first. Nobody can open it yet.'}
        </p>
        <Btn variant="primary" size="md" disabled={busy || !published || !title.trim()} onClick={send}>
          <Send size={16} /> {busy ? 'Sending…' : 'Send to everyone'}
        </Btn>
      </div>
      {data.updates.length > 0 && (
        <ul className="divide-y divide-console-border border-t border-console-border">
          {data.updates.map((update) => (
            <li key={update.id} className="flex items-start gap-2 p-4">
              <div className="min-w-0 flex-1">
                <p className="text-[14px] font-semibold leading-5 text-console-text">{update.title}</p>
                {update.body && (
                  <p className="whitespace-pre-line text-[13px] leading-5 text-console-body">{update.body}</p>
                )}
                <p className="text-[12px] leading-4 text-console-muted">
                  {new Date(update.created_at).toLocaleString('en-GB', {
                    weekday: 'short',
                    hour: '2-digit',
                    minute: '2-digit',
                  })}
                </p>
              </div>
              <Btn variant="ghost" aria-label={`Take down ${update.title}`} onClick={() => onRemove(update)}>
                <Trash2 size={14} />
              </Btn>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
};

// ─── One thing on the timetable ────────────────────────────────────────────

const SessionEditor = ({
  eventId,
  session,
  firstDay,
  onClose,
  onSaved,
}: {
  eventId: string;
  session: Session | null;
  /** The day a new one starts on: the last one added, else the event's first. */
  firstDay: string;
  onClose: () => void;
  onSaved: () => void;
}) => {
  const [form, setForm] = useState({
    title: session?.title ?? '',
    day: (session?.starts_at ?? firstDay).slice(0, 10),
    from: session ? clock(session.starts_at) : '',
    until: session?.ends_at ? clock(session.ends_at) : '',
    venue: session?.venue ?? '',
    note: session?.note ?? '',
    section: session?.section ?? '',
  });
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  const set = (field: keyof typeof form, value: string) => setForm((f) => ({ ...f, [field]: value }));

  /** An end earlier than the start is the next morning: a night vigil. */
  const endsAt = () => {
    if (!form.until) return null;
    if (form.until > form.from) return `${form.day}T${form.until}`;
    const next = new Date(`${form.day}T12:00:00Z`);
    next.setUTCDate(next.getUTCDate() + 1);
    return `${next.toISOString().slice(0, 10)}T${form.until}`;
  };
  const overnight = Boolean(form.from && form.until && form.until <= form.from);

  const save = async () => {
    setBusy(true);
    setFailure(null);
    const payload = {
      title: form.title.trim(),
      starts_at: `${form.day}T${form.from}`,
      ends_at: endsAt(),
      venue: form.venue.trim(),
      note: form.note.trim(),
      section: form.section,
    };
    try {
      if (session) await api.patch(`/events/programme/sessions/${session.id}/`, payload);
      else await api.post(`/events/programme/${eventId}/sessions/`, payload);
      onSaved();
    } catch (error) {
      setFailure(errorText(error));
      setBusy(false);
    }
  };

  return (
    <Modal
      title={session ? `Edit ${session.title}` : 'Add to timetable'}
      onClose={onClose}
      footer={
        <>
          <Btn size="md" onClick={onClose}>
            Cancel
          </Btn>
          <Btn
            variant="primary"
            size="md"
            disabled={busy || !form.title.trim() || !form.day || !form.from}
            onClick={save}
          >
            {busy ? 'Saving…' : 'Save'}
          </Btn>
        </>
      }
    >
      <div className="flex flex-col gap-3">
        {failure && <AlertBanner kind="error">{failure}</AlertBanner>}
        <label className={labelCls}>
          What is it?
          <input
            value={form.title}
            maxLength={120}
            onChange={(e) => set('title', e.target.value)}
            placeholder="Bible Study 1"
            className={inputCls}
          />
        </label>
        <div className="grid gap-3 sm:grid-cols-3">
          <label className={labelCls}>
            Day
            <input type="date" value={form.day} onChange={(e) => set('day', e.target.value)} className={inputCls} />
          </label>
          <label className={labelCls}>
            Starts
            <input type="time" value={form.from} onChange={(e) => set('from', e.target.value)} className={inputCls} />
          </label>
          <label className={labelCls}>
            Ends (optional)
            <input type="time" value={form.until} onChange={(e) => set('until', e.target.value)} className={inputCls} />
          </label>
        </div>
        {overnight && (
          <p className="text-[13px] leading-5 text-console-muted">It ends the next morning.</p>
        )}
        <label className={labelCls}>
          Where (optional)
          <input
            value={form.venue}
            maxLength={120}
            onChange={(e) => set('venue', e.target.value)}
            placeholder="Main hall"
            className={inputCls}
          />
        </label>
        <label className={labelCls}>
          Who is it for?
          <select value={form.section} onChange={(e) => set('section', e.target.value)} className={inputCls}>
            <option value="">Everyone</option>
            {SECTIONS.map((s) => (
              <option key={s.id} value={s.id}>
                {s.label} ({s.who})
              </option>
            ))}
          </select>
        </label>
        <label className={labelCls}>
          Note (optional)
          <input
            value={form.note}
            maxLength={300}
            onChange={(e) => set('note', e.target.value)}
            placeholder="Come with your Bible and a pen"
            className={inputCls}
          />
        </label>
      </div>
    </Modal>
  );
};

// ─── An outline ────────────────────────────────────────────────────────────

const OutlineEditor = ({
  session,
  section,
  onClose,
  onSaved,
}: {
  session: Session;
  section: Section;
  onClose: () => void;
  onSaved: (notice: string) => void;
}) => {
  const existing = session.outlines.find((o) => o.section === section);
  const { label, who } = SECTIONS.find((s) => s.id === section)!;
  const [form, setForm] = useState({
    title: existing?.title ?? '',
    passages: existing?.passages ?? '',
    memory_verse: existing?.memory_verse ?? '',
    body: existing?.body ?? '',
    questions: existing?.questions ?? '',
    teacher_notes: existing?.teacher_notes ?? '',
  });
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  const set = (field: keyof typeof form, value: string) => setForm((f) => ({ ...f, [field]: value }));

  const save = async (publish: boolean) => {
    setBusy(true);
    setFailure(null);
    try {
      await api.put(`/events/programme/sessions/${session.id}/outlines/${section}/`, {
        ...form,
        is_published: publish,
      });
      onSaved(
        publish
          ? `The ${label.toLowerCase()} outline for ${session.title} is in the app.`
          : `Saved as a draft. Only the Console shows the ${label.toLowerCase()} outline for ${session.title}.`,
      );
    } catch (error) {
      setFailure(errorText(error));
      setBusy(false);
    }
  };

  return (
    <Modal
      title={`${label} outline · ${session.title}`}
      subtitle={`For the ${label.toLowerCase()}, ${who}. Teachers get it with your notes for them.`}
      onClose={onClose}
      width={760}
      footer={
        <>
          <Btn size="md" onClick={onClose}>
            Cancel
          </Btn>
          <Btn variant="soft" size="md" disabled={busy || !form.title.trim()} onClick={() => save(false)}>
            {existing?.is_published ? 'Take back to draft' : 'Save draft'}
          </Btn>
          <Btn variant="primary" size="md" disabled={busy || !form.title.trim()} onClick={() => save(true)}>
            {busy ? 'Saving…' : existing?.is_published ? 'Save changes' : 'Publish'}
          </Btn>
        </>
      }
    >
      <div className="flex flex-col gap-4">
        {failure && <AlertBanner kind="error">{failure}</AlertBanner>}
        <label className={labelCls}>
          Topic
          <input
            value={form.title}
            maxLength={200}
            onChange={(e) => set('title', e.target.value)}
            placeholder="Abiding in the vine"
            className={inputCls}
          />
        </label>
        <label className={labelCls}>
          Bible passages
          <input
            value={form.passages}
            maxLength={300}
            onChange={(e) => set('passages', e.target.value)}
            placeholder="John 15:1-8; Psalm 1"
            className={inputCls}
          />
        </label>
        <label className={labelCls}>
          Memory verse
          <textarea
            value={form.memory_verse}
            rows={2}
            onChange={(e) => set('memory_verse', e.target.value)}
            className={inputCls}
          />
        </label>
        <div>
          <label htmlFor="outline-body" className={labelCls}>
            The outline
          </label>
          <MarkdownField id="outline-body" value={form.body} rows={10} className={inputCls} onChange={(v) => set('body', v)} />
        </div>
        <div>
          <label htmlFor="outline-questions" className={labelCls}>
            Questions to talk about
          </label>
          <MarkdownField id="outline-questions" value={form.questions} rows={4} className={inputCls} onChange={(v) => set('questions', v)} />
        </div>
        <div className="rounded-console-xl border-2 border-dashed border-console-border p-4">
          <label htmlFor="outline-teacher" className={labelCls}>
            Teacher’s notes
          </label>
          <p className="text-[13px] leading-5 text-console-muted">
            Only teachers see this: how to teach it, the answers, activities.
          </p>
          <MarkdownField id="outline-teacher" value={form.teacher_notes} rows={8} className={inputCls} onChange={(v) => set('teacher_notes', v)} />
        </div>
      </div>
    </Modal>
  );
};

const RemoveDialog = ({
  path,
  title,
  warning,
  onClose,
  onRemoved,
}: {
  path: string;
  title: string;
  warning: string;
  onClose: () => void;
  onRemoved: () => void;
}) => {
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  const remove = async () => {
    setBusy(true);
    setFailure(null);
    try {
      await api.delete(path);
      onRemoved();
    } catch (error) {
      setFailure(errorText(error));
      setBusy(false);
    }
  };
  return (
    <Modal
      title={title}
      subtitle={warning}
      onClose={onClose}
      width={480}
      footer={
        <>
          <Btn size="md" onClick={onClose}>
            Keep it
          </Btn>
          <Btn variant="danger" size="md" disabled={busy} onClick={remove}>
            {busy ? 'Removing…' : 'Remove'}
          </Btn>
        </>
      }
    >
      {failure && <AlertBanner kind="error">{failure}</AlertBanner>}
    </Modal>
  );
};

export default Programme;
