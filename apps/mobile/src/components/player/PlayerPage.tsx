import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Animated, Easing, Pressable, StyleSheet, useWindowDimensions, View } from "react-native";
import { router } from "expo-router";
import { setStatusBarHidden } from "expo-status-bar";
import { VideoView } from "expo-video";
import { LinearGradient } from "expo-linear-gradient";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { Glow } from "../Glow";
import { Icon, type IconName } from "../Icon";
import { T } from "../T";
import { QuickCheck } from "./QuickCheck";
import { MisconceptionCheck } from "./MisconceptionCheck";
import type { ReadyClip } from "./misconceptionFeed";
import { SceneView } from "./SceneView";
import { DOUBLE_TAP_MS, SKIP_S, sideOf, tap, type Side, type TapState } from "./doubleTap";
import { TermList } from "./TermList";
import { useAutoHide } from "./useAutoHide";
import { usePlayback } from "./usePlayback";
import { api } from "@syllabyte/core/api/client";
import { track } from "@syllabyte/core/events";
import { pauseStep, type EndedPause, type OpenPause, type PauseCause } from "@syllabyte/core/logic/pauses";
import { termList } from "@syllabyte/core/logic/terms";
import type { VideoTerm } from "@syllabyte/core/types";
import { formatTime } from "@/data/selectors";
import type { Ku } from "@/data/types";
import { SPEEDS, speedLabel, useQuery, type Speed } from "@/state/app";
import { colors, fonts, radius, shadow } from "@/theme/tokens";

import type { LearningContext } from "@syllabyte/core/learning";
import { useLearningPlayback } from "./useLearningPlayback";

/** Something the feed asks the page on screen to do (an automatic prompt's action); `id` makes each one new. */
export type PlayerCommand = { id: number; videoId: string; kind: "seek"; t: number } | { id: number; videoId: string; kind: "pause" };

/** What a swipe down leads to from this page: another video, the feed's end page, or nothing. */
export type NextPage = { kind: "video"; title: string } | { kind: "end" } | null;

export function PlayerPage({
  ku,
  learning,
  eyebrow,
  height,
  active,
  speed,
  onSpeed,
  onBlockSwipe,
  command,
  onBusy,
  misconception,
  next = null,
  onEnded,
}: {
  ku: Ku;
  learning: LearningContext;
  misconception?: { ready: ReadyClip; completed: boolean; onComplete: () => void };
  /** for the page on screen only */
  command?: PlayerCommand | null;
  /** for the page on screen only: whether its video is in progress (playing, or its quick check open), so the feed
   *  holds back anything that would interrupt it */
  onBusy?: (busy: boolean) => void;
  eyebrow: string;
  height: number;
  active: boolean;
  speed: Speed;
  onSpeed: (s: Speed) => void;
  /** the quick check is waiting for an answer: the feed must not swipe away */
  onBlockSwipe: (blocked: boolean) => void;
  /** the page above this one (the feed climbs, like the roadmaps), named in the "swipe down" hint when the video ends */
  next?: NextPage;
  /** for the page on screen only: its video reached the end with nothing left to answer */
  onEnded?: () => void;
}) {
  const insets = useSafeAreaInsets();
  const { width: pageWidth } = useWindowDimensions();
  const [speedOpen, setSpeedOpen] = useState(false);
  const videoId = ku.videoId;
  const variant = useQuery(async () => (videoId && !misconception ? api.getVariant(videoId) : null), [videoId, !!misconception]);
  // the quick check interrupts the video the first time it reaches the checkpoint, and never again once answered
  const [check, setCheck] = useState<"waiting" | "open" | "closed">("waiting");
  const [answered, setAnswered] = useState(false);
  const checkOpen = check === "open";
  // the Terms list holds the video while it is read, and closing it lets the video go on as it was
  const [termsOpen, setTermsOpen] = useState(false);
  const pb = usePlayback(ku, { active, hold: checkOpen || termsOpen, rate: speed });
  const cp = variant?.video.checkpoint;
  const checkDue = !!variant && !variant.checkpoint_answered && !!cp;
  if (active && check === "waiting" && checkDue && pb.time >= cp!.t) setCheck("open");
  // A misconception clip uses this same player, with its own follow-up only after the video ends.
  if (active && misconception && !misconception.completed && check === "waiting" && pb.ended) {
    setCheck(misconception.ready.clip.check_item ? "open" : "closed");
  }
  const markAnswered = useCallback(() => setAnswered(true), []);
  const blocked = active && checkOpen && (!!misconception || !answered);
  useEffect(() => {
    if (active) onBlockSwipe(blocked);
  }, [active, blocked, onBlockSwipe]);
  // once per opening: keyed on the item, not the checkpoint object, which a refetch of the variant replaces
  const shownItem = checkOpen ? cp?.item_id : undefined;
  useEffect(() => {
    if (shownItem) track("checkpoint_shown", { type: "item", id: shownItem });
  }, [shownItem]);

  const playbackSave = useLearningPlayback(learning, videoId, pb.measurement, pb.restartMeasurement, active && !checkOpen && !misconception);
  const clipFinished = useRef(false);
  useEffect(() => {
    if (!active || !misconception || misconception.completed || clipFinished.current || !pb.ended) return;
    if (misconception.ready.clip.check_item && check !== "closed") return;
    clipFinished.current = true;
    misconception.onComplete();
  }, [active, misconception, pb.ended, check]);

  const busy = (pb.playing && !pb.ended) || checkOpen;
  useEffect(() => {
    onBusy?.(busy);
  }, [onBusy, busy]);

  const { seek, pause } = pb;
  // what made the next play/pause change (a tap, a prompt), for the pause log below
  const pauseCause = useRef<{ cause: PauseCause; at: number } | null>(null);
  const causePause = useCallback((cause: PauseCause) => {
    pauseCause.current = { cause, at: Date.now() };
  }, []);
  const done = useRef(0);
  useEffect(() => {
    // a command waits for its own video: "rewatch" scrolls back first, then seeks
    if (!command || command.id === done.current || command.videoId !== videoId) return;
    done.current = command.id;
    if (command.kind === "seek") seek(command.t);
    else {
      causePause("prompt");
      pause();
    }
  }, [command, seek, pause, videoId, causePause]);

  // Pauses for the research log (logic/pauses.ts): when the student paused, why, and how long the pause lasted.
  const videoKey = videoId ?? ku.id;
  const openPause = useRef<OpenPause | null>(null);
  const wasVisible = useRef(false);
  const timeNow = useRef(pb.time);
  const speedNow = useRef(speed);
  useEffect(() => {
    timeNow.current = pb.time;
    speedNow.current = speed;
  }, [pb.time, speed]);
  const endPause = useCallback((e: EndedPause) => {
    const r = (n: number) => Math.round(n * 10) / 10;
    track("pause_ended", { type: "video", id: videoKey }, { from: r(e.pause.t), t: r(e.t), paused_s: r(e.paused_s), how: e.how, cause: e.pause.cause });
  }, [videoKey]);
  useEffect(() => {
    // a cause is the reason for the change that follows it straight away, never for a later one
    const given = pauseCause.current && Date.now() - pauseCause.current.at < 2000 ? pauseCause.current.cause : null;
    pauseCause.current = null;
    const step = pauseStep(openPause.current, wasVisible.current, { visible: active, playing: pb.playing, ended: pb.ended, at: Date.now(), t: timeNow.current }, given);
    wasVisible.current = active;
    openPause.current = step.open;
    if (step.ended) endPause(step.ended);
    if (step.started) {
      track("video_pause", { type: "video", id: videoKey }, { t: Math.round(step.started.t * 10) / 10, cause: step.started.cause, speed: speedNow.current });
    }
  }, [active, pb.playing, pb.ended, videoKey, endPause]);
  // a page taken out of the feed while paused ends its pause as "left"
  useEffect(() => () => {
    const open = openPause.current;
    openPause.current = null;
    if (open) endPause({ pause: open, at: Date.now(), t: timeNow.current, how: "left", paused_s: (Date.now() - open.startedAt) / 1000 });
  }, [endPause]);

  // how far in the student got (drives "pick up where you left off"), saved when they swipe away or leave
  const reached = useRef(0);
  useEffect(() => {
    reached.current = Math.max(reached.current, pb.time);
  }, [pb.time]);
  useEffect(() => {
    if (!active || !videoId) return;
    return () => {
      if (reached.current > 0) void api.recordProgress(videoId, reached.current, ku.durationS).catch(() => {});
    };
  }, [active, videoId, ku.durationS]);

  const [prevActive, setPrevActive] = useState(active);
  if (active !== prevActive) {
    setPrevActive(active);
    if (!active) {
      setSpeedOpen(false);
      setTermsOpen(false);
      if (checkOpen && answered) setCheck("closed");
    }
  }

  // the centre play/pause glyph: always shown while paused, flashes briefly on resume
  const glyph = useState(() => new Animated.Value(0))[0];
  useEffect(() => {
    if (!pb.playing) Animated.timing(glyph, { toValue: 1, duration: 120, useNativeDriver: true }).start();
    else
      Animated.sequence([
        Animated.timing(glyph, { toValue: 1, duration: 80, useNativeDriver: true }),
        Animated.delay(700),
        Animated.timing(glyph, { toValue: 0, duration: 300, useNativeDriver: true }),
      ]).start();
  }, [pb.playing, glyph]);

  // while it plays untouched, the controls fade away
  const [scrubbing, setScrubbing] = useState(false);
  const { scrub } = pb;
  const onScrubbing = useCallback((on: boolean) => {
    setScrubbing(on);
    scrub(on);
  }, [scrub]);
  const controls = useAutoHide({ active, pinned: !pb.playing || speedOpen || scrubbing || checkOpen || termsOpen });
  const shown = controls.shown;
  const chrome = useState(() => new Animated.Value(1))[0];
  useEffect(() => {
    Animated.timing(chrome, { toValue: shown ? 1 : 0, duration: shown ? 160 : 450, useNativeDriver: true }).start();
  }, [shown, chrome]);
  useEffect(() => {
    if (active) setStatusBarHidden(!shown, "fade");
  }, [active, shown]);
  const hideable = { opacity: chrome };

  // the video's terms, all in one list behind the Terms button (nothing about them is drawn over the video)
  const terms = useMemo(() => termList(variant?.video.terms), [variant?.video.terms]);
  const at = () => Math.round(pb.time * 10) / 10;
  const openTerms = () => {
    track("terms_opened", { type: "video", id: videoId ?? ku.id }, { t: at(), playing: pb.playing, count: terms.length });
    setSpeedOpen(false);
    setTermsOpen(true);
  };
  const openTerm = (t: VideoTerm) => track("term_opened", { type: "term", id: t.term }, { video: videoId, t: at(), playing: pb.playing, via: "list" });
  const touchable = shown ? "box-none" : "none";

  const logSeek = useCallback((from: number, to: number, via: "double_tap" | "scrubber" | "term_list") => {
    const r = (t: number) => Math.round(t * 10) / 10;
    track("video_seek", { type: "video", id: videoId ?? ku.id }, { from: r(from), to: r(to), via });
  }, [videoId, ku.id]);
  const scrubTo = useCallback((t: number) => {
    logSeek(pb.time, t, "scrubber");
    seek(t);
  }, [logSeek, pb.time, seek]);

  // A tap on the video plays, pauses or brings the controls back; a double tap skips 10 s (doubleTap.ts). A tap that
  // would play or pause waits DOUBLE_TAP_MS to see whether it is the first of two.
  const lastTap = useRef<TapState>(null);
  const tapTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const [skip, setSkip] = useState<{ side: Side; seconds: number; id: number } | null>(null);
  const { toggle } = pb;
  const toggleNow = useRef(toggle);
  useEffect(() => {
    toggleNow.current = toggle;
  }, [toggle]);
  const cancelTap = useCallback(() => {
    if (tapTimer.current) clearTimeout(tapTimer.current);
    tapTimer.current = null;
  }, []);
  useEffect(() => {
    if (!active) cancelTap();
    return cancelTap;
  }, [active, cancelTap]);
  function onVideoTap(x: number) {
    cancelTap();
    if (speedOpen) {
      setSpeedOpen(false);
      return;
    }
    const side = sideOf(x, pageWidth);
    const before = lastTap.current;
    const { state, action } = tap(before, Date.now(), side);
    lastTap.current = state;
    if (action === "skip") {
      // playing or paused stays as it was; from the end, a skip back plays again
      const to = Math.max(0, Math.min(ku.durationS, pb.time + (side === "forward" ? SKIP_S : -SKIP_S)));
      seek(to, pb.ended);
      logSeek(pb.time, to, "double_tap");
      const more = !!before?.skipped && before.side === side && !!skip && skip.side === side;
      setSkip({ side, seconds: more ? skip!.seconds + SKIP_S : SKIP_S, id: Date.now() });
      return;
    }
    if (!shown) controls.reveal();
    else tapTimer.current = setTimeout(() => {
      tapTimer.current = null;
      causePause("tap");
      toggleNow.current();
    }, DOUBLE_TAP_MS);
  }

  // At the end of a video, a card says what a swipe down leads to; the feed may nudge itself to show it (VideoFeed).
  const finished = active && pb.ended && !checkOpen && !misconception;
  useEffect(() => {
    if (finished) onEnded?.();
  }, [finished, onEnded]);

  return (
    <View
      style={{ height, backgroundColor: colors.player.bg, overflow: "hidden" }}
      onStartShouldSetResponderCapture={() => {
        controls.touched();
        return false;
      }}
    >
      <LinearGradient colors={["#0a0a0a", "#18181b", "#000"]} style={StyleSheet.absoluteFill} />
      <AmbientGlow />

      <Pressable
        accessibilityRole="button"
        accessibilityLabel={!shown ? "Show controls" : pb.playing ? "Pause" : pb.ended ? "Replay" : "Play"}
        accessibilityActions={[{ name: "activate" }, { name: "increment", label: "Skip forward 10 seconds" }, { name: "decrement", label: "Skip back 10 seconds" }]}
        onAccessibilityAction={(e) => {
          // a screen reader's double tap is one activation: no waiting for a second tap
          if (e.nativeEvent.actionName === "activate") {
            if (!shown) controls.reveal();
            else {
              causePause("tap");
              pb.toggle();
            }
          } else seek(pb.time + (e.nativeEvent.actionName === "increment" ? SKIP_S : -SKIP_S), pb.ended);
        }}
        // pageX, not locationX: locationX is measured from whichever child view was touched (the video, a scene card)
        onPress={(e) => onVideoTap(e.nativeEvent.pageX)}
        style={[StyleSheet.absoluteFill, styles.surface]}
      >
        {pb.player ? (
          <VideoView player={pb.player} nativeControls={false} contentFit="contain" style={StyleSheet.absoluteFill} />
        ) : (
          <SceneView ku={ku} />
        )}
        <Animated.View style={[styles.centerGlyph, { opacity: glyph }]} pointerEvents="none">
          <Icon name={pb.ended ? "replay" : pb.playing ? "pause" : "play-arrow"} size={36} color="#fff" />
        </Animated.View>
      </Pressable>

      <SkipFlash skip={skip} />
      {finished && next ? <SwipeDownHint next={next} top={height / 2 + 48} /> : null}

      {playbackSave.failed && !checkOpen ? (
        <Pressable accessibilityRole="button" onPress={() => { void playbackSave.flush(); }} style={{ position: "absolute", top: insets.top + 72, left: 16, right: 16, padding: 12, backgroundColor: "#18181b" }}>
          <T color="#fff">Playback progress could not be saved. Tap to retry.</T>
        </Pressable>
      ) : null}

      {checkOpen && variant ? (
        <QuickCheck
          variant={variant}
          learning={learning}
          topInset={insets.top + 72}
          onAnswered={markAnswered}
          onContinue={() => setCheck("closed")}
          onRewatch={() => {
            track("rewatch_part", { type: "video", id: variant.video.id }, { from: variant.video.checkpoint.rewatch_from });
            pb.seek(variant.video.checkpoint.rewatch_from);
            setCheck("closed");
          }}
        />
      ) : null}

      {checkOpen && misconception?.ready.clip.check_item ? (
        <MisconceptionCheck
          learning={learning}
          requestId={misconception.ready.request.id}
          stem={misconception.ready.clip.check_item.stem}
          options={misconception.ready.clip.check_item.options}
          savedAnswer={misconception.ready.request.follow_up}
          correctIndex={misconception.ready.clip.check_item.correct_index}
          explanation={misconception.ready.clip.check_item.explanation}
          topInset={insets.top + 72}
          onDone={() => setCheck("closed")}
        />
      ) : null}

      <Animated.View style={[styles.top, hideable]} pointerEvents={touchable}>
        <LinearGradient colors={["rgba(0,0,0,0.8)", "rgba(0,0,0,0.4)", "transparent"]} style={[styles.topBar, { paddingTop: insets.top + 12 }]} pointerEvents={touchable}>
          <GlassButton icon="arrow-back" label="Go back" onPress={() => (router.canGoBack() ? router.back() : router.replace("/"))} />
          <Pressable accessibilityRole="button" accessibilityLabel="Student profile" onPress={() => router.push("/profile")} style={styles.glassBtn}>
            <View style={styles.avatarDot}>
              <Icon name="person" size={16} color="#fff" />
            </View>
          </Pressable>
        </LinearGradient>
      </Animated.View>

      {checkOpen ? null : (
        <Animated.View style={[styles.rail, { bottom: insets.bottom + 128 }, hideable]} pointerEvents={touchable}>
          <RailItem label="Speed">
            <Pressable accessibilityRole="button" accessibilityLabel={`Playback speed, ${speedLabel(speed)}`} onPress={() => setSpeedOpen((o) => !o)} style={styles.railBtn}>
              <T variant="codeSm" color={colors.secondaryContainer} style={{ fontSize: 11, fontFamily: fonts.monoBold, letterSpacing: 0 }}>
                {speedLabel(speed)}
              </T>
            </Pressable>
            {speedOpen ? (
              <View style={styles.speedMenu} accessibilityRole="menu">
                {SPEEDS.map((s) => (
                  <Pressable
                    key={s}
                    accessibilityRole="menuitem"
                    accessibilityState={{ selected: s === speed }}
                    onPress={() => {
                      if (s !== speed) track("speed_changed", { type: "video", id: videoKey }, { from: speed, to: s, t: at(), via: "player" });
                      onSpeed(s);
                      setSpeedOpen(false);
                    }}
                    style={[styles.speedOpt, s === speed && { backgroundColor: colors.primary }]}
                  >
                    <T variant="codeSm" color={s === speed ? "#fff" : "#cbd5e1"} style={{ fontSize: 11, fontFamily: s === speed ? fonts.monoSemibold : fonts.mono }}>
                      {speedLabel(s)}
                    </T>
                  </Pressable>
                ))}
              </View>
            ) : null}
          </RailItem>
          {terms.length ? (
            <RailItem label="Terms">
              <Pressable accessibilityRole="button" accessibilityLabel={`Terms in this video, ${terms.length}`} onPress={openTerms} style={styles.railBtn}>
                <Icon name="menu-book" size={20} color="#fff" />
                <View style={styles.badge}>
                  <T variant="codeSm" color="#fff" style={{ fontSize: 10, fontFamily: fonts.monoBold, letterSpacing: 0 }}>
                    {terms.length}
                  </T>
                </View>
              </Pressable>
            </RailItem>
          ) : null}
        </Animated.View>
      )}

      {checkOpen ? null : (
        <View style={[styles.footer, { paddingBottom: insets.bottom + 8 }]} pointerEvents="box-none">
          <Animated.View style={[StyleSheet.absoluteFill, hideable]} pointerEvents="none">
            <LinearGradient colors={["transparent", "rgba(0,0,0,0.85)", "#000"]} style={StyleSheet.absoluteFill} />
          </Animated.View>
          <Animated.View style={hideable} pointerEvents={touchable}>
            <View style={styles.meta}>
              <T variant="codeSm" color={colors.secondaryContainer} style={{ fontSize: 11, fontFamily: fonts.monoSemibold, textTransform: "uppercase", letterSpacing: 1 }}>
                {eyebrow}
              </T>
              <T variant="cardTitle" color="#fff" style={{ fontFamily: fonts.bold, fontSize: 18, lineHeight: 24 }} accessibilityRole="header">
                {ku.shortTitle}
              </T>
            </View>
            <Scrubber
              time={pb.time}
              duration={ku.durationS}
              moving={pb.running}
              rate={speed}
              mark={checkDue && check === "waiting" ? cp!.t : null}
              onSeek={scrubTo}
              onPreview={pb.preview}
              onScrubbing={onScrubbing}
            />
          </Animated.View>
        </View>
      )}

      {termsOpen ? (
        <TermList
          terms={terms}
          top={insets.top + 72}
          bottom={insets.bottom + 24}
          playing={pb.playing}
          onOpenTerm={openTerm}
          onJump={(t) => {
            logSeek(pb.time, t, "term_list");
            seek(t);
            setTermsOpen(false);
          }}
          onClose={() => setTermsOpen(false)}
        />
      ) : null}
    </View>
  );
}

/** Two soft colour pools behind the video (the design's blurred auras). */
function AmbientGlow() {
  return (
    <>
      <Glow size={460} color={colors.primary} opacity={0.35} style={{ top: -130, left: -170 }} />
      <Glow size={380} color={colors.secondaryFixedDim} opacity={0.18} style={{ bottom: 90, right: -190 }} />
    </>
  );
}

function GlassButton({ icon, label, onPress }: { icon: IconName; label: string; onPress: () => void }) {
  return (
    <Pressable accessibilityRole="button" accessibilityLabel={label} onPress={onPress} style={styles.glassBtn}>
      <Icon name={icon} size={20} color="#fff" />
    </Pressable>
  );
}

function RailItem({ label, children }: { label: string; children: ReactNode }) {
  return (
    <View style={styles.railItem}>
      {children}
      <T variant="codeSm" color="rgba(255,255,255,0.8)" style={{ fontSize: 10, letterSpacing: 0 }} importantForAccessibility="no" accessibilityElementsHidden>
        {label}
      </T>
    </View>
  );
}

/** The finger's position is shown on the video at most this often while it drags. */
const PREVIEW_MS = 80;
/** How far the bar may drift from the reported time before it is put back. */
const DRIFT_S = 0.4;
const BUBBLE_W = 56;

/**
 * The position bar. Playback reports its time only four times a second, so while the video plays the bar glides on by
 * itself at the playback rate and is corrected only when it drifts; while a finger drags it, the video shows the frame
 * under the finger and the time rides above it.
 */
function Scrubber({
  time,
  duration,
  moving,
  rate,
  mark,
  onSeek,
  onPreview,
  onScrubbing,
}: {
  time: number;
  duration: number;
  /** the video is playing on screen, so the bar should move */
  moving: boolean;
  rate: number;
  /** where the quick check waits, if it hasn't been answered */
  mark: number | null;
  onSeek: (t: number) => void;
  onPreview: (t: number) => void;
  onScrubbing: (on: boolean) => void;
}) {
  const [width, setWidth] = useState(0);
  const [drag, setDrag] = useState<number | null>(null);
  const dragAt = useRef<number | null>(null);
  const progress = useState(() => new Animated.Value(0))[0];
  const origin = useRef(0);
  const lastPreview = useRef(0);
  const anchor = useRef<{ t: number; at: number; rate: number } | null>(null);
  const dragging = drag !== null;

  useEffect(() => {
    if (dragging || !duration) return;
    if (!moving) {
      progress.stopAnimation();
      anchor.current = null;
      progress.setValue(Math.min(1, time / duration));
      return;
    }
    const now = performance.now();
    const a = anchor.current;
    if (a && a.rate === rate && Math.abs(a.t + ((now - a.at) / 1000) * rate - time) < DRIFT_S) return;
    anchor.current = { t: time, at: now, rate };
    progress.setValue(Math.min(1, time / duration));
    Animated.timing(progress, {
      toValue: 1,
      duration: Math.max(0, ((duration - time) / rate) * 1000),
      easing: Easing.linear,
      useNativeDriver: true,
    }).start();
  }, [time, moving, rate, duration, dragging, progress]);

  const fraction = (pageX: number) => (width ? Math.min(1, Math.max(0, (pageX - origin.current) / width)) : 0);
  function follow(f: number, force: boolean) {
    dragAt.current = f;
    progress.setValue(f);
    setDrag(f);
    const now = Date.now();
    if (force || now - lastPreview.current >= PREVIEW_MS) {
      lastPreview.current = now;
      onPreview(f * duration);
    }
  }
  function finish() {
    const f = dragAt.current;
    dragAt.current = null;
    anchor.current = null;
    if (f !== null) onSeek(f * duration);
    setDrag(null);
    onScrubbing(false);
  }

  const knobX = progress.interpolate({ inputRange: [0, 1], outputRange: [0, width] });
  const fillX = progress.interpolate({ inputRange: [0, 1], outputRange: [-width, 0] });
  const edge = width > BUBBLE_W ? BUBBLE_W / 2 / width : 0.5;
  const bubbleX = progress.interpolate({
    inputRange: [0, edge, 1 - edge, 1],
    outputRange: [0, 0, Math.max(0, width - BUBBLE_W), Math.max(0, width - BUBBLE_W)],
  });
  const shownTime = drag !== null ? drag * duration : time;

  return (
    <View style={{ gap: 4, paddingBottom: 4 }}>
      <View
        onStartShouldSetResponder={() => true}
        onResponderTerminationRequest={() => false}
        onResponderGrant={(e) => {
          // pageX against where the bar starts on screen: locationX is relative to whatever view is under the finger
          origin.current = e.nativeEvent.pageX - e.nativeEvent.locationX;
          progress.stopAnimation();
          onScrubbing(true);
          follow(fraction(e.nativeEvent.pageX), true);
        }}
        onResponderMove={(e) => follow(fraction(e.nativeEvent.pageX), false)}
        onResponderRelease={finish}
        onResponderTerminate={finish}
        onLayout={(e) => setWidth(e.nativeEvent.layout.width)}
        style={styles.scrubHit}
        accessible
        accessibilityRole="adjustable"
        accessibilityLabel="Video position"
        accessibilityValue={{ text: `${formatTime(time)} of ${formatTime(duration)}` }}
        accessibilityActions={[{ name: "increment" }, { name: "decrement" }]}
        onAccessibilityAction={(e) => onSeek(time + (e.nativeEvent.actionName === "increment" ? SKIP_S : -SKIP_S))}
      >
        {dragging ? (
          <Animated.View style={[styles.bubble, { transform: [{ translateX: bubbleX }] }]} pointerEvents="none">
            <T variant="codeSm" color="#fff" style={{ fontSize: 12, fontFamily: fonts.monoSemibold }}>
              {formatTime(shownTime)}
            </T>
          </Animated.View>
        ) : null}
        <View style={[styles.scrubTrack, dragging && styles.scrubTrackActive]} pointerEvents="none">
          <View style={[StyleSheet.absoluteFill, { overflow: "hidden", borderRadius: dragging ? 5 : 3 }]}>
            <Animated.View style={[StyleSheet.absoluteFill, { backgroundColor: colors.primary, transform: [{ translateX: fillX }] }]} />
          </View>
          {mark !== null && duration ? <View style={[styles.mark, { left: `${(mark / duration) * 100}%` }]} /> : null}
          <Animated.View style={[styles.knob, dragging && styles.knobActive, { transform: [{ translateX: knobX }] }]} />
        </View>
      </View>
      <View style={styles.times}>
        <T variant="codeSm" color="#cbd5e1" style={{ fontSize: 11 }}>
          {formatTime(shownTime)}
        </T>
        <T variant="codeSm" color="#94a3b8" style={{ fontSize: 11 }}>
          {formatTime(duration)}
        </T>
      </View>
    </View>
  );
}

/** The "« 10 s" / "10 s »" flash on the side a double tap skipped to; repeated taps add up. */
function SkipFlash({ skip }: { skip: { side: Side; seconds: number; id: number } | null }) {
  const opacity = useState(() => new Animated.Value(0))[0];
  useEffect(() => {
    if (!skip) return;
    opacity.stopAnimation();
    opacity.setValue(1);
    Animated.sequence([Animated.delay(450), Animated.timing(opacity, { toValue: 0, duration: 250, useNativeDriver: true })]).start();
  }, [skip, opacity]);
  if (!skip) return null;
  const forward = skip.side === "forward";
  return (
    <Animated.View
      pointerEvents="none"
      style={[styles.skipHalf, forward ? { right: 0, borderTopLeftRadius: 999, borderBottomLeftRadius: 999 } : { left: 0, borderTopRightRadius: 999, borderBottomRightRadius: 999 }, { opacity }]}
    >
      <Icon name={forward ? "fast-forward" : "fast-rewind"} size={30} color="#fff" />
      <T variant="codeSm" color="#fff" style={{ fontSize: 13, fontFamily: fonts.monoSemibold }}>
        {forward ? "+" : "−"}{skip.seconds} s
      </T>
    </Animated.View>
  );
}

/** At the end of a video: the feed goes on above (it climbs, like the roadmaps), with an arrow bouncing the way to swipe. */
function SwipeDownHint({ next, top }: { next: Exclude<NextPage, null>; top: number }) {
  const bounce = useState(() => new Animated.Value(0))[0];
  useEffect(() => {
    const loop = Animated.loop(
      Animated.sequence([
        Animated.timing(bounce, { toValue: 8, duration: 420, easing: Easing.out(Easing.quad), useNativeDriver: true }),
        Animated.timing(bounce, { toValue: 0, duration: 420, easing: Easing.in(Easing.quad), useNativeDriver: true }),
        Animated.delay(500),
      ]),
    );
    loop.start();
    return () => loop.stop();
  }, [bounce]);
  return (
    <View style={[styles.swipeHint, { top }]} pointerEvents="none" accessibilityLiveRegion="polite">
      <Animated.View style={{ transform: [{ translateY: bounce }] }}>
        <Icon name="keyboard-arrow-down" size={30} color="#fff" />
      </Animated.View>
      <T variant="codeSm" color="#fff" style={{ fontSize: 13, fontFamily: fonts.monoSemibold }}>
        {next.kind === "video" ? "Swipe down for the next video" : "Swipe down to finish"}
      </T>
      {next.kind === "video" ? (
        <T variant="codeSm" color="#cbd5e1" style={{ fontSize: 12, textAlign: "center" }} numberOfLines={2}>
          {next.title}
        </T>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  surface: { alignItems: "center", justifyContent: "center" },
  centerGlyph: {
    position: "absolute",
    width: 64,
    height: 64,
    borderRadius: 32,
    backgroundColor: "rgba(0,0,0,0.4)",
    borderWidth: 1,
    borderColor: "rgba(255,255,255,0.2)",
    alignItems: "center",
    justifyContent: "center",
  },
  top: { position: "absolute", top: 0, left: 0, right: 0 },
  topBar: { paddingHorizontal: 16, paddingBottom: 24, flexDirection: "row", justifyContent: "space-between" },
  glassBtn: {
    width: 40,
    height: 40,
    borderRadius: 20,
    backgroundColor: "rgba(0,0,0,0.4)",
    borderWidth: 1,
    borderColor: "rgba(255,255,255,0.15)",
    alignItems: "center",
    justifyContent: "center",
  },
  avatarDot: { width: 28, height: 28, borderRadius: 14, backgroundColor: colors.primary, alignItems: "center", justifyContent: "center" },
  rail: { position: "absolute", right: 14, alignItems: "center", gap: 14, zIndex: 5 },
  railItem: { alignItems: "center", gap: 4 },
  railBtn: {
    width: 48,
    height: 48,
    borderRadius: 24,
    backgroundColor: "rgba(0,0,0,0.5)",
    borderWidth: 1,
    borderColor: "rgba(255,255,255,0.2)",
    alignItems: "center",
    justifyContent: "center",
    ...shadow.float,
  },
  speedMenu: {
    position: "absolute",
    right: 58,
    bottom: 0,
    width: 92,
    padding: 6,
    gap: 4,
    borderRadius: radius.xl,
    backgroundColor: "rgba(23,23,23,0.96)",
    borderWidth: 1,
    borderColor: "rgba(255,255,255,0.2)",
    ...shadow.float,
  },
  badge: {
    position: "absolute",
    top: -4,
    right: -4,
    minWidth: 18,
    height: 18,
    paddingHorizontal: 4,
    borderRadius: 9,
    backgroundColor: colors.primary,
    alignItems: "center",
    justifyContent: "center",
  },
  speedOpt: { paddingHorizontal: 8, paddingVertical: 6, borderRadius: radius.md },
  footer: { position: "absolute", left: 0, right: 0, bottom: 0, paddingHorizontal: 16, paddingTop: 64 },
  meta: { marginRight: 56, marginBottom: 12, gap: 4 },
  scrubHit: { height: 36, justifyContent: "center" },
  scrubTrack: { height: 6, borderRadius: 3, backgroundColor: "rgba(255,255,255,0.2)" },
  scrubTrackActive: { height: 10, borderRadius: 5 },
  knob: { position: "absolute", left: 0, top: -4, width: 14, height: 14, marginLeft: -7, borderRadius: 7, backgroundColor: "#fff", ...shadow.card },
  knobActive: { top: -5, width: 20, height: 20, marginLeft: -10, borderRadius: 10 },
  bubble: {
    position: "absolute",
    left: 0,
    bottom: 30,
    width: BUBBLE_W,
    paddingVertical: 4,
    borderRadius: radius.md,
    backgroundColor: "rgba(0,0,0,0.8)",
    alignItems: "center",
  },
  skipHalf: {
    position: "absolute",
    top: "30%",
    bottom: "30%",
    width: "38%",
    backgroundColor: "rgba(255,255,255,0.12)",
    alignItems: "center",
    justifyContent: "center",
    gap: 4,
  },
  swipeHint: {
    position: "absolute",
    alignSelf: "center",
    maxWidth: 300,
    paddingHorizontal: 18,
    paddingTop: 6,
    paddingBottom: 12,
    borderRadius: radius.xl,
    backgroundColor: "rgba(0,0,0,0.6)",
    borderWidth: 1,
    borderColor: "rgba(255,255,255,0.15)",
    alignItems: "center",
    gap: 4,
  },
  times: { flexDirection: "row", justifyContent: "space-between" },
  mark: { position: "absolute", top: -3, width: 3, height: 12, marginLeft: -1.5, borderRadius: 1.5, backgroundColor: colors.secondaryContainer },
});
