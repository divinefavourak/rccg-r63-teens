import { useEffect, useId, useRef, useState, type ChangeEvent, type ReactNode } from 'react';
import { Check, Copy, Download, ImagePlus, Share2, X } from 'lucide-react';
import { createPortal } from 'react-dom';
import api from '../../api/axios';

type Phrase = 'attending' | 'coming' | 'there';
type Design = 'badge' | 'poster' | 'classic';
type Theme = 'red' | 'green' | 'amber' | 'violet' | 'pink' | 'sky';
type PhotoSource = 'profile' | 'upload' | 'none';
/** Full screen for a status or story (9:16), or 4:5 for a feed post. */
type Shape = 'story' | 'post';

/** What the API answers (`backend/events/coming_card.py`). */
type ComingCard = {
    /** The card as a `data:image/jpeg;base64,…` URL. */
    image: string;
    filename: string;
    share_text: string;
    share_url: string;
    used_photo: boolean;
};

const DESIGNS: { value: Design; label: string }[] = [
    { value: 'badge', label: 'Badge' },
    { value: 'poster', label: 'Poster' },
    { value: 'classic', label: 'Simple' },
];

const PHRASES: { value: Phrase; label: string }[] = [
    { value: 'attending', label: 'I will be attending' },
    { value: 'coming', label: 'I’m coming!' },
    { value: 'there', label: 'I’ll be there!' },
];

const SHAPES: { value: Shape; label: string }[] = [
    { value: 'story', label: 'Status or story' },
    { value: 'post', label: 'Post' },
];

const PHOTOS: { value: PhotoSource; label: string }[] = [
    { value: 'profile', label: 'My profile photo' },
    { value: 'upload', label: 'Upload a photo' },
    { value: 'none', label: 'No photo' },
];

/** The app's colour-block colours, as the server draws them. */
const THEMES: { value: Theme; label: string; colour: string }[] = [
    { value: 'red', label: 'Red', colour: '#E63946' },
    { value: 'green', label: 'Green', colour: '#10B981' },
    { value: 'amber', label: 'Amber', colour: '#FFC857' },
    { value: 'violet', label: 'Violet', colour: '#B9A5FF' },
    { value: 'pink', label: 'Pink', colour: '#FF7BAC' },
    { value: 'sky', label: 'Sky', colour: '#8EC5FF' },
];

/** The server refuses anything larger (`coming_card.MAX_PHOTO_BYTES`). */
const MAX_PHOTO_BYTES = 8 * 1024 * 1024;

const FOCUS = 'focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink';

type Props = {
    /** The registration's id (the UUID, not the ticket number). */
    registrationId: string;
    eventTitle: string;
    onClose: () => void;
    /**
     * Where focus goes on close when whatever opened the dialog is gone, as
     * after registering: the Register button is replaced by the time it closes.
     */
    returnFocusTo?: () => HTMLElement | null;
};

const Choice = ({ selected, onClick, children }: { selected: boolean; onClick: () => void; children: ReactNode }) => (
    <button
        type="button"
        role="radio"
        aria-checked={selected}
        onClick={onClick}
        className={`h-10 rounded-full px-4 text-body-sm font-semibold transition-colors ${FOCUS} ${
            selected ? 'bg-ink text-on-ink' : 'bg-surface-sunken text-content-primary hover:bg-line-strong'
        }`}
    >
        {children}
    </button>
);

const Label = ({ id, children }: { id?: string; children: ReactNode }) => (
    <span id={id} className="text-label-md text-content-secondary">{children}</span>
);

function errorMessage(error: unknown): string {
    const data = (error as { response?: { data?: unknown } })?.response?.data;
    if (data && typeof data === 'object') {
        const first = Object.values(data as Record<string, unknown>)[0];
        if (typeof first === 'string') return first;
        if (Array.isArray(first) && typeof first[0] === 'string') return first[0];
    }
    return 'We couldn’t make your card. Check your connection and try again.';
}

/**
 * "I'm coming": a picture to post to a WhatsApp status or an Instagram story
 * once you are registered, with your photo, the event and its link on it.
 *
 * The API draws the card, the same one the app makes, so this dialog is only
 * the choices and a preview. A photo uploaded here goes with that one request
 * and is not kept.
 */
const ComingCardDialog = ({ registrationId, eventTitle, onClose, returnFocusTo }: Props) => {
    const titleId = useId();
    const panelRef = useRef<HTMLDivElement>(null);
    const fileRef = useRef<HTMLInputElement>(null);

    const [design, setDesign] = useState<Design>('badge');
    const [phrase, setPhrase] = useState<Phrase>('attending');
    const [theme, setTheme] = useState<Theme>('red');
    const [shape, setShape] = useState<Shape>('story');
    const [source, setSource] = useState<PhotoSource>('profile');
    const [upload, setUpload] = useState<{ file: File; n: number } | null>(null);

    // Which choices the last answer was for. While it is not the current
    // ones, a card is being drawn.
    const choices = `${design}|${phrase}|${theme}|${shape}|${source}|${source === 'upload' ? (upload?.n ?? 0) : 0}`;
    const [answer, setAnswer] = useState<{ choices: string; error: string | null } | null>(null);
    // The last card drawn, and the choices it was drawn for. After a failed
    // change it stays on screen, faded, but is not what the teen asked for,
    // so nothing may share or save it.
    const [drawn, setDrawn] = useState<{ choices: string; card: ComingCard } | null>(null);
    const card = drawn?.card ?? null;
    const ready = drawn?.choices === choices;
    const [pickError, setPickError] = useState<string | null>(null);
    const [note, setNote] = useState<{ choices: string; text: string } | null>(null);
    const loading = answer?.choices !== choices;
    const error = pickError ?? (!loading ? answer?.error : null) ?? null;

    const closeRef = useRef(onClose);
    const returnRef = useRef(returnFocusTo);
    useEffect(() => {
        closeRef.current = onClose;
        returnRef.current = returnFocusTo;
    }, [onClose, returnFocusTo]);

    useEffect(() => {
        // Back to whatever opened the dialog when it closes.
        const opener = document.activeElement instanceof HTMLElement ? document.activeElement : null;
        const onKey = (e: KeyboardEvent) => {
            if (e.key === 'Escape') {
                closeRef.current();
                return;
            }
            // Tab goes round the dialog, never out to the page behind it.
            const panel = panelRef.current;
            if (e.key !== 'Tab' || !panel) return;
            const focusable = Array.from(
                panel.querySelectorAll<HTMLElement>('button:not([disabled]), input:not([disabled]):not(.hidden), [href], [tabindex]:not([tabindex="-1"])'),
            ).filter((el) => el.offsetParent !== null);
            if (focusable.length === 0) {
                e.preventDefault();
                panel.focus();
                return;
            }
            const first = focusable[0];
            const last = focusable[focusable.length - 1];
            const active = document.activeElement;
            if (e.shiftKey && (active === first || active === panel || !panel.contains(active))) {
                e.preventDefault();
                last.focus();
            } else if (!e.shiftKey && (active === last || !panel.contains(active))) {
                e.preventDefault();
                first.focus();
            }
        };
        window.addEventListener('keydown', onKey);
        const overflow = document.body.style.overflow;
        document.body.style.overflow = 'hidden';
        // The dialog is rendered into <body>, beside the app: with the app
        // inert, nothing behind it can take focus, by Tab or otherwise.
        const root = document.getElementById('root');
        root?.setAttribute('inert', '');
        panelRef.current?.focus();
        return () => {
            window.removeEventListener('keydown', onKey);
            document.body.style.overflow = overflow;
            root?.removeAttribute('inert');
            const usable =
                opener && opener !== document.body && opener.isConnected && !(opener as HTMLButtonElement).disabled;
            (usable ? opener : returnRef.current?.())?.focus();
        };
    }, []);

    // A fresh card for every change. Only the answer for the current choices
    // is shown: clicking through the colours sends several requests, and they
    // need not come back in order.
    const latest = useRef('');
    useEffect(() => {
        if (source === 'upload' && !upload) return;
        latest.current = choices;

        const path = `/events/registrations/${registrationId}/coming-card/`;
        let request;
        if (source === 'upload' && upload) {
            const body = new FormData();
            body.append('design', design);
            body.append('phrase', phrase);
            body.append('theme', theme);
            body.append('shape', shape);
            body.append('photo_source', 'upload');
            body.append('photo', upload.file, upload.file.name);
            request = api.post<ComingCard>(path, body, { headers: { 'Content-Type': 'multipart/form-data' } });
        } else {
            request = api.post<ComingCard>(path, { design, phrase, theme, shape, photo_source: source });
        }
        request
            .then(({ data }) => {
                if (latest.current !== choices) return;
                setDrawn({ choices, card: data });
                setAnswer({ choices, error: null });
            })
            .catch((err) => {
                if (latest.current === choices) setAnswer({ choices, error: errorMessage(err) });
            });
    }, [registrationId, choices, design, phrase, theme, shape, source, upload]);

    const onFile = (e: ChangeEvent<HTMLInputElement>) => {
        const file = e.target.files?.[0];
        e.target.value = '';
        if (!file) return;
        if (file.size > MAX_PHOTO_BYTES) {
            setPickError('That photo is larger than 8 MB. Choose a smaller one.');
            return;
        }
        setPickError(null);
        setUpload((prev) => ({ file, n: (prev?.n ?? 0) + 1 }));
        setSource('upload');
    };

    const chooseSource = (next: PhotoSource) => {
        // "Upload a photo" opens the file picker; it takes effect once one is chosen.
        if (next === 'upload' && !upload) {
            fileRef.current?.click();
            return;
        }
        setPickError(null);
        setSource(next);
    };

    const pictureFile = async (current: ComingCard) => {
        const blob = await (await fetch(current.image)).blob();
        return new File([blob], current.filename, { type: 'image/jpeg' });
    };

    const copyWords = async (current: ComingCard) => {
        try {
            await navigator.clipboard.writeText(current.share_text);
            return true;
        } catch {
            return false;
        }
    };

    const download = async (current: ComingCard) => {
        const url = URL.createObjectURL(await pictureFile(current));
        const link = document.createElement('a');
        link.href = url;
        link.download = current.filename;
        document.body.appendChild(link);
        link.click();
        link.remove();
        setTimeout(() => URL.revokeObjectURL(url), 10_000);
    };

    // Phones get the share sheet, with the words copied for the caption:
    // WhatsApp drops the words when a picture comes with them. A desktop
    // browser has no sheet that takes files, so the card is saved instead.
    const onShare = async () => {
        if (!card || !ready) return;
        const copied = await copyWords(card);
        const picture = await pictureFile(card);
        if (navigator.canShare?.({ files: [picture] })) {
            try {
                await navigator.share({ files: [picture], text: card.share_text });
                if (copied) setNote({ choices, text: 'The words and link are copied too: paste them as your caption.' });
                return;
            } catch (err) {
                if (err instanceof Error && err.name === 'AbortError') return;
            }
        }
        await download(card);
        setNote({
            choices,
            text: copied
                ? 'Card saved. The words and link are copied: paste them when you post it.'
                : 'Card saved. Post it with the link to the event.',
        });
    };

    const onCopy = async () => {
        if (!card || !ready) return;
        const text = (await copyWords(card)) ? 'Copied. Paste it with your card.' : 'Your browser didn’t let us copy it.';
        setNote({ choices, text });
    };

    const noProfilePhoto = source === 'profile' && card && !card.used_photo && ready;

    if (typeof document === 'undefined') return null;
    return createPortal(
        <div className="fixed inset-0 z-50 overflow-y-auto bg-black/60 font-sans text-content-primary antialiased backdrop-blur-sm">
            <div className="flex min-h-full items-start justify-center p-4 py-10" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
                <div
                    ref={panelRef}
                    tabIndex={-1}
                    role="dialog"
                    aria-modal="true"
                    aria-labelledby={titleId}
                    className="w-full max-w-3xl rounded-[32px] bg-surface-base shadow-elevation-3 focus:outline-none"
                >
                    <div className="flex items-start justify-between gap-4 border-b border-line-strong p-6">
                        <div>
                            <h2 id={titleId} className="text-title-lg">
                                Tell your friends you’re coming
                            </h2>
                            <p className="mt-0.5 text-body-sm text-content-secondary">
                                A card for your status or story, for {eventTitle}.
                            </p>
                        </div>
                        <button
                            type="button"
                            onClick={onClose}
                            aria-label="Close"
                            className={`grid size-10 shrink-0 place-items-center rounded-full bg-surface-sunken ${FOCUS}`}
                        >
                            <X size={20} aria-hidden />
                        </button>
                    </div>

                    <div className="grid gap-6 p-6 md:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
                        {/* The preview, at the card's own shape. A story is held
                            narrower so the dialog still fits a laptop screen. */}
                        <div
                            className={`relative w-full justify-self-center overflow-hidden rounded-3xl bg-surface-sunken ${
                                shape === 'story' ? 'aspect-[9/16] max-w-[300px]' : 'aspect-[4/5]'
                            }`}
                        >
                            {card ? (
                                <img
                                    src={card.image}
                                    alt={`Your card: ${PHRASES.find((p) => p.value === phrase)?.label} ${eventTitle}`}
                                    className={`size-full object-cover transition-opacity ${ready ? '' : 'opacity-50'}`}
                                />
                            ) : (
                                <div aria-busy={loading} className="grid size-full place-items-center p-6 text-center text-body-sm text-content-muted">
                                    {loading ? 'Drawing your card…' : error}
                                </div>
                            )}
                        </div>

                        <div className="flex flex-col gap-5">
                            <div className="flex flex-col gap-2">
                                <Label id="coming-card-design">Design</Label>
                                <div role="radiogroup" aria-labelledby="coming-card-design" className="flex flex-wrap gap-2">
                                    {DESIGNS.map((d) => (
                                        <Choice key={d.value} selected={design === d.value} onClick={() => setDesign(d.value)}>
                                            {d.label}
                                        </Choice>
                                    ))}
                                </div>
                            </div>

                            <div className="flex flex-col gap-2">
                                <Label id="coming-card-phrase">What it says</Label>
                                <div role="radiogroup" aria-labelledby="coming-card-phrase" className="flex flex-wrap gap-2">
                                    {PHRASES.map((p) => (
                                        <Choice key={p.value} selected={phrase === p.value} onClick={() => setPhrase(p.value)}>
                                            {p.label}
                                        </Choice>
                                    ))}
                                </div>
                            </div>

                            <div className="flex flex-col gap-2">
                                <Label id="coming-card-shape">Size</Label>
                                <div role="radiogroup" aria-labelledby="coming-card-shape" className="flex flex-wrap gap-2">
                                    {SHAPES.map((p) => (
                                        <Choice key={p.value} selected={shape === p.value} onClick={() => setShape(p.value)}>
                                            {p.label}
                                        </Choice>
                                    ))}
                                </div>
                            </div>

                            <div className="flex flex-col gap-2">
                                <Label id="coming-card-photo">Photo</Label>
                                <div role="radiogroup" aria-labelledby="coming-card-photo" className="flex flex-wrap gap-2">
                                    {PHOTOS.map((p) => (
                                        <Choice key={p.value} selected={source === p.value} onClick={() => chooseSource(p.value)}>
                                            {p.label}
                                        </Choice>
                                    ))}
                                </div>
                                <input ref={fileRef} type="file" accept="image/jpeg,image/png,image/webp" className="hidden" onChange={onFile} />
                                {source === 'upload' && (
                                    <button
                                        type="button"
                                        onClick={() => fileRef.current?.click()}
                                        className={`inline-flex items-center gap-2 self-start rounded-full text-body-sm font-semibold underline underline-offset-4 ${FOCUS}`}
                                    >
                                        <ImagePlus size={16} aria-hidden /> Choose a different photo
                                    </button>
                                )}
                                {noProfilePhoto && (
                                    <p className="text-body-sm text-content-secondary">
                                        You haven’t added a profile photo yet, so your card shows your initial. Upload
                                        a photo instead, or add one in your settings.
                                    </p>
                                )}
                            </div>

                            <div className="flex flex-col gap-2">
                                <Label id="coming-card-colour">Colour</Label>
                                <div role="radiogroup" aria-labelledby="coming-card-colour" className="flex gap-3">
                                    {THEMES.map((t) => (
                                        <button
                                            key={t.value}
                                            type="button"
                                            role="radio"
                                            aria-checked={theme === t.value}
                                            aria-label={t.label}
                                            onClick={() => setTheme(t.value)}
                                            style={{ backgroundColor: t.colour }}
                                            className={`grid size-10 place-items-center rounded-full ${FOCUS} ${
                                                theme === t.value ? 'ring-[3px] ring-ink ring-offset-2 ring-offset-surface-base' : ''
                                            }`}
                                        >
                                            {theme === t.value && <Check size={18} color="#1C1916" aria-hidden />}
                                        </button>
                                    ))}
                                </div>
                            </div>

                            {error && (card || pickError) && (
                                <p role="alert" className="text-body-sm font-semibold text-red-700">
                                    {error}
                                </p>
                            )}

                            <div className="mt-auto flex flex-col gap-3">
                                <button
                                    type="button"
                                    onClick={onShare}
                                    disabled={!ready}
                                    className={`inline-flex h-14 w-full items-center justify-center gap-2 rounded-full bg-ink text-body-md-strong text-on-ink disabled:opacity-50 ${FOCUS}`}
                                >
                                    <Share2 size={18} aria-hidden /> Share my card
                                </button>
                                <div className="flex gap-3">
                                    <button
                                        type="button"
                                        onClick={() => card && ready && download(card)}
                                        disabled={!ready}
                                        className={`inline-flex h-12 flex-1 items-center justify-center gap-2 rounded-full border-[1.5px] border-ink text-body-sm font-semibold disabled:opacity-50 ${FOCUS}`}
                                    >
                                        <Download size={16} aria-hidden /> Save image
                                    </button>
                                    <button
                                        type="button"
                                        onClick={onCopy}
                                        disabled={!ready}
                                        className={`inline-flex h-12 flex-1 items-center justify-center gap-2 rounded-full border-[1.5px] border-ink text-body-sm font-semibold disabled:opacity-50 ${FOCUS}`}
                                    >
                                        <Copy size={16} aria-hidden /> Copy caption
                                    </button>
                                </div>
                                {note?.choices === choices && (
                                    <p aria-live="polite" className="text-center text-body-sm text-content-secondary">
                                        {note.text}
                                    </p>
                                )}
                            </div>
                        </div>
                    </div>
                </div>
            </div>
        </div>,
        document.body,
    );
};

export default ComingCardDialog;
