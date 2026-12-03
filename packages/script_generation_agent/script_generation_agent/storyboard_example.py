"""
The worked examples in the storyboard prompt: one whole storyboard per level, each on an idea that is not one of
the pilots, filled in the way the writer should fill that level's plan (sequence.py: every video opens with its
goal; plan/instructional-sequences-plan.md):

  - Level 1 (Foundations): a matrix times a vector: the goal, a naive question answered at once, the intuition, the
    idea explained, then a full step-by-step worked example with each step named; no wrong idea;
  - Level 2 (Core): linear search: the goal in a familiar problem, a predicted approach that is wrong and refuted at
    once, then one worked example with the key steps (written hook-first, reordered by goal_first);
  - Level 3 (Advanced): insertion sort: the goal in a challenge, a chosen strategy that rests on a wrong assumption,
    the assumption tested, then short worked reasoning on a reversed list.

They use different templates (a grid with a formula, a list of cells, bars), so the writer sees each in use.
tests/test_storyboard.py checks that each matches skeleton(level), passes validate_dialogue and the call checker
with nothing for code to fix, so the prompt never shows a storyboard the pipeline would reject.

{explainer} and {peer} are the cast's names.
"""

from __future__ import annotations

EXAMPLE_KU = "Linear search: checking a list one cell at a time, and counting the checks"

EXAMPLE = {
    "title": "Linear search, one check at a time",
    "colour_key": [{"term": "list", "colour": "BLUE"}, {"term": "target", "colour": "GOLD"}],
    "prepare": [
        ("b1_peer_question",
         ['lst = ArrayBars(values=[4, 9, 2, 7, 5, 1], title="unsorted list")', 'q = Note(text="where is 7?", colour="GOLD")'],
         "Real question: how does a program find a number it can't see?"),
        ("b2_explainer_build",
         ["q.remove()", 'lst.point(name="i", index=0)'],
         "It looks at one cell at a time, starting from the very first one."),
    ],
    "initiate": [
        ("b1_peer_question",
         [],
         "Okay, but why should I care how many cells it looks at?"),
        ("b2_explainer_objective",
         ['lst.highlight(indices=[0, 5], colour="TEAL")'],
         "You'll be able to count the checks linear search makes, from the first cell to the last."),
    ],
    "deliver_1": [
        ("b1_explainer_question",
         ["lst.clear()", "lst.scan(index=0, target=7)"],
         "{peer}, if seven is here, how many cells do we check?"),
        ("b2_peer_answer_wrong_idea",
         ['lst.ghost(indices=[3], text="jump straight to 7?")'],
         "Just one, no cap: we jump straight to seven."),
        ("b3_explainer_feedback",
         ["lst.clear()", "lst.scan(index=1, target=7)", "lst.scan(index=2, target=7)"],
         "We can't jump, because nothing tells us where seven is, so we check each cell in order."),
        ("b4_peer_build",
         ["lst.scan(index=3, target=7)"],
         "So we keep checking until a cell matches seven, right here."),
        ("b5_explainer_build",
         ["lst.found(index=3)"],
         "Right, that took four checks: one for each cell up to the match."),
    ],
    "deliver_2": [
        ("b1_explainer_build",
         ["lst.restore()", "lst.clear()", 'lst.counter(label="checks", value=0)', 'lst.point(name="i", index=0)'],
         "Now search the same list for one, which sits in the last cell."),
        ("b2_peer_question",
         ['lst.highlight(indices=[5], colour="GOLD")'],
         "Okay, that's fair. But why can't the search just skip ahead?"),
        ("b3_explainer_feedback",
         ["lst.scan(index=0, target=1)", "lst.scan(index=1, target=1)", "lst.scan(index=2, target=1)"],
         "Because any cell could hold it, and a skipped cell might be the match."),
        ("b4_explainer_predict",
         ["lst.scan(index=3, target=1)", "lst.scan(index=4, target=1)"],
         "Pause: how many checks to reach the last cell?"),
        ("b5_peer_build",
         ["lst.scan(index=5, target=1)"],
         "Six checks, one per cell, because one is at the very end."),
        ("b6_explainer_build",
         ["lst.found(index=5)"],
         "Yes, one is found at the sixth check: the worst case looks at every cell."),
    ],
    "end": [
        ("b1_peer_check",
         ['lst.highlight(indices=[0, 1, 2, 3, 4, 5], colour="TEAL")'],
         "So linear search checks the cells one by one, each at most once."),
        ("b2_explainer_check",
         ['lst.point(name="i", index=5)'],
         "Exactly, and in the worst case it checks every cell before it finds the target."),
    ],
}

EXAMPLE_L1_KU = "Multiplying a matrix by a vector: each row of the matrix gives one part of the result"

EXAMPLE_L1 = {
    "title": "Where a matrix sends a vector",
    "colour_key": [{"term": "vector", "colour": "GOLD"}, {"term": "matrix", "colour": "BLUE"}],
    "prepare": [
        ("b1_explainer_objective",
         ['grid = LinearMap2D(matrix=[[2, 0], [1, 1]], vectors=[{"name": "v", "x": 1, "y": 2, "colour": "GOLD"}], extent=4)'],
         "By the end, you'll be able to work out where a matrix sends a vector."),
        ("b2_peer_question",
         ['grid.highlight_vector(name="v", colour="YELLOW")'],
         "Can't a matrix just stretch the arrow, like times two? I'm lowkey lost."),
    ],
    "initiate": [
        ("b1_explainer_build",
         ["grid.apply(keep_ghost=True)"],
         "Watch the arrow at one, two: it doesn't only stretch, it turns too."),
        ("b2_peer_question",
         ["grid.reset()"],
         "Okay, but what even is a matrix, exactly?"),
        ("b3_explainer_feedback",
         ["grid.show_matrix()"],
         "{peer}, a matrix is a grid of numbers: each row builds one part of the new vector."),
    ],
    "deliver_1": [
        ("b1_explainer_build",
         ["grid.apply()"],
         "The arrow at one, two lands at two, three: the matrix mixes its parts."),
        ("b2_peer_question",
         [],
         "Wait, why would mixing the parts change the direction?"),
        ("b3_explainer_feedback",
         [r'grid.note(tex="(1, 2) \to (2, 3)")'],
         "Because each new part uses both old parts, so the arrow can turn as well as stretch."),
        ("b4_peer_build",
         ["grid.reset()", "grid.apply(keep_ghost=True)"],
         "So the old arrow stays as a ghost, and the new one points elsewhere."),
        ("b5_explainer_build",
         ['grid.highlight_vector(name="v", colour="GOLD")'],
         "That's exactly what matrix times vector means: each row mixes the parts."),
    ],
    "deliver_2": [
        ("b1_explainer_build",
         ["grid.reset()", 'grid.remove_vector(name="v")', 'grid.add_vector(name="u", x=2, y=1, colour="GOLD")'],
         "Now a full example: the vector two, one, top part then bottom."),
        ("b2_peer_question",
         [r'eq = EquationSteps(tex="A u = (?, ?)")'],
         "Bet. So how do we even start on the first number?"),
        ("b3_explainer_build",
         [r'eq.then(tex="2 \cdot 2 + 0 \cdot 1 = 4")'],
         "Step one, the top part: two times two plus zero times one, four."),
        ("b4_peer_build",
         [r'eq.highlight(part="2 \cdot 2 + 0 \cdot 1")'],
         "So the top row built the top number, using both parts of u."),
        ("b5_explainer_predict",
         [r'eq.then(tex="1 \cdot 2 + 1 \cdot 1 = ?")'],
         "Step two. Pause: what does the bottom row give?"),
        ("b6_peer_build",
         [r'eq.rewrite(tex="1 \cdot 2 + 1 \cdot 1 = 3")', "grid.apply()"],
         "One times two plus one times one is three: u lands at four, three."),
    ],
    "end": [
        ("b1_peer_check",
         ["eq.box()"],
         "So a matrix moves a vector, and each row gives one part of the result."),
        ("b2_explainer_check",
         ['grid.highlight_vector(name="u", colour="GOLD")'],
         "Exactly: each row times the vector gives one part of the answer."),
    ],
}

EXAMPLE_L3_KU = "Insertion sort: its cost depends on how sorted the input already is"

EXAMPLE_L3 = {
    "title": "Insertion sort's cost follows the input",
    "colour_key": [{"term": "values", "colour": "BLUE"}, {"term": "comparisons", "colour": "TEAL"}],
    "prepare": [
        ("b1_explainer_objective",
         ['bars = ArrayBars(values=[1, 2, 3, 4, 5], style="bars", title="already sorted")'],
         "You'll be able to judge insertion sort's cost from how sorted its input already is."),
        ("b2_peer_question",
         ["bars.highlight(indices=[1])"],
         "Make it make sense: what does insertion sort do with a list that's already sorted?"),
    ],
    "initiate": [
        ("b1_explainer_question",
         ["bars.highlight(indices=[2])"],
         "{peer}, does it still compare three with every value before it?"),
        ("b2_peer_answer_wrong_idea",
         ['bars.ghost(indices=[0, 1], text="compare with all?")'],
         "I'm calling it: yes, every earlier value, no matter what."),
    ],
    "deliver_1": [
        ("b1_explainer_feedback",
         ["bars.clear()", "bars.insertion_step()"],
         "No: a value moves left only past larger ones, and stops at the first smaller one."),
        ("b2_peer_question",
         [],
         "Wait, so why does a smaller left neighbour end it right away?"),
        ("b3_explainer_feedback",
         ["bars.insertion_step()"],
         "Because everything to its left is already sorted, so nothing further left is larger."),
        ("b4_explainer_build",
         ["bars.insertion_step()", "bars.insertion_step()"],
         "So on sorted input each new value makes one comparison: four in all, linear time."),
    ],
    "deliver_2": [
        ("b1_peer_question",
         ['bars = ArrayBars(values=[5, 4, 3, 2, 1], style="bars", title="reversed")'],
         "Say less. But how sure are we that a reversed list costs more?"),
        ("b2_explainer_build",
         ["bars.insertion_step()", "bars.insertion_step()"],
         "Each new value is smaller than all before it, so it passes every one: one, then two."),
        ("b3_explainer_predict",
         [],
         "Pause: how many comparisons for all five reversed values?"),
        ("b4_peer_build",
         ["bars.insertion_step()", "bars.insertion_step()"],
         "One plus two plus three plus four is ten: about n squared over two."),
    ],
    "end": [
        ("b1_peer_check",
         ['bars.highlight(indices=[0, 1, 2, 3, 4], colour="TEAL")'],
         "So insertion sort's cost tracks how far its input is from sorted."),
        ("b2_explainer_check",
         ['bars.highlight(indices=[0, 1, 2, 3, 4], colour="GOLD")'],
         "Yes: sorted input costs n minus one comparisons, reversed input about n squared."),
    ],
}


def goal_first(example: dict) -> dict:
    """A Level 2 example written hook-first (the peer's hook, the explainer's reply, the peer asking what it is for,
    the objective; the misconception cycle in deliver_1) reordered to the goal-first Level 2 plan
    (sequence.py): prepare = the objective, then the hook; initiate = the question that invites the wrong idea and
    the wrong idea (the predicted approach); deliver_1 = its correction and the two build lines. Each line keeps its
    own words; the opening goal draws what the hook, its reply and the old objective drew (the picture the goal is
    about), and the hook keeps the what-for question's calls."""
    if [f for f, *_ in example["prepare"]] != ["b1_peer_question", "b2_explainer_build"]:
        return example  # already goal-first
    (_, hook_draw, hook), (_, reply_draw, _reply) = example["prepare"]
    (_, why_draw, _why), (_, goal_draw, goal) = example["initiate"]
    ask, wrong, fix, step, last = example["deliver_1"]
    return {
        **example,
        "prepare": [("b1_explainer_objective", list(hook_draw) + list(reply_draw) + list(goal_draw), goal),
                    ("b2_peer_question", list(why_draw), hook)],
        "initiate": [("b1_explainer_question", ask[1], ask[2]),
                     ("b2_peer_answer_wrong_idea", wrong[1], wrong[2])],
        "deliver_1": [("b1_explainer_feedback", fix[1], fix[2]),
                      ("b2_peer_build", step[1], step[2]),
                      ("b3_explainer_build", last[1], last[2])],
    }


EXAMPLES = {1: (EXAMPLE_L1_KU, EXAMPLE_L1), 2: (EXAMPLE_KU, goal_first(EXAMPLE)), 3: (EXAMPLE_L3_KU, EXAMPLE_L3)}

SEGMENT_KEYS = ["prepare", "initiate", "deliver_1", "deliver_2", "end"]


def render_example(*, explainer: str, peer: str, level: int = 2) -> str:
    """The level's example as the prompt shows it: each beat's field, its calls, then its line."""
    ku, example = EXAMPLES[level]
    lines = [f"Knowledge Unit: {ku}", f"title: {example['title']}",
             "colour_key: " + ", ".join(f"{t['term']} = {t['colour']}" for t in example["colour_key"])]
    for key in SEGMENT_KEYS:
        lines.append(f"{key}:")
        for field, draw, narration in example[key]:
            lines.append(f"  {field}:")
            lines.append(f"    draw: {draw}")
            lines.append(f"    narration: {narration.format(explainer=explainer, peer=peer)}")
    return "\n".join(lines) + "\n"
