import { describe, expect, it } from "vitest";
import { sittingReview } from "../src/logic/sittingReview";
import type { Item } from "../src/types";
import { item, resp } from "./helpers";

const items: Record<string, Item> = {
  a1: item("a1", "lecture-3", "assessment", { ku_id: "ku-a", correct_index: 0, explanation: "A1 because" }),
  a2: item("a2", "lecture-3", "assessment", { ku_id: "ku-a", correct_index: 2 }),
  b1: item("b1", "lecture-3", "assessment", { ku_id: "ku-b" }),
  old: item("old", "lecture-1", "assessment"),
};
const kus = [{ id: "ku-a", short_title: "Markov" }, { id: "ku-b", short_title: "Chebyshev" }];
const review = (answered: string[], responses: ReturnType<typeof resp>[]) =>
  sittingReview({ id: "lecture-3", lecture_n: 3, answered_ids: answered, started_at: 100 }, responses, (id) => items[id], kus, (t) => `Topic ${t}`);

describe("a finished lecture check's results", () => {
  it("scores each topic in the order asked; Not sure counts as not right", () => {
    const r = review(["b1", "a1", "a2"], [
      resp("b1", "lecture-3", "assessment", "not_sure", { at: 101 }),
      resp("a1", "lecture-3", "assessment", 0, { at: 102, correct: true }),
      resp("a2", "lecture-3", "assessment", 1, { at: 103, correct: false }),
    ]);
    expect(r.topics).toEqual([
      { ku_id: "ku-b", title: "Chebyshev", correct: 0, total: 1 },
      { ku_id: "ku-a", title: "Markov", correct: 1, total: 2 },
    ]);
    expect(r.answers.map((a) => [a.item_id, a.chosen, a.correct])).toEqual([["b1", "not_sure", null], ["a1", 0, true], ["a2", 1, false]]);
    expect(r.answers[1]).toMatchObject({ explanation: "A1 because", correct_index: 0, topic_title: "Markov" });
  });

  it("shows a question's figure with it in the review, and nothing extra for a question without one", () => {
    items.fig = item("fig", "lecture-3", "assessment", { ku_id: "ku-a", figure_svg: "<svg/>", figure_alt: "a chart" });
    const r = review(["fig", "b1"], [
      resp("fig", "lecture-3", "assessment", 0, { at: 101, correct: true }),
      resp("b1", "lecture-3", "assessment", 0, { at: 102, correct: true }),
    ]);
    expect(r.answers[0]).toMatchObject({ figure_svg: "<svg/>", figure_alt: "a chart" });
    expect("figure_svg" in r.answers[1]).toBe(false);
  });

  it("reads this sitting's answer, not one from an earlier sitting, and names a question without a KU by its lecture", () => {
    const r = review(["old"], [
      resp("old", "lecture-1", "assessment", 1, { at: 50 }),
      resp("old", "lecture-1", "assessment", 0, { at: 120 }),
    ]);
    expect(r.answers[0]).toMatchObject({ chosen: 0, correct: false, topic_title: "Topic lecture-1" });
    expect(r.topics).toEqual([{ ku_id: null, title: "Topic lecture-1", correct: 0, total: 1 }]);
  });
});
