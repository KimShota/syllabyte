import { describe, expect, it } from "vitest";
import { pauseStep, type OpenPause, type PauseView } from "../src/logic/pauses";

const view = (v: Partial<PauseView>): PauseView => ({ visible: true, playing: true, ended: false, at: 0, t: 0, ...v });

describe("pauseStep", () => {
  it("a tap that pauses opens a pause; playing again ends it with its length", () => {
    let s = pauseStep(null, true, view({ playing: false, at: 1000, t: 12 }), "tap");
    expect(s.started).toEqual({ startedAt: 1000, t: 12, cause: "tap" });
    s = pauseStep(s.open, true, view({ at: 7500, t: 12 }), "tap");
    expect(s.ended).toMatchObject({ how: "resumed", paused_s: 6.5, pause: { cause: "tap", t: 12 } });
    expect(s.open).toBeNull();
    expect(s.started).toBeNull();
  });

  it("playing, a hold or the end of the video is not a pause", () => {
    expect(pauseStep(null, true, view({}), null).started).toBeNull();
    expect(pauseStep(null, true, view({ playing: false, ended: true }), null).started).toBeNull();
    expect(pauseStep(null, false, view({ visible: false, playing: false }), null).started).toBeNull();
  });

  it("leaving the page ends the pause; coming back still paused starts a new one marked still_paused", () => {
    const open: OpenPause = { startedAt: 0, t: 5, cause: "tap" };
    let s = pauseStep(open, true, view({ visible: false, playing: false, at: 3000, t: 5 }), null);
    expect(s.ended).toMatchObject({ how: "left", paused_s: 3 });
    expect(s.open).toBeNull();
    s = pauseStep(null, false, view({ playing: false, at: 9000, t: 5 }), null);
    expect(s.started?.cause).toBe("still_paused");
  });

  it("a seek to the end while paused ends the pause as reached_end", () => {
    const s = pauseStep({ startedAt: 0, t: 5, cause: "tap" }, true, view({ playing: false, ended: true, at: 2000 }), null);
    expect(s.ended?.how).toBe("reached_end");
  });

  it("a prompt's pause keeps its cause, even as the page comes back on screen", () => {
    expect(pauseStep(null, false, view({ playing: false }), "prompt").started?.cause).toBe("prompt");
    expect(pauseStep(null, true, view({ playing: false }), null).started?.cause).toBe("other");
  });
});
