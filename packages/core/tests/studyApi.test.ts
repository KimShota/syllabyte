import { existsSync } from "node:fs";
import { resolve } from "node:path";
import { beforeEach, describe, expect, it } from "vitest";

// The study questionnaires through the real mock API (plan/study-instruments-plan.md). Needs the local fixtures.
const haveFixtures = existsSync(resolve(__dirname, "../fixtures/bank.json"));

describe.skipIf(!haveFixtures)("study questionnaires through the mock API", () => {
  let api: typeof import("../src/api/client").api;
  let store: typeof import("../src/store");
  let demo: typeof import("../src/api/demo");

  beforeEach(async () => {
    api = (await import("../src/api/client")).api;
    store = await import("../src/store");
    demo = await import("../src/api/demo");
    store.resetState();
    store.mutate((s) => {
      s.condition = "A";
    });
  });

  const tasks = async () => (await api.getStudyTasks()).map((t) => t.battery_id);

  it("asks nothing of someone who declined, or before consent", async () => {
    expect(await tasks()).toEqual([]);
    await api.postConsent(false);
    demo.simulateNextWeek();
    expect(await tasks()).toEqual([]);
    await expect(api.getBattery("baseline")).rejects.toThrow(/research participants/);
  });

  it("opens only the baseline: no module questionnaire, however far the course goes", async () => {
    await api.postConsent(true);
    expect(await tasks()).toEqual(["baseline"]);
    for (let i = 0; i < 6; i++) demo.simulateNextWeek();
    expect(await tasks()).toEqual(["baseline"]);
    expect(Object.keys(store.getState().study)).toEqual(["baseline"]);
    await expect(api.getBattery("module-1")).rejects.toThrow(/not due/);
  });

  it("neither offers nor opens a module questionnaire opened before they were dropped, and keeps its answers", async () => {
    await api.postConsent(true);
    store.mutate((s) => {
      s.study["module-1"] = { ...store.getState().study.baseline, id: "module-1", kind: "module", answers: { tlx_mental: 40 } };
    });
    expect(await tasks()).toEqual(["baseline"]);
    await expect(api.getBattery("module-1")).rejects.toThrow(/not due/);
    expect(store.getState().study["module-1"].answers).toEqual({ tlx_mental: 40 });
  });

  it("keeps the researcher's condition through consent", async () => {
    store.mutate((s) => {
      s.condition = "B";
    });
    await api.postConsent(true);
    expect(store.getState().condition).toBe("B");
  });

  it("saves answers as they come, then records every unanswered item as skipped on submit", async () => {
    await api.postConsent(true);
    await api.saveBatteryAnswers("baseline", { year: "2nd_year", age: "prefer_not", major: null });
    let b = await api.getBattery("baseline");
    expect(b.answers).toEqual({ year: "2nd_year", age: "prefer_not", major: null });
    expect(store.getState().study.baseline.started_at).not.toBeNull();
    await api.submitBattery("baseline");
    b = await api.getBattery("baseline");
    expect(b.submitted).toBe(true);
    expect(b.answers.gender).toBeNull();
    expect("gender_text" in b.answers).toBe(false); // never shown: self-description not chosen
    expect(await tasks()).toEqual([]);
    const submitted = store.getState().events.find((e) => e.verb === "study_submitted");
    expect(submitted?.result).toMatchObject({ asked: 8, skipped: 6 });
  });

  it("hides a battery put off with “Not now” until the app is opened again, and keeps it reachable meanwhile", async () => {
    await api.postConsent(true);
    await api.snoozeBattery("baseline");
    expect(await tasks()).toEqual([]);
    // the profile still opens it
    expect((await api.getBattery("baseline")).submitted).toBe(false);
    store.startVisit("a-new-visit");
    expect(store.getState().visit).toEqual({ id: "a-new-visit", handled: 0 });
    expect(await tasks()).toEqual(["baseline"]);
  });

  it("names the baseline and estimates its time from the items asked", async () => {
    await api.postConsent(true);
    const [t] = await api.getStudyTasks();
    expect(t.title).toBe("About you");
    expect(t.minutes).toBe(1); // 8 items
  });

  it("deletes questionnaire answers when a participant withdraws and asks for deletion, and only then", async () => {
    await api.postConsent(true);
    await api.saveBatteryAnswers("baseline", { year: "1st_year" });
    await api.withdrawFromResearch(false);
    expect(store.getState().study.baseline.answers).toEqual({ year: "1st_year" });
    expect(await tasks()).toEqual([]);
    await api.withdrawFromResearch(true);
    expect(store.getState().study).toEqual({});
  });

  it("exports the participant's answers as the researcher CSV, and includes them in “Download my data”", async () => {
    demo.setParticipantCode("P42");
    await api.postConsent(true);
    await api.saveBatteryAnswers("baseline", { year: "3rd_year" });
    await api.submitBattery("baseline");
    const csv = await api.exportStudyCsv();
    expect(csv.split("\n")[1]).toMatch(/^item,P42,A,baseline,/);
    expect((await api.exportMyData()).study).toHaveProperty("baseline");
  });

  it("keeps the researcher's condition through Reset demo", async () => {
    demo.setCondition("B");
    demo.resetDemo();
    expect(store.getState().condition).toBe("B");
  });
});
