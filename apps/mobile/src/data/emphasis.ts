import type { Emphasis } from "@syllabyte/core/types";
import type { IconName } from "@/components/Icon";

/**
 * The explanation emphasis a student picks before each lecture's check (plan/explanation-emphasis-plan.md D7). The
 * words fit maths and CS courses alike: "equations or code", never equations alone.
 */
export const EMPHASIS_OPTIONS: { id: Emphasis; label: string; description: string; icon: IconName }[] = [
  { id: "intuition", label: "More intuition", description: "More pictures, analogies and concrete examples.", icon: "lightbulb-outline" },
  { id: "balanced", label: "Balanced", description: "Intuition, the key equations or code, and a worked example.", icon: "balance" },
  { id: "formal", label: "More formal detail", description: "Precise definitions and notation, and every step with its reason (derivations or code traces).", icon: "functions" },
];

export const emphasisLabel = (e: Emphasis) => EMPHASIS_OPTIONS.find((o) => o.id === e)!.label;
