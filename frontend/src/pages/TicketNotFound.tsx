import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { m } from 'framer-motion';
import api from '../api/axios';
import Seo from '../components/Seo';
import SitePage, { CARD, PROSE_LINK, Section } from '../components/site/SitePage';
import PageHeader from '../components/site/PageHeader';
import { EmptyState, SkeletonGrid } from '../components/site/ContentBlocks';
import { fadeUp, stagger } from '../components/site/motion';
import { OBJECTS } from '../assets/site';
import { useAuthContext } from '../context/AuthContext';
import { eventDay, eventTime } from '../lib/eventDisplay';

/**
 * "Look up a ticket" from the events page.
 *
 * This page used to ask the legacy Ticket table for a `?ticket_id=` that no
 * link ever supplied, so every visitor was told "Registration not found" with
 * a blank ID. Registrations now belong to the account that made them, so the
 * lookup is that account's own list: sign in, see each ticket, open it.
 */

type Registration = {
    id: string;
    registration_id: string;
    event: string;
    event_title?: string;
    attendee_name: string;
    status: string;
    payment_status?: string;
    event_detail?: {
        title?: string;
        start_datetime?: string;
        venue?: string;
        city?: string;
    };
};

const STATUS: Record<string, { label: string; tone: string; note?: string }> = {
    pending: {
        label: 'Awaiting confirmation',
        tone: 'bg-pop-amber text-pop-on',
        note: 'Confirmation can take a few minutes after a payment, longer for a bank transfer the organisers check by hand.',
    },
    confirmed: { label: 'Confirmed', tone: 'bg-pop-green text-pop-on' },
    checked_in: { label: 'Attended', tone: 'bg-pop-violet text-pop-on' },
    waitlisted: {
        label: 'Waitlisted',
        tone: 'bg-surface-base text-content-secondary',
        note: 'The event is full. The organisers will tell you if a place opens up for you.',
    },
    cancelled: { label: 'Cancelled', tone: 'bg-surface-base text-content-secondary' },
    no_show: { label: 'Did not attend', tone: 'bg-surface-base text-content-secondary' },
};

// A seat a coordinator bought in a group is claimed with its code in the app
// (mobile/app/ticket/claim.tsx); the website has no claim form.
const CLAIM_URL = 'https://app.thefaithtribe.live/ticket/claim';

const BUTTON =
    'inline-flex h-12 items-center justify-center rounded-full bg-ink px-6 text-body-md-strong text-on-ink ' +
    'focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink';

const TicketCard = ({ reg }: { reg: Registration }) => {
    const status = STATUS[reg.status] ?? { label: reg.status, tone: 'bg-surface-base text-content-secondary' };
    const ed = reg.event_detail;
    const when = ed?.start_datetime ? `${eventDay(ed.start_datetime, 'long')} · ${eventTime(ed.start_datetime)}` : '';
    const where = ed?.venue ? `${ed.venue}${ed.city ? `, ${ed.city}` : ''}` : '';
    const usable = reg.status !== 'cancelled';

    return (
        <m.li variants={fadeUp} className={`${CARD} flex flex-col gap-4 p-6`}>
            <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="min-w-0">
                    <h3 className="text-title-md">{ed?.title ?? reg.event_title ?? 'Event'}</h3>
                    <p className="mt-1 text-body-md text-content-secondary">{reg.attendee_name}</p>
                </div>
                <span className={`rounded-full px-3 py-1 text-label-sm ${status.tone}`}>{status.label}</span>
            </div>

            {(when || where) && (
                <ul className="flex flex-col gap-1 text-body-sm text-content-secondary">
                    {when && <li>{when}</li>}
                    {where && <li>{where}</li>}
                </ul>
            )}

            {status.note && <p className="text-body-sm text-content-secondary">{status.note}</p>}

            <div className="flex flex-wrap items-center justify-between gap-3 border-t border-surface-sunken pt-4">
                <p className="text-body-sm text-content-secondary">
                    Ticket <span className="font-mono text-content-primary">{reg.registration_id}</span>
                </p>
                <div className="flex items-center gap-4">
                    <Link to={`/events/${reg.event}`} className={`${PROSE_LINK} text-body-sm`}>
                        Event
                    </Link>
                    {usable && (
                        <Link to="/ticket-preview" state={{ registration: reg }} className={BUTTON}>
                            Open ticket
                        </Link>
                    )}
                </div>
            </div>
        </m.li>
    );
};

const CheckTicketStatus = () => {
    const { user, isLoading: authLoading } = useAuthContext();
    const [registrations, setRegistrations] = useState<Registration[] | null>(null);
    const [failed, setFailed] = useState(false);
    const [attempt, setAttempt] = useState(0);

    useEffect(() => {
        if (!user) return;
        let live = true;
        api.get('/events/registrations/mine/')
            .then(({ data }) => {
                if (!live) return;
                setRegistrations(Array.isArray(data) ? data : (data.results ?? []));
                setFailed(false);
            })
            .catch(() => {
                if (live) setFailed(true);
            });
        return () => {
            live = false;
        };
    }, [user, attempt]);

    const retry = () => {
        setFailed(false);
        setRegistrations(null);
        setAttempt((n) => n + 1);
    };

    let body;
    if (authLoading || (user && !registrations && !failed)) {
        body = <SkeletonGrid count={2} height="h-48" />;
    } else if (!user) {
        body = (
            <div className={`${CARD} flex flex-col items-start gap-4 p-6 lg:p-8`}>
                <h2 className="text-title-lg">Log in to see your tickets</h2>
                <p className="text-body-md text-content-secondary">
                    A ticket is kept in the account that registered for the event, or the one with the email it was
                    registered under. Log in and every ticket is listed here, ready to open at the door.
                </p>
                <Link to="/login" state={{ from: { pathname: '/ticket-not-found' } }} className={BUTTON}>
                    Log in
                </Link>
                <p className="text-body-sm text-content-secondary">
                    Registered by a coordinator or your parish? Log in with the email address they registered you
                    with. Given a claim code instead?{' '}
                    <a href={CLAIM_URL} className={PROSE_LINK}>
                        Claim your ticket in the app
                    </a>
                    .
                </p>
            </div>
        );
    } else if (failed) {
        body = (
            <EmptyState object={OBJECTS.calendar} title="Your tickets didn't load.">
                Check your connection and{' '}
                <button type="button" onClick={retry} className={PROSE_LINK}>
                    try again
                </button>
                .
            </EmptyState>
        );
    } else if (registrations && registrations.length === 0) {
        body = (
            <EmptyState object={OBJECTS.calendar} title="No tickets in this account.">
                If you registered with another account, log in with that one. Otherwise,{' '}
                <Link to="/events" className={PROSE_LINK}>
                    find an event
                </Link>{' '}
                to register for.
            </EmptyState>
        );
    } else {
        body = (
            <m.ul initial="hidden" animate="show" variants={stagger(0.06)} className="flex flex-col gap-4">
                {registrations!.map((reg) => (
                    <TicketCard key={reg.id} reg={reg} />
                ))}
            </m.ul>
        );
    }

    return (
        <SitePage>
            <Seo path="/ticket-not-found" noindex />

            <PageHeader
                eyebrow="TICKETS"
                title="Find your ticket"
                intro="Every event you have registered for, with its ticket. Show the ticket on your phone, or print it, at the door."
                tone="bg-pop-amber"
                object={OBJECTS.calendar}
                trail={[
                    { name: 'Events & camps', path: '/events' },
                    { name: 'Find your ticket', path: '/ticket-not-found' },
                ]}
            />

            <Section narrow className="pb-16 pt-8 lg:pb-24 lg:pt-10">
                {body}
            </Section>
        </SitePage>
    );
};

export default CheckTicketStatus;
