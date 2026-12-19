import { useEffect, useRef, useState } from 'react';
import api from '../../api/axios';
import Seo from '../../components/Seo';
import PageHeader from '../../components/site/PageHeader';
import SiteButton from '../../components/site/SiteButton';
import SitePage, { Section } from '../../components/site/SitePage';
import { OBJECTS } from '../../assets/site/library';
import { APP_LINKS } from '../../constants/site';

const APP = APP_LINKS.web.replace(/\/+$/, '');

/**
 * Where a signed-in teen lands on the website: it opens the web app, signed in.
 *
 * The teen side of Faith Tribe (Today, the Bible, the Library, Tribe, Me) is
 * the app, which also runs in the browser at the web app's address. The
 * website's own dashboard was an older, separate design, so it is gone; this
 * page asks the server for a one-time code (`/auth/handoff/`) and opens the
 * web app's sign-in landing with it, so nobody signs in twice. `replace`
 * keeps this page out of the history, so Back does not bounce into it again.
 *
 * Tickets and settings stay on the website (`/dashboard/events`,
 * `/dashboard/settings`), linked here for anyone who came for those.
 */
const OpenApp = () => {
    const [failed, setFailed] = useState(false);
    const started = useRef(false);
    // Set when the page unmounts, so a slow handoff does not pull someone off
    // the page they chose meanwhile (My tickets, Settings). Cleared on mount,
    // because StrictMode mounts twice; `started` keeps it to one request.
    const left = useRef(false);

    useEffect(() => {
        left.current = false;
        if (!started.current) {
            started.current = true;
            api.post<{ code: string }>('/auth/handoff/')
                .then(({ data }) => {
                    if (left.current) return;
                    window.location.replace(`${APP}/auth/google?code=${encodeURIComponent(data.code)}`);
                })
                .catch(() => {
                    if (!left.current) setFailed(true);
                });
        }
        return () => {
            left.current = true;
        };
    }, []);

    return (
        <SitePage>
            <Seo path="/dashboard" title="Opening Faith Tribe" noindex />
            <PageHeader
                eyebrow="YOUR FAITH TRIBE"
                title={failed ? 'Open Faith Tribe' : 'Opening Faith Tribe…'}
                intro={
                    failed
                        ? 'We could not sign you in to the app automatically. Open it and sign in with the same account.'
                        : 'Today’s reading, your streak, the Bible and your tribe are in the app. Taking you there now.'
                }
                tone="bg-pop-green"
                object={OBJECTS.rocket}
            >
                <SiteButton to={APP}>Open the app</SiteButton>
            </PageHeader>

            <Section className="pb-16 pt-8 lg:pb-24">
                <div className="flex flex-wrap gap-3">
                    <SiteButton to="/dashboard/events" variant="secondary">
                        My tickets
                    </SiteButton>
                    <SiteButton to="/dashboard/settings" variant="secondary">
                        Settings
                    </SiteButton>
                </div>
            </Section>
        </SitePage>
    );
};

export default OpenApp;
