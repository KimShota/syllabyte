import { existsSync } from "node:fs";
import { resolve } from "node:path";
import { beforeEach, describe, expect, it } from "vitest";

// The study questionnaires through the real mock API (plan/study-instruments-plan.md). None is asked any more
// (2026-12-07: the module questionnaires, then "About you"); answers given before then are kept. Needs the local fixtures.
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
  const earlierAnswers = () =>
    store.mutate((s) => {
      s.study.baseline = {
        id: "baseline", kind: "baseline", version: "v1", opened_at: 0, started_at: 1, submitted_at: 2, snoozed_visit: null,
        answers: { year: "3rd_year" },
      };
    });

  it("asks nothing of someone who declined, or before consent", async () => {
    expect(await tasks()).toEqual([]);
    await api.postConsent(false);
    expect(await tasks()).toEqual([]);
    await expect(api.getBattery("baseline")).rejects.toThrow(/research participants/);
  });

  it("asks a research participant nothing either, however far the course goes", async () => {
    await api.postConsent(true);
    for (let i = 0; i < 6; i++) demo.simulateNextWeek();
    expect(await tasks()).toEqual([]);
    expect(store.getState().study).toEqual({});
    for (const id of ["baseline", "module-1"]) {
      await expect(api.getBattery(id)).rejects.toThrow(/not due/);
      await expect(api.saveBatteryAnswers(id, { year: "1st_year" })).rejects.toThrow(/not due/);
      await expect(api.submitBattery(id)).rejects.toThrow(/not due/);
    }
  });

  it("keeps the researcher's condition through consent", async () => {
    store.mutate((s) => {
      s.condition = "B";
    });
    await api.postConsent(true);
    expect(store.getState().condition).toBe("B");
  });

  it("keeps answers given before the questionnaire was dropped, and exports them", async () => {
    demo.setParticipantCode("P42");
    await api.postConsent(true);
    earlierAnswers();
    expect(await tasks()).toEqual([]);
    const csv = await api.exportStudyCsv();
    expect(csv.split("\n")[1]).toMatch(/^item,P42,A,baseline,/);
    expect((await api.exportMyData()).study).toHaveProperty("baseline");
  });

  it("deletes those answers when a participant withdraws and asks for deletion, and only then", async () => {
    await api.postConsent(true);
    earlierAnswers();
    await api.withdrawFromResearch(false);
    expect(store.getState().study.baseline.answers).toEqual({ year: "3rd_year" });
    await api.withdrawFromResearch(true);
    expect(store.getState().study).toEqual({});
  });

  it("keeps the researcher's condition through Reset demo", async () => {
    demo.setCondition("B");
    demo.resetDemo();
    expect(store.getState().condition).toBe("B");
  });
});
