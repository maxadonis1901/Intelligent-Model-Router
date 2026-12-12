"""The Hugging Face Space: type a prompt, see where Intelligent Model Router would send it, and why."""

import gradio as gr
from explain import PROFILE_INFO, PROFILES, explain, routers

BY_PROFILE = routers()
BY_PROFILE["balanced"].warm_up()  # load the model now, so the first visitor does not wait for it

LABELS = {PROFILE_INFO[name]["label"]: name for name in PROFILES}

EXAMPLES = [
    "thanks!",
    "what are my upcoming tasks",
    "Fix the typo in the README heading.",
    "Write a unit test for the parse_date helper covering empty input and leap years.",
    "Refactor this 400-line Express server into controllers, services and a repository layer.",
    "The login test passes locally but fails on CI about one run in five. Find the race.",
    "Review this SQL query builder for injection risks and fix what you find.",
    "Design a rate limiter for our API gateway that holds across three regions with no shared clock.",
    "Prove that the halting problem is undecidable and relate it to Rice's theorem.",
]

INTRO = """
# Intelligent Model Router

Type a prompt. A small model reads it and says what kind of work it is and how hard it is, and the router
picks the Claude model it needs: **Haiku** for easy asks, **Sonnet** and **Opus** for most work, **Fable**
for the hardest. It runs on CPU right here; nothing is sent to any other service and your prompts are not
saved.

[GitHub](https://github.com/sherwinvishesh/Intelligent-Model-Router) ·
[Website](https://sherwinvishesh.github.io/Intelligent-Model-Router/) ·
[The model](https://huggingface.co/sherwinvishesh/intelligent-model-router-engine) ·
[The dataset](https://huggingface.co/datasets/sherwinvishesh/intelligent-model-router-dataset) ·
`pip install intelligent-model-router`
"""

PROFILES_NOTE = "\n".join(
    f"- **{PROFILE_INFO[name]['label']}:** {PROFILE_INFO[name]['summary']}" for name in PROFILES
)


def table(rows: list[list[str]]) -> str:
    if not rows:
        return ""
    lines = ["#### The same prompt on every profile", ""]
    lines += [f"- {label}: **{model}**. {why.capitalize()}." for label, model, why in rows]
    return "\n".join(lines)


def run(prompt: str, profile: str):
    try:
        answer = explain(prompt, BY_PROFILE, LABELS.get(profile, "balanced"))
    except ValueError as err:
        return str(err), None, ""
    return answer.summary, answer.levels or None, table(answer.profiles)


with gr.Blocks(title="Intelligent Model Router") as demo:
    gr.Markdown(INTRO)
    with gr.Row():
        with gr.Column(scale=5):
            prompt = gr.Textbox(
                label="Prompt", lines=5, placeholder="Paste a prompt you would give a coding assistant"
            )
            profile = gr.Radio(list(LABELS), value="Balanced", label="Profile")
            go = gr.Button("Route it", variant="primary")
            gr.Examples(EXAMPLES, inputs=prompt, label="Try one")
        with gr.Column(scale=6):
            summary = gr.Markdown("Type a prompt, or pick one of the examples.")
            levels = gr.Label(label="How sure the model is of each level", num_top_classes=5)
    by_profile = gr.Markdown()
    gr.Markdown("### The profiles\n" + PROFILES_NOTE)

    outputs = [summary, levels, by_profile]
    go.click(run, [prompt, profile], outputs)
    # Typing, picking an example or changing the profile routes again; only the latest edit is run.
    for event in (prompt.change, profile.change):
        event(run, [prompt, profile], outputs, trigger_mode="always_last", show_progress="hidden")

if __name__ == "__main__":
    demo.queue(default_concurrency_limit=2).launch()
