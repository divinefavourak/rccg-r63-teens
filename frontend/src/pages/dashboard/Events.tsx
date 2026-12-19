import { useEffect, useId, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { m } from 'framer-motion';
import { Calendar, MapPin, Download } from 'lucide-react';
import api from '../../api/axios';
import Seo from '../../components/Seo';
import PageHeader from '../../components/site/PageHeader';
import SiteButton from '../../components/site/SiteButton';
import SitePage, { CARD, FIELD, Section } from '../../components/site/SitePage';
import { EmptyState, Segmented, SkeletonGrid } from '../../components/site/ContentBlocks';
import { fadeUp, stagger } from '../../components/site/motion';
import { OBJECTS } from '../../assets/site/library';
import { inkOn } from '../console/TribesPanel';

interface Registration {
    id: string;
    registration_id: string;
    /** Their tribe at the event, in its colour, from the moment they have one. */
    tribe?: { id: string; name: string; colour: string; ink?: string } | null;
    event: string;
    event_title: string;
    attendee_name: string;
    attendee_email: string;
    attendee_phone: string;
    attendee_province: string;
    attendee_parish: string;
    attendee_category?: string;
    status: 'pending' | 'confirmed' | 'cancelled' | 'waitlisted' | 'checked_in' | 'no_show';
    payment_status: string;
    checked_in_at: string | null;
    created_at: string;
    event_detail?: {
        title: string;
        start_datetime: string;
        end_datetime: string;
        venue: string;
        city: string;
        cover_image: string;
        is_free: boolean;
        price: number;
    };
}

/** Each status as a quiet pill: the colour says it, the word confirms it. */
const STATUS: Record<Registration['status'], { label: string; className: string }> = {
    pending: { label: 'Pending', className: 'bg-pop-amber text-pop-on' },
    confirmed: { label: 'Confirmed', className: 'bg-pop-green text-pop-on' },
    cancelled: { label: 'Cancelled', className: 'bg-surface-sunken text-content-secondary line-through' },
    waitlisted: { label: 'Waitlisted', className: 'bg-pop-sky text-pop-on' },
    checked_in: { label: 'Attended', className: 'bg-pop-violet text-pop-on' },
    no_show: { label: 'Missed', className: 'bg-surface-sunken text-content-secondary' },
};

type Filter = 'upcoming' | 'all' | 'past';

const formatDate = (dt: string) =>
    new Date(dt).toLocaleDateString(undefined, { weekday: 'short', month: 'short', day: 'numeric', year: 'numeric' });
const formatTime = (dt: string) => new Date(dt).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });

/**
 * The tickets of the signed-in account, in the website's design.
 *
 * The rest of the old dashboard now opens the app (`account/OpenApp.tsx`);
 * tickets stay here because people come to the website to register and pay,
 * and look for the ticket where they bought it.
 */
const MyTickets = () => {
    const navigate = useNavigate();
    const searchId = useId();
    const [registrations, setRegistrations] = useState<Registration[]>([]);
    const [loading, setLoading] = useState(true);
    const [failed, setFailed] = useState(false);
    const [searchQuery, setSearchQuery] = useState('');
    const [filter, setFilter] = useState<Filter>('upcoming');

    useEffect(() => {
        let live = true;
        api.get('/events/registrations/mine/')
            .then(({ data }) => {
                if (live) setRegistrations(Array.isArray(data) ? data : data.results || []);
            })
            .catch(() => live && setFailed(true))
            .finally(() => live && setLoading(false));
        return () => {
            live = false;
        };
    }, []);

    const now = new Date();
    const term = searchQuery.trim().toLowerCase();
    const filtered = registrations.filter((reg) => {
        const title = (reg.event_title || reg.event_detail?.title || '').toLowerCase();
        if (term && !title.includes(term) && !(reg.registration_id || '').toLowerCase().includes(term)) return false;
        const start = reg.event_detail?.start_datetime;
        if (!start || filter === 'all') return true;
        // An event under way still counts as upcoming: that is when the pass
        // is needed at the door. It is past once it has ended.
        const end = new Date(reg.event_detail?.end_datetime || start);
        return filter === 'upcoming' ? end > now : end <= now;
    });

    return (
        <SitePage>
            <Seo path="/dashboard/events" title="My tickets" noindex />
            <PageHeader
                eyebrow="YOUR ACCOUNT"
                title="My tickets"
                intro="Every event you have registered for. Open a pass to show it at the door, or save it to your phone."
                tone="bg-pop-amber"
                object={OBJECTS.gift}
            >
                <SiteButton to="/events">Find an event</SiteButton>
            </PageHeader>

            <Section className="pt-8 lg:pt-10">
                <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
                    <label htmlFor={searchId} className="sr-only">
                        Search your tickets by event or ticket ID
                    </label>
                    <input
                        id={searchId}
                        type="search"
                        placeholder="Search by event or ticket ID"
                        className={`${FIELD} sm:max-w-[420px]`}
                        value={searchQuery}
                        onChange={(e) => setSearchQuery(e.target.value)}
                    />
                    <Segmented<Filter>
                        label="Which tickets"
                        value={filter}
                        onChange={setFilter}
                        options={[
                            { value: 'upcoming', label: 'Upcoming' },
                            { value: 'all', label: 'All' },
                            { value: 'past', label: 'Past' },
                        ]}
                    />
                </div>
            </Section>

            <Section className="pb-16 pt-6 lg:pb-24">
                {loading ? (
                    <SkeletonGrid count={2} height="h-60" />
                ) : failed ? (
                    <EmptyState object={OBJECTS.lock} title="Your tickets didn’t load.">
                        Check your connection and open this page again.
                    </EmptyState>
                ) : filtered.length === 0 ? (
                    <EmptyState
                        object={OBJECTS.calendar}
                        title={
                            registrations.length === 0
                                ? 'No tickets yet.'
                                : term
                                  ? 'No tickets match that.'
                                  : filter === 'upcoming'
                                    ? 'Nothing coming up.'
                                    : 'No tickets here.'
                        }
                    >
                        {registrations.length === 0 ? (
                            <>
                                When you register for a camp or event, its ticket appears here.{' '}
                                <Link to="/events" className="font-semibold text-content-primary underline underline-offset-4">
                                    See what’s on
                                </Link>
                                .
                            </>
                        ) : null}
                    </EmptyState>
                ) : (
                    <m.ul
                        initial="hidden"
                        animate="show"
                        variants={stagger(0.06)}
                        className="grid gap-5 sm:grid-cols-2 lg:gap-6"
                    >
                        {filtered.map((reg) => {
                            const status = STATUS[reg.status] ?? STATUS.pending;
                            const ed = reg.event_detail;
                            return (
                                <m.li key={reg.id} variants={fadeUp} className={`${CARD} flex flex-col gap-4 p-6`}>
                                    <div className="flex items-start justify-between gap-3">
                                        <h2 className="text-title-md">{reg.event_title || ed?.title}</h2>
                                        <span className={`shrink-0 rounded-full px-3 py-1 text-label-sm ${status.className}`}>
                                            {status.label}
                                        </span>
                                    </div>

                                    {ed && (
                                        <div className="flex flex-col gap-1.5 text-body-sm text-content-secondary">
                                            <p className="flex items-center gap-2">
                                                <Calendar size={15} aria-hidden className="shrink-0" />
                                                {formatDate(ed.start_datetime)} · {formatTime(ed.start_datetime)}
                                            </p>
                                            {ed.venue && (
                                                <p className="flex items-center gap-2">
                                                    <MapPin size={15} aria-hidden className="shrink-0" />
                                                    {ed.venue}
                                                    {ed.city ? `, ${ed.city}` : ''}
                                                </p>
                                            )}
                                        </div>
                                    )}

                                    <div className="flex flex-wrap items-end gap-x-6 gap-y-3 rounded-[20px] bg-surface-sunken px-4 py-3">
                                        <div>
                                            <p className="text-label-sm text-content-muted">Ticket ID</p>
                                            <p className="font-mono text-label-md">{reg.registration_id}</p>
                                        </div>
                                        {reg.tribe && (
                                            <div>
                                                <p className="text-label-sm text-content-muted">Your tribe</p>
                                                <span
                                                    className="inline-block rounded-full px-2.5 py-0.5 text-label-sm"
                                                    style={{ backgroundColor: reg.tribe.colour, color: inkOn(reg.tribe.colour, reg.tribe.ink) }}
                                                >
                                                    {reg.tribe.name}
                                                </span>
                                            </div>
                                        )}
                                    </div>

                                    <div className="mt-auto flex flex-wrap items-center gap-3">
                                        <button
                                            type="button"
                                            onClick={() => navigate('/ticket-preview', { state: { registration: reg } })}
                                            className="inline-flex h-12 items-center gap-2 rounded-full bg-ink px-5 text-body-md-strong text-on-ink transition-transform hover:-translate-y-0.5 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink"
                                        >
                                            <Download size={16} aria-hidden /> Open pass
                                        </button>
                                        <Link
                                            to={`/events/${reg.event}`}
                                            className="rounded-full px-2 text-body-md-strong underline-offset-4 hover:underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-ink"
                                        >
                                            Event details
                                        </Link>
                                    </div>
                                </m.li>
                            );
                        })}
                    </m.ul>
                )}
            </Section>
        </SitePage>
    );
};

export default MyTickets;
