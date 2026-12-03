import { useEffect } from 'react';
import { AnimatePresence, m, useReducedMotion } from 'framer-motion';
import { X } from 'lucide-react';
import { EASE_OUT } from './motion';

/*
  The moment after "Mark as read": a short, quiet celebration over the page.
  The same choreography as the app's (mobile/src/components/DoneCelebration.tsx),
  to 06-user-flows.md flow 5 and the celebration rules in 09-design-principles.md
  (warm amber, 300–400ms movements, never blocking, always skippable):
  an amber disc settles in, one soft ring breathes out, a few sparks drift away,
  the words rise into place, and it leaves by itself or at a click or Escape.

  Eased, no springs. With "reduce motion" on, MotionRoot drops the transforms
  and only the fades remain; the sparks are left out altogether.
*/

const HOLD_MS = 2800;
const DISC = 168;

const SPARKS = [
    { angle: -90, color: 'bg-pop-lime', size: 10, delay: 0 },
    { angle: -40, color: 'bg-pop-pink', size: 8, delay: 0.06 },
    { angle: 10, color: 'bg-pop-sky', size: 9, delay: 0.03 },
    { angle: 55, color: 'bg-pop-lime', size: 7, delay: 0.09 },
    { angle: 110, color: 'bg-pop-pink', size: 9, delay: 0.02 },
    { angle: 160, color: 'bg-pop-sky', size: 8, delay: 0.07 },
    { angle: 205, color: 'bg-pop-lime', size: 9, delay: 0.04 },
    { angle: 250, color: 'bg-pop-pink', size: 7, delay: 0.1 },
];

type Props = {
    open: boolean;
    /** The streak after this reading; hidden when unknown. */
    streak: number | null;
    onClose: () => void;
};

const DoneCelebration = ({ open, streak, onClose }: Props) => {
    const still = useReducedMotion();

    useEffect(() => {
        if (!open) return;
        const timer = window.setTimeout(onClose, HOLD_MS);
        const onKey = (event: KeyboardEvent) => event.key === 'Escape' && onClose();
        window.addEventListener('keydown', onKey);
        return () => {
            window.clearTimeout(timer);
            window.removeEventListener('keydown', onKey);
        };
    }, [open, onClose]);

    return (
        <AnimatePresence>
            {open && (
                <m.div
                    role="status"
                    aria-live="polite"
                    onClick={onClose}
                    className="fixed inset-0 z-[60] flex cursor-pointer flex-col items-center justify-center gap-7 bg-[rgba(14,12,10,0.82)] p-6"
                    initial={{ opacity: 0 }}
                    animate={{ opacity: 1 }}
                    exit={{ opacity: 0, transition: { duration: 0.26, ease: EASE_OUT } }}
                    transition={{ duration: 0.24, ease: EASE_OUT }}
                >
                    {/* Clicking anywhere closes it too; this is the control a
                        keyboard or screen reader can find by name. */}
                    <button
                        type="button"
                        onClick={(event) => {
                            event.stopPropagation();
                            onClose();
                        }}
                        aria-label="Close celebration"
                        className="absolute right-4 top-4 inline-flex h-11 w-11 items-center justify-center rounded-full text-white/80 transition-colors hover:bg-white/10 hover:text-white focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-white"
                    >
                        <X size={22} aria-hidden />
                    </button>
                    <div className="relative flex items-center justify-center" style={{ width: DISC, height: DISC }}>
                        <m.div
                            aria-hidden
                            className="absolute inset-0 rounded-full bg-pop-amber"
                            initial={{ opacity: 0.45, scale: 1 }}
                            animate={{ opacity: 0, scale: 1.5 }}
                            transition={{ duration: 0.4, delay: 0.16, ease: EASE_OUT }}
                        />
                        <m.div
                            className="relative flex items-center justify-center rounded-full bg-pop-amber"
                            style={{ width: DISC, height: DISC }}
                            initial={{ opacity: 0, scale: 0.86 }}
                            animate={{ opacity: 1, scale: 1 }}
                            transition={{ duration: 0.38, delay: 0.04, ease: EASE_OUT }}
                        >
                            <m.img
                                src="/img/fire.webp"
                                alt=""
                                width={96}
                                height={96}
                                initial={{ opacity: 0, y: 14 }}
                                animate={{ opacity: 1, y: 0 }}
                                transition={{ duration: 0.38, delay: 0.04, ease: EASE_OUT }}
                            />
                        </m.div>
                        {!still &&
                            SPARKS.map((spark, i) => {
                                const rad = (spark.angle * Math.PI) / 180;
                                const from = DISC / 2 - 8;
                                const to = from + 58;
                                return (
                                    <m.span
                                        key={i}
                                        aria-hidden
                                        className={`absolute rounded-full ${spark.color}`}
                                        style={{ width: spark.size, height: spark.size }}
                                        initial={{ opacity: 0, x: Math.cos(rad) * from, y: Math.sin(rad) * from, scale: 1 }}
                                        animate={{
                                            opacity: [0, 1, 0],
                                            x: Math.cos(rad) * to,
                                            y: Math.sin(rad) * to,
                                            scale: 0.6,
                                        }}
                                        transition={{ duration: 0.4, delay: 0.22 + spark.delay, ease: EASE_OUT, times: [0, 0.15, 1] }}
                                    />
                                );
                            })}
                    </div>

                    <m.div
                        className="flex flex-col items-center gap-1.5 text-center"
                        initial={{ opacity: 0, y: 8 }}
                        animate={{ opacity: 1, y: 0 }}
                        transition={{ duration: 0.36, delay: 0.26, ease: EASE_OUT }}
                    >
                        <p className="text-[28px] font-extrabold leading-[34px] tracking-[-0.4px] text-white">Done for today</p>
                        {streak ? (
                            <p className="text-body-md-strong text-white/85">
                                {`Day ${streak} 🌱`}
                            </p>
                        ) : null}
                    </m.div>
                </m.div>
            )}
        </AnimatePresence>
    );
};

export default DoneCelebration;
