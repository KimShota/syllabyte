import type { Href } from "expo-router";
import type { PrecheckView } from "@syllabyte/core/types";

/** Where a lecture check goes: its intro, or straight to the question it is on once started. */
export function precheckHref(check: PrecheckView): Href {
  return check.answered > 0
    ? { pathname: "/quiz/question", params: { sitting: check.sitting_id } }
    : { pathname: "/quiz", params: { sitting: check.sitting_id } };
}
