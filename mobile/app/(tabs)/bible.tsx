import { memo, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { BackHandler, FlatList, Pressable, Share, Text, View } from 'react-native';
import { useFocusEffect, useLocalSearchParams, useNavigationContainerRef, useRouter } from 'expo-router';
import * as Clipboard from 'expo-clipboard';
import Animated, { useAnimatedScrollHandler, useSharedValue, withTiming } from 'react-native-reanimated';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import {
  useBookmarks,
  useBooks,
  useChapterHighlights,
  useRecordChapterRead,
  useReference,
  useScripture,
  useSetHighlight,
  useToggleBookmark,
  useTranslations,
} from '../../src/api/queries';
import type { BibleBook, BibleVerse, HighlightColor } from '../../src/api/types';
import { BibleNavigator, isOldTestament } from '../../src/components/BibleNavigator';
import { Icon, type IconName } from '../../src/components/Icon';
import { useNavClearance } from '../../src/components/useNavClearance';
import { useAuth } from '../../src/state/auth';
import { useTokens } from '../../src/theme/ThemeProvider';
import { downloadTranslation, useDownloadState } from '../../src/state/bibleDownload';
import { useChrome } from '../../src/state/chrome';
import { copyWords, lastOf, plainVerse, redLetterParts, shareWords, verseLabel } from '../../src/data/scripture';
import { READER_THEMES, TEXT_SIZES, useReader } from '../../src/state/reader';
import { Object3D } from '../../src/ui/art';
import { POP_BG } from '../../src/ui/cards';
import { ChipRow, OptionRow } from '../../src/ui/inputs';
import { Press } from '../../src/ui/Press';
import { EmptyState, HEADER_GAP, OfflineBar, Sheet, Skeleton } from '../../src/ui/screen';
import {
  DURATION,
  HIGHLIGHT_COLORS,
  HIGHLIGHT_SWATCH,
  POP,
  type PopColour,
  type ReaderTokens,
} from '../../src/theme/tokens';
import { reportScriptureView } from '../../src/data/fums';

/** A chapter counts as read once it has been open this long. */
const READ_AFTER_MS = 10_000;

/**
 * The Bible reader.
 *
 * Free to read with no account. The reader keeps its own light, sepia or dark
 * theme, so the reading surface is coloured from `reader.tokens` rather than
 * from the app's classes; the sheets over it are app chrome and use the app's.
 *
 * A passage is found by address (`/bible/lookup/?book=John&chapter=3`): the
 * reader knows "John 3", not a chapter id, and so does every link into it.
 * Other screens open a passage with `book` + `chapter` (+ `verse`, + `to` for
 * the last verse of a range), or with `passage` when all they hold is the
 * words of a reference. `returnTo` names the screen that sent them, so back
 * goes there rather than to Today.
 */
export default function BibleScreen() {
  const router = useRouter();
  const rootNavigation = useNavigationContainerRef();
  const insets = useSafeAreaInsets();
  const navClearance = useNavClearance(24);
  const { navHidden } = useChrome();
  const { isGuest } = useAuth();
  const reader = useReader();
  const tok = reader.tokens;

  const { book, chapter } = reader;
  /** The translation a link asked for. Only for that visit: it is not a choice. */
  const [linked, setLinked] = useState<string | undefined>(undefined);
  const translations = useTranslations();
  // The one last picked, unless it has since been withdrawn.
  const picked =
    reader.translation && translations.data?.every((t) => t.code !== reader.translation)
      ? undefined
      : (reader.translation ?? undefined);
  // Undefined means "the server's default translation".
  const translation = linked ?? picked;
  /** The verses a link or a search asked for: scrolled to and marked. */
  const [focus, setFocus] = useState<{ start: number; end: number } | null>(null);
  /** The screen that linked here, until the reader leaves this tab. */
  const [returnTo, setReturnTo] = useState<string | null>(null);
  const [selected, setSelected] = useState<BibleVerse | null>(null);
  const [navigator, setNavigator] = useState<'closed' | 'books' | 'search'>('closed');
  const [sheet, setSheet] = useState<'translation' | 'text' | null>(null);

  const passage = useScripture(book, chapter, translation);
  // NLT, NKJV and The Message (API.Bible): on the web, each time a chapter is
  // on screen it is reported for fair use: when it loads, when the tab comes
  // back into focus, and when the book picker or search closes over it again.
  // Nothing happens on a phone or for other translations.
  const fumsToken = passage.data?.fums_token;
  const chapterOnScreen = navigator === 'closed';
  useFocusEffect(
    useCallback(() => {
      if (chapterOnScreen) reportScriptureView(fumsToken);
    }, [fumsToken, chapterOnScreen]),
  );
  const books = useBooks();
  const bookmarks = useBookmarks(!isGuest);

  const verses = passage.data?.verses ?? [];
  const bookName = passage.data?.book_name ?? book;
  const translationCode = passage.data?.translation?.code ?? translation ?? '';
  // The translation asked for, from the list: what a failed chapter was in.
  const chosen = (translations.data ?? []).find((t) => t.code === (translation ?? translationCode));
  const readOnline = chosen?.source_type === 'remote';

  const open = useCallback(
    (nextBook: string, nextChapter: number, verse?: number, endVerse?: number) => {
      reader.setPosition(nextBook, nextChapter);
      setFocus(verse ? { start: verse, end: Math.max(verse, endVerse ?? verse) } : null);
      setSelected(null);
      setNavigator('closed');
    },
    [reader],
  );

  // ── Links in from other screens ─────────────────────────────────────────
  const params = useLocalSearchParams<{
    book?: string;
    chapter?: string;
    verse?: string;
    to?: string;
    passage?: string;
    returnTo?: string;
    /**
     * The translation the link means, e.g. "KJV" from a verse kept in it.
     * A highlight belongs to one translation's verse, so opening it in another
     * would show the words without it. Absent: the one the reader last picked.
     */
    translation?: string;
    /** Makes a repeat of the same link a new one, so it lands again. */
    at?: string;
  }>();
  const referred = useReference(params.passage);
  /** The link last acted on, so re-rendering does not drag the reader back to it. */
  const applied = useRef('');

  useEffect(() => {
    const address =
      params.book && params.chapter
        ? `${params.book}|${params.chapter}|${params.verse}|${params.to}|${params.translation}|${params.returnTo}|${params.at}`
        : '';
    if (address && address !== applied.current) {
      applied.current = address;
      setLinked(params.translation || undefined);
      open(
        params.book as string,
        Number(params.chapter) || 1,
        Number(params.verse) || undefined,
        Number(params.to) || undefined,
      );
      setReturnTo(params.returnTo || null);
      return;
    }
    const found = referred.data;
    const key = `p:${params.passage}|${params.translation}|${params.returnTo}|${params.at}`;
    if (params.passage && found && key !== applied.current) {
      applied.current = key;
      setLinked(params.translation || undefined);
      open(found.book, found.chapter, found.start_verse ?? undefined, found.end_verse ?? undefined);
      setReturnTo(params.returnTo || null);
      return;
    }
    // A link to the Bible itself, with no passage: only the way back is new.
    const bare = `r:${params.returnTo}|${params.at}`;
    if (!params.book && !params.passage && params.returnTo && bare !== applied.current) {
      applied.current = bare;
      setReturnTo(params.returnTo);
    }
  }, [
    params.book,
    params.chapter,
    params.verse,
    params.to,
    params.passage,
    params.translation,
    params.returnTo,
    params.at,
    referred.data,
    open,
  ]);

  /**
   * Back to the screen that linked here. If it is still under the tabs, pop
   * to it so the stack does not grow a second copy; otherwise open it again.
   */
  const goBackToSource = useCallback(() => {
    if (!returnTo) return;
    setReturnTo(null);
    const name = returnTo.replace(/^\//, '').split('?')[0];
    const routes = rootNavigation.getRootState()?.routes ?? [];
    if (routes.slice(0, -1).some((route) => route.name === name)) router.dismissTo(returnTo as never);
    else router.push(returnTo as never);
  }, [returnTo, rootNavigation, router]);

  // ── Previous and next, across books ─────────────────────────────────────
  const { previous, next, current } = useMemo(
    () => neighbours(books.data ?? [], book, chapter),
    [books.data, book, chapter],
  );

  // ── Reading history ─────────────────────────────────────────────────────
  const record = useRecordChapterRead();
  const recorded = useRef(new Set<string>());
  const chapterId = verses[0]?.chapter ?? undefined;

  const recordRead = record.mutate;
  useFocusEffect(
    useCallback(() => {
      if (isGuest || !chapterId || recorded.current.has(chapterId)) return;
      // Flicking past a chapter is not reading it. Tied to focus because a
      // tab left behind stays mounted, and its timers keep running.
      const timer = setTimeout(() => {
        recorded.current.add(chapterId);
        recordRead(chapterId);
      }, READ_AFTER_MS);
      return () => clearTimeout(timer);
    }, [chapterId, isGuest, recordRead]),
  );

  // ── The nav tucks away while reading ────────────────────────────────────
  const lastY = useSharedValue(0);
  const onScroll = useAnimatedScrollHandler(
    {
      onScroll: (e) => {
        const y = e.contentOffset.y;
        const dy = y - lastY.value;
        // An 8px dead zone stops the nav flickering on small jitters.
        if (dy > 8 && y > 40) {
          navHidden.value = withTiming(1, { duration: DURATION.slow });
          lastY.value = y;
        } else if (dy < -8) {
          navHidden.value = withTiming(0, { duration: DURATION.slow });
          lastY.value = y;
        }
      },
    },
    [],
  );

  useFocusEffect(
    useCallback(() => {
      // Hardware back closes the book picker before it leaves the tab, and
      // leaves for the screen that linked here, if one did.
      const sub = BackHandler.addEventListener('hardwareBackPress', () => {
        if (navigator !== 'closed') {
          setNavigator('closed');
          return true;
        }
        if (returnTo) {
          goBackToSource();
          return true;
        }
        return false;
      });
      return () => {
        sub.remove();
        // Leaving the reader must always bring the nav back.
        navHidden.value = withTiming(0, { duration: DURATION.base });
      };
    }, [navigator, navHidden, returnTo, goBackToSource]),
  );

  // Once the reader leaves this tab by any other way, back is the tab's own again.
  useFocusEffect(useCallback(() => () => setReturnTo(null), []));

  // ── Jump to the verse a link asked for ──────────────────────────────────
  const list = useRef<FlatList<BibleVerse>>(null);
  useEffect(() => {
    list.current?.scrollToOffset({ offset: 0, animated: false });
    navHidden.value = withTiming(0, { duration: DURATION.base });
    if (!focus || verses.length === 0) return;
    // The row holding the verse: in a joined block (1-3) that is not its first number.
    const index = verses.findIndex((v) => v.number <= focus.start && lastOf(v) >= focus.start);
    if (index > 0) {
      // After layout, or the list has no row heights to scroll by.
      const timer = setTimeout(
        () => list.current?.scrollToIndex({ index, animated: true, viewOffset: 16 }),
        250,
      );
      return () => clearTimeout(timer);
    }
    // Keyed on the chapter, not on `verses`: that is a new array every render.
  }, [chapterId, focus]);

  // ── Verse actions ───────────────────────────────────────────────────────
  const toggleBookmark = useToggleBookmark();
  const savedAs = useMemo(() => {
    const map = new Map<string, string>();
    for (const mark of bookmarks.data ?? []) if (mark.verse) map.set(mark.verse, mark.id);
    return map;
  }, [bookmarks.data]);

  const highlights = useChapterHighlights(chapterId, !isGuest);
  /** Shown over the text for a few seconds when a highlight did not save. */
  const [markFailed, setMarkFailed] = useState(false);
  const setHighlight = useSetHighlight({ onError: () => setMarkFailed(true) });
  /** Verse id → its highlight colour, for this chapter. */
  const marked = useMemo(() => {
    const map = new Map<string, HighlightColor>();
    for (const h of highlights.data ?? []) map.set(h.verse, h.color);
    return map;
  }, [highlights.data]);

  useEffect(() => {
    if (!markFailed) return;
    const timer = setTimeout(() => setMarkFailed(false), 5000);
    return () => clearTimeout(timer);
  }, [markFailed]);

  const [copied, setCopied] = useState(false);
  useEffect(() => setCopied(false), [selected]);

  // Both are made from the verse already on screen, with no request: sharing
  // and copying work with no signal, and cost a teen no data.
  const licence = passage.data?.translation;

  const onShare = useCallback(() => {
    if (!selected) return;
    const message = shareWords(
      {
        text: selected.text,
        reference: selected.reference,
        code: translationCode,
        book,
        chapter,
        verse: selected.number,
        end: lastOf(selected),
      },
      licence,
    );
    Share.share({ message }).catch(() => {});
  }, [selected, translationCode, book, chapter, licence]);

  const onCopy = useCallback(async () => {
    if (!selected) return;
    await Clipboard.setStringAsync(
      copyWords(
        { text: selected.text, reference: selected.reference, code: translationCode },
        licence,
      ),
    );
    setCopied(true);
  }, [selected, translationCode, licence]);

  const onSave = useCallback(() => {
    if (!selected) return;
    if (isGuest) {
      // Keeping a verse needs somewhere to keep it.
      setSelected(null);
      router.push('/sign-up');
      return;
    }
    toggleBookmark.mutate({ verseId: selected.id, bookmarkId: savedAs.get(selected.id) });
  }, [selected, isGuest, router, toggleBookmark, savedAs]);

  /**
   * Highlight the chosen verse, or clear it by tapping its colour again. The
   * sheet closes so the teen sees the stroke land on the page; it is drawn
   * before the server answers.
   */
  const onHighlight = useCallback(
    (color: HighlightColor) => {
      if (!selected) return;
      setSelected(null);
      if (isGuest) {
        router.push('/sign-up');
        return;
      }
      setMarkFailed(false);
      setHighlight.mutate({
        verseId: selected.id,
        chapterId: selected.chapter ?? undefined,
        color: marked.get(selected.id) === color ? null : color,
      });
    },
    [selected, isGuest, router, setHighlight, marked],
  );

  const onClearHighlight = useCallback(() => {
    if (!selected) return;
    setSelected(null);
    setMarkFailed(false);
    setHighlight.mutate({ verseId: selected.id, chapterId: selected.chapter ?? undefined, color: null });
  }, [selected, setHighlight]);

  // ── Rows ────────────────────────────────────────────────────────────────
  const stateOf = useCallback(
    (verse: BibleVerse): VerseState =>
      selected?.id === verse.id
        ? 'selected'
        : focus && verse.number <= focus.end && lastOf(verse) >= focus.start
          ? 'focus'
          : 'plain',
    [selected, focus],
  );
  /**
   * Which wash a verse sits in, so neighbours in the same one join into a
   * single band: a passage opened from the devotional reads as one block, not
   * a stack of separate cards. The teen's own highlight wins over the passage
   * wash, as it does in the row; a chosen verse stands alone.
   */
  const bandOf = useCallback(
    (verse: BibleVerse | undefined): string | null => {
      if (!verse) return null;
      const state = stateOf(verse);
      if (state === 'selected') return null;
      const mark = marked.get(verse.id);
      if (mark) return `mark:${mark}`;
      return state === 'focus' ? 'focus' : null;
    },
    [stateOf, marked],
  );
  const renderVerse = useCallback(
    ({ item, index }: { item: BibleVerse; index: number }) => {
      const band = bandOf(item);
      return (
        <VerseRow
          verse={item}
          state={stateOf(item)}
          joinUp={!!band && bandOf(verses[index - 1]) === band}
          joinDown={!!band && bandOf(verses[index + 1]) === band}
          saved={savedAs.has(item.id)}
          mark={marked.get(item.id)}
          fontSize={reader.fontSize}
          tok={tok}
          onPress={setSelected}
        />
      );
    },
    [verses, bandOf, stateOf, savedAs, marked, reader.fontSize, tok],
  );

  const header = (
    <View className="gap-4">
      {isGuest && (
        <View
          className="flex-row items-center gap-2 rounded-full py-2.5 pl-3 pr-3.5"
          style={{ backgroundColor: tok.sunken }}
        >
          <Icon name="book" size={18} color={tok.text2} />
          <Text className="flex-1 font-ui-sb text-[12px] leading-4" style={{ color: tok.text2 }}>
            The Bible is always free to read. No account needed.
          </Text>
        </View>
      )}
      <ChapterHero
        eyebrow={current ? `${isOldTestament(current) ? 'Old' : 'New'} Testament · ${bookName}` : bookName}
        chapter={chapter}
        verses={verses}
      />
    </View>
  );

  const footer = (
    <View className="gap-4">
      {/* A licensed translation's copyright line is a condition of showing it. */}
      {licence?.attribution_required && !!licence.copyright_notice && (
        <Text className="font-ui text-[12px] leading-4" style={{ color: tok.text3 }}>
          {licence.copyright_notice}
        </Text>
      )}
      <View className="flex-row gap-3">
        {previous ? (
          <ChapterPill place={previous} direction="previous" tok={tok} onPress={open} />
        ) : (
          <View className="flex-1" />
        )}
        {next ? (
          <ChapterPill place={next} direction="next" tok={tok} onPress={open} />
        ) : (
          <View className="flex-1" />
        )}
      </View>
    </View>
  );

  if (navigator !== 'closed') {
    return (
      <BibleNavigator
        books={books.data ?? []}
        loading={books.isPending}
        currentBook={book}
        currentChapter={chapter}
        translation={translation}
        startInSearch={navigator === 'search'}
        onPick={open}
        onClose={() => setNavigator('closed')}
      />
    );
  }

  const offline = passage.isError && !!passage.data;
  const contentStyle = {
    gap: VERSE_GAP,
    paddingHorizontal: 20,
    // Room for the notebook that breaks out of the top of the chapter card.
    paddingTop: 24,
    paddingBottom: navClearance,
  };

  return (
    <View className="flex-1" style={{ backgroundColor: tok.bg }}>
      {/* ── Reader bar ──────────────────────────────────────────────────── */}
      <View
        className="flex-row items-center gap-2 px-5 pb-2"
        style={{ paddingTop: insets.top + HEADER_GAP }}
      >
        {returnTo && (
          <BarButton icon="chevronLeft" label="Back to the devotional" tok={tok} onPress={goBackToSource} />
        )}
        <Press
          onPress={() => setNavigator('books')}
          accessibilityLabel={`Choose a book. Now reading ${bookName} ${chapter}`}
          className="h-11 shrink flex-row items-center gap-1 rounded-full pl-[18px] pr-3"
          style={{ backgroundColor: tok.ink }}
        >
          <Text
            numberOfLines={1}
            className="shrink font-ui-sb text-[16px] leading-6"
            style={{ color: tok.onInk }}
          >
            {bookName} {chapter}
          </Text>
          <Icon name="chevronDown" size={20} color={tok.onInk} />
        </Press>

        {!!translationCode && (
          <Press
            onPress={() => setSheet('translation')}
            accessibilityLabel={`Translation: ${translationCode}. Change`}
            className="h-11 items-center justify-center rounded-full px-4"
            style={{ backgroundColor: tok.sunken }}
          >
            <Text className="font-ui-sb text-[14px] leading-5" style={{ color: tok.text1 }}>
              {translationCode}
            </Text>
          </Press>
        )}

        <View className="flex-1" />

        <BarButton icon="text" label="Text size and theme" tok={tok} onPress={() => setSheet('text')} />
        <BarButton icon="search" label="Search the Bible" tok={tok} onPress={() => setNavigator('search')} />
      </View>

      {offline && <OfflineBar />}
      {markFailed && (
        <View
          accessibilityLiveRegion="polite"
          className="mx-5 mb-2 rounded-xl px-4 py-2.5"
          style={{ backgroundColor: tok.sunken }}
        >
          <Text className="font-ui-md text-[14px] leading-5 text-feedback-error">
            That highlight did not save. Check your connection and try again.
          </Text>
        </View>
      )}

      {/* ── The text ────────────────────────────────────────────────────── */}
      {!reader.ready || passage.isPending ? (
        <View style={contentStyle}>
          <Skeleton height={124} radius={28} />
          {[320, 320, 280, 320, 240, 320, 320, 200, 320, 260].map((w, i) => (
            <Skeleton key={i} width={`${(w / 320) * 100}%`} height={16} radius={8} />
          ))}
        </View>
      ) : passage.isError && !passage.data ? (
        <View className="flex-1 justify-center">
          <EmptyState
            drawing="sitting"
            message={
              readOnline
                ? `${chosen?.code} is read online, so it needs a connection. Try again, or switch to a translation kept on this phone.`
                : 'We couldn’t load this chapter. Check your connection, then try again.'
            }
            actionLabel="Try again"
            onAction={() => passage.refetch()}
          />
        </View>
      ) : verses.length === 0 ? (
        // A real address whose text has not been added yet: not an error.
        <View className="flex-1 justify-center">
          <EmptyState
            drawing="reading"
            message={`${bookName} ${chapter} is not here in ${translationCode || 'this translation'} yet. Try another translation or chapter.`}
            actionLabel="Choose a book"
            onAction={() => setNavigator('books')}
          />
        </View>
      ) : (
        /* Virtualised: Psalm 119 is 176 verses, and this has to stay smooth on
           cheap Android phones. Row heights follow the text size, so nothing
           here assumes a fixed one. */
        <Animated.FlatList
          ref={list as never}
          data={verses}
          keyExtractor={keyOfVerse}
          renderItem={renderVerse}
          ListHeaderComponent={header}
          ListFooterComponent={footer}
          onScroll={onScroll}
          scrollEventThrottle={16}
          showsVerticalScrollIndicator={false}
          contentContainerStyle={contentStyle}
          initialNumToRender={12}
          maxToRenderPerBatch={8}
          windowSize={7}
          onScrollToIndexFailed={({ index, averageItemLength }) =>
            // The row is not measured yet; get near it, which measures it.
            list.current?.scrollToOffset({ offset: index * averageItemLength, animated: true })
          }
        />
      )}

      {/* ── Verse actions ───────────────────────────────────────────────── */}
      <Sheet visible={!!selected} onClose={() => setSelected(null)}>
        {selected && (
          <View className="w-full gap-4 pt-2">
            <Text
              accessibilityRole="header"
              className="font-ui-xb text-[24px] leading-8 tracking-[-0.36px] text-ink-1"
            >
              {selected.reference}
            </Text>
            <Text numberOfLines={2} className="font-ui text-[16px] leading-6 text-ink-2">
              “{plainVerse(selected.text)}”
            </Text>
            <View className="flex-row gap-3">
              <ActionTile colour="violet" icon="shareUp" label="Share" onPress={onShare} />
              {selected.can_mark !== false && (
                <ActionTile
                  colour="amber"
                  icon="bookmark"
                  filled={savedAs.has(selected.id)}
                  label={savedAs.has(selected.id) ? 'Saved' : 'Save'}
                  onPress={onSave}
                />
              )}
              <ActionTile
                colour="sky"
                icon={copied ? 'check' : 'copy'}
                label={copied ? 'Copied' : 'Copy'}
                onPress={onCopy}
              />
            </View>
            {toggleBookmark.isError && (
              <Text
                accessibilityLiveRegion="polite"
                className="font-ui-md text-[14px] leading-5 text-feedback-error"
              >
                That did not save. Check your connection and tap again.
              </Text>
            )}
            {selected.can_mark === false ? (
              // A licensed verse with no match in the self-hosted text: there is
              // no verse to attach a bookmark or highlight to.
              <Text className="font-ui text-[14px] leading-5 text-ink-2">
                This verse can be shared and copied, but not saved or highlighted in{' '}
                {translationCode}.
              </Text>
            ) : (
              <HighlightPicker
                current={marked.get(selected.id)}
                onPick={onHighlight}
                onClear={onClearHighlight}
              />
            )}
          </View>
        )}
      </Sheet>

      {/* ── Translation ─────────────────────────────────────────────────── */}
      <Sheet visible={sheet === 'translation'} onClose={() => setSheet(null)}>
        <View className="w-full gap-3 pt-2">
          <SheetTitle>Translation</SheetTitle>
          {(translations.data ?? []).map((t) => (
            <OptionRow
              key={t.id}
              title={t.code}
              detail={t.source_type === 'remote' ? `${t.name} · needs a connection` : t.name}
              selected={t.code === translationCode}
              onPress={() => {
                setLinked(undefined);
                reader.setTranslation(t.code);
                setSheet(null);
              }}
            />
          ))}
          {translations.isPending && <Skeleton height={60} radius={20} />}
          {translations.isError && (
            <Text className="font-ui text-[14px] leading-5 text-ink-2">
              We couldn’t load the list of translations. Close this and try again.
            </Text>
          )}
          <KeepOnPhone
            translation={(translations.data ?? []).find((t) => t.code === translationCode)}
          />
        </View>
      </Sheet>

      {/* ── Text size and theme ─────────────────────────────────────────── */}
      <Sheet visible={sheet === 'text'} onClose={() => setSheet(null)}>
        <View className="w-full gap-3 pt-2">
          <SheetTitle>Text size</SheetTitle>
          <ChipRow
            wrap
            options={TEXT_SIZES.map((size) => ({ value: String(size.value), label: size.label }))}
            value={String(reader.fontSize)}
            onChange={(value) => reader.setFontSize(Number(value))}
          />
          <View className="h-1" />
          <SheetTitle>Theme</SheetTitle>
          <ChipRow wrap options={READER_THEMES} value={reader.theme} onChange={reader.setTheme} />
        </View>
      </Sheet>
    </View>
  );
}

const keyOfVerse = (v: BibleVerse) => v.id;

// ─── Pieces ────────────────────────────────────────────────────────────────

/**
 * "Keep WEB on this phone": fetch the whole translation for reading offline.
 *
 * Offered only where the translation's licence allows it. A licensed text may
 * often be read online and not stored, and the server refuses the download in
 * that case anyway; not showing the button is kinder than showing one that
 * fails.
 */
function KeepOnPhone({
  translation,
}: {
  translation: { code: string; is_offline_capable?: boolean } | undefined;
}) {
  const state = useDownloadState(translation?.code);
  if (!translation?.is_offline_capable) return null;

  const { code } = translation;

  if (state.status === 'saved') {
    return (
      <View className="w-full flex-row items-center gap-3 rounded-xl bg-green-tonal p-4">
        <Icon name="check" size={20} color={POP.green} />
        <Text className="flex-1 font-ui-sb text-[14px] leading-5 text-ink-1">
          All of {code} is on this phone. It opens with no signal.
        </Text>
      </View>
    );
  }

  if (state.status === 'fetching' || state.status === 'saving') {
    const saving = state.status === 'saving';
    return (
      <View
        accessible
        accessibilityRole="progressbar"
        accessibilityLabel={saving ? `Saving ${code}` : `Downloading ${code}`}
        accessibilityValue={saving ? { min: 0, max: state.total, now: state.done } : undefined}
        accessibilityState={{ busy: true }}
        className="w-full gap-2 rounded-xl bg-surf-sunken p-4"
      >
        <Text className="font-ui-sb text-[14px] leading-5 text-ink-1">
          {saving
            ? `Saving ${code}: ${state.done} of ${state.total} books`
            : `Downloading ${code}…`}
        </Text>
        <View className="h-1.5 w-full overflow-hidden rounded-full bg-line">
          <View
            className="h-full rounded-full bg-ink"
            // The download has no running total to show, so the bar waits at a
            // sliver until there are books to count.
            style={{ width: saving ? `${Math.round((state.done / state.total) * 100)}%` : '4%' }}
          />
        </View>
        <Text className="font-ui-md text-[12px] leading-4 text-ink-3">
          You can close this and keep reading. It carries on.
        </Text>
      </View>
    );
  }

  const stopped = state.status === 'stopped';
  return (
    <View className="w-full gap-3 rounded-xl bg-surf-sunken p-4">
      <View className="gap-0.5">
        <Text className="font-ui-sb text-[16px] leading-6 text-ink-1">Keep {code} on this phone</Text>
        <Text className="font-ui text-[14px] leading-5 text-ink-2">
          {stopped
            ? state.message
            : 'Read any chapter with no signal. One download of about 2 MB, best on Wi-Fi.'}
        </Text>
      </View>
      <Press
        onPress={() => downloadTranslation(code)}
        accessibilityLabel={stopped ? `Try saving ${code} again` : `Save all of ${code} to this phone`}
        className="h-11 items-center justify-center self-start rounded-full bg-ink px-5"
      >
        <Text className="font-ui-sb text-[14px] leading-5 text-on-ink">
          {stopped ? 'Try again' : 'Save to this phone'}
        </Text>
      </Press>
    </View>
  );
}

function SheetTitle({ children }: { children: string }) {
  return (
    <Text
      accessibilityRole="header"
      className="font-ui-b text-[20px] leading-7 tracking-[-0.2px] text-ink-1"
    >
      {children}
    </Text>
  );
}

/** A round button in the reader bar, coloured by the reader's theme. */
function BarButton({
  icon,
  label,
  tok,
  onPress,
}: {
  icon: IconName;
  label: string;
  tok: ReaderTokens;
  onPress: () => void;
}) {
  return (
    <Press
      onPress={onPress}
      accessibilityLabel={label}
      className="h-11 w-11 items-center justify-center rounded-full"
      style={{ backgroundColor: tok.sunken }}
    >
      <Icon name={icon} size={20} color={tok.text1} />
    </Press>
  );
}

/**
 * The card that opens a chapter. A colour block, so it looks the same in
 * every reader theme.
 */
const ChapterHero = memo(function ChapterHero({
  eyebrow,
  chapter,
  verses,
}: {
  eyebrow: string;
  chapter: number;
  verses: BibleVerse[];
}) {
  // A teen's reading pace, never less than a minute.
  const words = verses.reduce((sum, v) => sum + v.text.split(/\s+/).length, 0);
  const minutes = Math.max(1, Math.round(words / 200));
  // Verses, not rows: The Message joins them into blocks, and Lamentations 3
  // in 22 blocks still has 66 verses.
  const count = verses.reduce((most, v) => Math.max(most, lastOf(v)), 0) || verses.length;
  return (
    <View className="w-full gap-1 rounded-3xl bg-pop-lime p-5">
      <Text
        numberOfLines={1}
        className="pr-24 font-ui-md text-[12px] uppercase leading-4 tracking-[0.96px] text-pop-on"
      >
        {eyebrow}
      </Text>
      <Text
        accessibilityRole="header"
        className="font-ui-xb text-[40px] leading-[48px] tracking-[-1.2px] text-pop-on"
      >
        Chapter {chapter}
      </Text>
      <Text className="font-ui-sb text-[14px] leading-5 text-pop-on">
        {count} {count === 1 ? 'verse' : 'verses'} · about {minutes}{' '}
        {minutes === 1 ? 'minute' : 'minutes'}
      </Text>
      <View pointerEvents="none" style={{ position: 'absolute', right: -6, top: -22 }}>
        <Object3D name="notebook" size={104} />
      </View>
    </View>
  );
});

/** Space between verses. A band of joined verses paints across it. */
const VERSE_GAP = 16;
/** How far a wash reaches past the words, without moving them. */
const WASH_X = 8;
const WASH_Y = 4;

type VerseState = 'plain' | 'selected' | 'focus';

/**
 * The wash behind a highlighted or focused verse. Joined to the verse above
 * or below in the same wash, it squares that edge off and, downwards, paints
 * across the gap between them, so a run of verses is one band. Negative
 * margins carry the colour past the text; the words themselves never move.
 */
function washStyle(color: string, radius: number, joinUp: boolean, joinDown: boolean) {
  return {
    backgroundColor: color,
    marginHorizontal: -WASH_X,
    paddingHorizontal: WASH_X,
    marginTop: joinUp ? 0 : -WASH_Y,
    paddingTop: joinUp ? 0 : WASH_Y,
    marginBottom: joinDown ? -VERSE_GAP : -WASH_Y,
    paddingBottom: joinDown ? VERSE_GAP : WASH_Y,
    borderTopLeftRadius: joinUp ? 0 : radius,
    borderTopRightRadius: joinUp ? 0 : radius,
    borderBottomLeftRadius: joinDown ? 0 : radius,
    borderBottomRightRadius: joinDown ? 0 : radius,
  };
}

/**
 * One verse. Memoised so that choosing a verse re-renders the two rows whose
 * state changed, not the whole chapter.
 */
const VerseRow = memo(function VerseRow({
  verse,
  state,
  joinUp,
  joinDown,
  saved,
  mark,
  fontSize,
  tok,
  onPress,
}: {
  verse: BibleVerse;
  /** `selected` has its action sheet open; `focus` is where a link landed. */
  state: VerseState;
  /** The verse above / below is in the same wash: join into one band. */
  joinUp: boolean;
  joinDown: boolean;
  saved: boolean;
  /** The teen's own highlight on this verse, if any. */
  mark?: HighlightColor;
  fontSize: number;
  tok: ReaderTokens;
  onPress: (verse: BibleVerse) => void;
}) {
  const lineHeight = Math.round(fontSize * (30 / 18));
  const selected = state === 'selected';
  return (
    <Pressable
      onPress={() => onPress(verse)}
      accessibilityRole="button"
      // The address first, then the words (09-design-principles.md).
      accessibilityLabel={`${verse.reference}${saved ? ', saved' : ''}${
        mark ? `, highlighted ${mark}` : ''
      }. ${plainVerse(verse.text)}`}
      accessibilityHint="Opens share, save, copy and highlight"
      accessibilityState={{ selected }}
      style={
        selected
          ? { backgroundColor: POP.amber, borderRadius: 20, padding: 12 }
          : mark
            ? washStyle(tok.marks[mark], 10, joinUp, joinDown)
            : state === 'focus'
              ? washStyle(tok.highlight, 12, joinUp, joinDown)
              : undefined
      }
    >
      <Text
        style={{
          fontFamily: 'Lora_400Regular',
          fontSize,
          lineHeight,
          color: selected ? POP.on : tok.text1,
        }}
      >
        <Text
          style={{
            fontFamily: 'Inter_500Medium',
            fontSize: Math.round(fontSize * (12 / 18)),
            lineHeight,
            color: selected ? POP.on : tok.text3,
          }}
        >
          {verseLabel(verse)}
          {'  '}
        </Text>
        {/* The words of Jesus in red. On the amber of a chosen verse the red
            is darkened so it still reads. */}
        {redLetterParts(verse.text).map((part, i) =>
          part.red ? (
            <Text key={i} style={{ color: selected ? '#8F1D14' : tok.christ }}>
              {part.text}
            </Text>
          ) : (
            part.text
          ),
        )}
      </Text>
    </Pressable>
  );
});

const COLOUR_NAMES: Record<HighlightColor, string> = {
  yellow: 'Yellow',
  green: 'Green',
  blue: 'Blue',
  pink: 'Pink',
};

/**
 * Four colours and, once a verse has one, a way to take it off. The colours
 * carry no meaning (`08-bible-experience.md` §3); tapping the one already on
 * the verse clears it too, so a second tap undoes a first.
 */
function HighlightPicker({
  current,
  onPick,
  onClear,
}: {
  current: HighlightColor | undefined;
  onPick: (color: HighlightColor) => void;
  onClear: () => void;
}) {
  const tokens = useTokens();
  return (
    <View className="w-full gap-2">
      <View className="flex-row items-baseline justify-between">
        <Text className="font-ui-sb text-[16px] leading-6 text-ink-1">Highlight</Text>
        {current && (
          <Text className="font-ui-md text-[12px] leading-4 text-ink-3">Tap it again to remove</Text>
        )}
      </View>
      <View className="flex-row gap-3">
        {HIGHLIGHT_COLORS.map((color) => {
          const on = current === color;
          return (
            <Press
              key={color}
              onPress={() => onPick(color)}
              accessibilityRole="button"
              accessibilityLabel={
                on ? `${COLOUR_NAMES[color]}, on. Tap to remove` : `Highlight ${COLOUR_NAMES[color]}`
              }
              accessibilityState={{ selected: on }}
              className="h-11 flex-1 items-center justify-center rounded-full"
              style={{
                backgroundColor: HIGHLIGHT_SWATCH[color],
                // The swatches are the same in both app themes, so the ring is
                // the swatch's own dark, not the theme's ink.
                borderWidth: on ? 2 : 0,
                borderColor: POP.on,
              }}
            >
              {on && <Icon name="check" size={20} color={POP.on} />}
            </Press>
          );
        })}
        {current && (
          <Press
            onPress={onClear}
            accessibilityLabel="Remove highlight"
            className="h-11 w-11 items-center justify-center rounded-full bg-surf-sunken"
          >
            <Icon name="close" size={20} color={tokens.text1} />
          </Press>
        )}
      </View>
    </View>
  );
}

/** Share, Save, Copy: a colour tile with a dark round icon. */
function ActionTile({
  colour,
  icon,
  label,
  filled,
  onPress,
}: {
  colour: PopColour;
  icon: IconName;
  label: string;
  filled?: boolean;
  onPress: () => void;
}) {
  return (
    <Press
      onPress={onPress}
      accessibilityLabel={label}
      className={`flex-1 gap-3 rounded-2xl p-4 ${POP_BG[colour]}`}
    >
      {/* Always dark with a light icon: the tile's colour does not change with the theme. */}
      <View className="h-10 w-10 items-center justify-center rounded-full bg-pop-on">
        <Icon name={icon} size={20} color="#FDFAF5" filled={filled} />
      </View>
      <Text className="font-ui-sb text-[16px] leading-6 text-pop-on">{label}</Text>
    </Press>
  );
}

interface Place {
  book: string;
  chapter: number;
  label: string;
}

function ChapterPill({
  place,
  direction,
  tok,
  onPress,
}: {
  place: Place;
  direction: 'previous' | 'next';
  tok: ReaderTokens;
  onPress: (book: string, chapter: number) => void;
}) {
  const forward = direction === 'next';
  const colour = forward ? tok.onInk : tok.text1;
  return (
    <Press
      onPress={() => onPress(place.book, place.chapter)}
      accessibilityLabel={`${forward ? 'Next' : 'Previous'} chapter, ${place.label}`}
      className={`h-[52px] flex-1 flex-row items-center justify-center gap-1 rounded-full ${
        forward ? 'pl-4 pr-3' : 'pl-3 pr-4'
      }`}
      style={{ backgroundColor: forward ? tok.ink : tok.sunken }}
    >
      {!forward && <Icon name="chevronLeft" size={20} color={colour} />}
      <Text numberOfLines={1} className="shrink font-ui-sb text-[14px] leading-5" style={{ color: colour }}>
        {place.label}
      </Text>
      {forward && <Icon name="chevronRight" size={20} color={colour} />}
    </Press>
  );
}

/**
 * The chapters either side of this one, stepping into the neighbouring book
 * at each end. Null at Genesis 1 and at the last chapter of Revelation, and
 * until the list of books has loaded.
 */
function neighbours(
  books: BibleBook[],
  book: string,
  chapter: number,
): { previous: Place | null; next: Place | null; current: BibleBook | null } {
  const index = books.findIndex((b) => b.osis_code === book);
  if (index < 0) return { previous: null, next: null, current: null };

  const here = books[index];
  const at = (b: BibleBook, n: number): Place => ({
    book: b.osis_code,
    chapter: n,
    label: `${b.name} ${n}`,
  });

  const before = books[index - 1];
  const after = books[index + 1];
  return {
    current: here,
    previous: chapter > 1 ? at(here, chapter - 1) : before ? at(before, before.chapter_count) : null,
    next: chapter < here.chapter_count ? at(here, chapter + 1) : after ? at(after, 1) : null,
  };
}
