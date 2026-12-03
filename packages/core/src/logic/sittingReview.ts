import type { Item, KuEntry, ResponseRecord, SittingReview, SittingState } from "../types";

/**
 * A finished lecture check's results: each answered question with the student's answer, grouped into a score per
 * topic (KU). "Not sure yet" counts as not right. A question asked in an earlier sitting too is read from this
 * sitting's answer only.
 */
export function sittingReview(
  st: Pick<SittingState, "id" | "lecture_n" | "answered_ids" | "started_at">,
  responses: readonly ResponseRecord[],
  itemOf: (id: string) => Item,
  kus: readonly Pick<KuEntry, "id" | "short_title">[],
  topicTitle: (topicId: string) => string,
): SittingReview {
  const titleOf = (it: Item) => kus.find((k) => k.id === it.ku_id)?.short_title ?? topicTitle(it.topic_id);
  const answers: SittingReview["answers"] = [];
  for (const id of st.answered_ids) {
    const it = itemOf(id);
    const r = [...responses].reverse().find((x) => x.item_id === id && x.context === it.context && x.at >= st.started_at);
    if (!r) continue;
    answers.push({
      item_id: id, ku_id: it.ku_id, topic_title: titleOf(it), stem: it.stem, options: it.options,
      ...(it.figure_svg ? { figure_svg: it.figure_svg, figure_alt: it.figure_alt ?? null } : {}),
      chosen: r.choice, correct_index: it.correct_index, correct: r.correct, explanation: it.explanation,
    });
  }
  const topics: SittingReview["topics"] = [];
  for (const a of answers) {
    let t = topics.find((x) => x.ku_id === a.ku_id && x.title === a.topic_title);
    if (!t) topics.push((t = { ku_id: a.ku_id, title: a.topic_title, correct: 0, total: 0 }));
    t.total += 1;
    if (a.correct === true) t.correct += 1;
  }
  return { sitting_id: st.id, lecture_n: st.lecture_n ?? 0, topics, answers };
}
