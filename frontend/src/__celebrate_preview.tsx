import { createRoot } from 'react-dom/client';
import { LazyMotion, domAnimation } from 'framer-motion';
import './index.css';
import DoneCelebration from './components/site/DoneCelebration';
const days = Number(new URLSearchParams(location.search).get('d') ?? 10);
createRoot(document.getElementById('root')!).render(
    <LazyMotion features={domAnimation}>
        <DoneCelebration open streak={days} onClose={() => {}} />
    </LazyMotion>,
);
