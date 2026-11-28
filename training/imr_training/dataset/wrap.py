"""Turn task data into natural prompts (docs/SPEC.md, Step 1, "Make them look like prompts").

A bare question stays as it is. Task content is wrapped in an instruction drawn at random (from a
seeded RNG) from several hand-written phrasings. Multiple-choice questions are formatted with options.
"""

from __future__ import annotations

import random

# {x} is the content. Every kind has several phrasings so the model does not learn one template.
PHRASINGS: dict[str, list[str]] = {
    "explain_code": [
        "Explain what this code does:\n\n{x}",
        "Can you walk me through this function?\n\n{x}",
        "What does the following code do, step by step?\n\n{x}",
        "I found this in our codebase. What is it for and how does it work?\n\n{x}",
        "Explain this function in plain English:\n\n{x}",
        "Help me understand this code:\n\n{x}",
    ],
    "review_code": [
        "Review this code and point out any problems:\n\n{x}",
        "Can you do a code review of this? Bugs, style, edge cases.\n\n{x}",
        "What would you change in this function and why?\n\n{x}",
        "Please review the following code for correctness and readability:\n\n{x}",
        "Is there anything wrong with this code? Suggest improvements.\n\n{x}",
    ],
    "document_code": [
        "Write a docstring for this function:\n\n{x}",
        "Add clear comments and documentation to this code:\n\n{x}",
        "Document this function: what it takes, what it returns, and any side effects.\n\n{x}",
    ],
    "summarise": [
        "Summarise the following text:\n\n{x}",
        "Give me a short summary of this article:\n\n{x}",
        "TL;DR this for me:\n\n{x}",
        "Summarize the key points of the text below in a few sentences.\n\n{x}",
        "Can you condense this into a brief summary?\n\n{x}",
        "Write a one-paragraph summary of this:\n\n{x}",
    ],
    "summarise_one_line": [
        "Summarise this article in one sentence:\n\n{x}",
        "Give me a single-sentence summary of the following:\n\n{x}",
        "What is this text about, in one line?\n\n{x}",
    ],
    "translate": [
        "Translate this into {lang}:\n\n{x}",
        "Can you translate the following text to {lang}?\n\n{x}",
        "Please render this in {lang}:\n\n{x}",
        "How would you say this in {lang}?\n\n{x}",
    ],
    "classify_intent": [
        "Classify the intent of this {domain} customer message:\n\n{x}",
        "Which intent does this message to a {domain} assistant express? Give one label.\n\n{x}",
        'Label this {domain} query with its intent category:\n"{x}"',
        "What is the user trying to do here? Answer with a short intent name.\n\n{x}",
    ],
    "extract_entities": [
        "Extract the named entities (people, places, organisations) from this sentence:\n\n{x}",
        "List every person, location and organisation mentioned here:\n\n{x}",
        "Find the named entities in the text below and say what kind each one is.\n\n{x}",
    ],
    "extract_entities_fine": [
        "Extract all named entities from this passage and give each a fine-grained type "
        "(for example politician, river, sports team, award, software):\n\n{x}",
        "Tag every entity in the text below with a specific category, as a list of entity: type.\n\n{x}",
        "Pull out each named entity in this passage and classify it as precisely as you can.\n\n{x}",
    ],
    "extract_doc": [
        "From this bill, extract who it applies to, what it requires, the deadlines and penalties:\n\n{x}",
        "List the key provisions, dates, amounts and agencies named in the following legislation.\n\n{x}",
        "Go through this legal text and pull out every obligation it creates and on whom.\n\n{x}",
    ],
    "extract_doc_json": [
        "Read this bill and return a JSON list of its requirements, each with who must comply, what they "
        "must do and by when.\n\n{x}",
        "Extract the following from this bill as JSON: affected_parties, obligations, deadlines, "
        "amounts, agencies, amended_sections.\n\n{x}",
        "Turn this legislation into a JSON object with one entry per section: section number, what it "
        "changes, who it affects and any dates.\n\n{x}",
    ],
    "grammar": [
        "Fix the grammar in this sentence: {x}",
        "Correct any spelling and grammar mistakes:\n\n{x}",
        "Proofread this and fix the errors: {x}",
        "Make this grammatically correct: {x}",
        "Can you clean up the grammar here? {x}",
    ],
    "sql": [
        "Write a SQL query for this: {x}",
        "{x} Write the SQL.",
        "How do I write a SQL query that answers this: {x}",
        "Give me the SQL to answer: {x}",
    ],
    "sql_with_schema": [
        "Given this database schema:\n\n{schema}\n\nWrite a SQL query to answer: {x}",
        "Schema:\n{schema}\n\nQuestion: {x}\nWrite the SQL query.",
        "Here are my tables:\n\n{schema}\n\n{x} What query should I run?",
    ],
    "code_task": [
        "{x}",
        "Write a Python function for this: {x}",
        "Can you write code to do the following? {x}",
        "Implement this in Python: {x}",
        "I need a function that does this: {x}",
    ],
    "shell": [
        "What's the bash command to {x}",
        "Give me a shell command that will {x}",
        "How do I {x} from the terminal?",
        "Write a one-line bash command to {x}",
        "{x}",
    ],
    "fix_issue": [
        "{x}",
        "Here's a bug report from our repo. How would you fix it?\n\n{x}",
        "Can you help me fix this issue?\n\n{x}",
        "We got this issue filed. Find the cause and propose a fix.\n\n{x}",
    ],
    "plan_issue": [
        "Here's a feature request for our project. How should we design and implement it?\n\n{x}",
        "Plan the implementation for this issue: which parts of the code change, and in what order?\n\n{x}",
        "We need to tackle this. Outline an approach and the trade-offs.\n\n{x}",
    ],
    "creative": [
        "{x}",
        "Write a short story based on this prompt: {x}",
        "Story prompt: {x}\nWrite it.",
        "Write a piece of fiction from this idea: {x}",
    ],
    "fix_code": [
        "This {lang} code has a bug. Find it and fix it.\n\n{x}",
        "My {lang} function gives the wrong result. What's wrong with it?\n\n{x}",
        "Debug this {lang} code and explain the fix:\n\n{x}",
        "Something is off in this {lang} solution. Can you spot the bug?\n\n{x}",
    ],
    "edit_file": [
        "Here is my {lang} file:\n\n{x}\n\n{task}",
        "{task}\n\n{x}",
        "Can you update this {lang} so that: {task}\n\n{x}",
        "Change this {lang} code. {task}\n\n{x}",
    ],
    "tools": [
        "{x}\n\nYou can use these tools:\n{tools}",
        "Available tools:\n{tools}\n\nRequest: {x}",
        "You have access to the following functions:\n{tools}\n\n{x}",
        "{x}\n\nTools you may call:\n{tools}",
    ],
    "premises": [
        "Premises:\n{x}\n\nConclusion: {claim}\n"
        "Is the conclusion true, false, or uncertain given the premises?",
        "Given the following statements:\n{x}\n\nDoes it follow that {claim}? Answer true, false or unknown.",
        "{x}\n\nBased only on the above, is this true: {claim}",
    ],
    "passages": [
        "Read the passages and answer the question.\n\n{x}\n\nQuestion: {question}",
        "{x}\n\nUsing the information above, answer: {question}",
        "Here are some paragraphs:\n\n{x}\n\n{question}",
    ],
    "report": [
        "Summarise this section of a government report for a busy policymaker:\n\n{x}",
        "Write an executive summary of the following report excerpt, with the key findings and "
        "recommendations:\n\n{x}",
        "Pull out the main findings and recommendations from this report text:\n\n{x}",
        "Condense this report into a one-page brief:\n\n{x}",
    ],
    "multiple_choice": [
        "{x}\n\n{options}",
        "{x}\n\n{options}\n\nWhich option is correct?",
        "Answer the following question.\n\n{x}\n\n{options}",
        "{x}\n{options}\nPick the right answer and explain briefly.",
    ],
}

LANGUAGES = ["French", "German", "Spanish", "Italian", "Portuguese", "Japanese", "Chinese", "Hindi", "Arabic"]


def wrap(kind: str, content: str, rng: random.Random, **fields: str) -> str:
    """Wrap content with a randomly chosen phrasing of the given kind."""
    if kind not in PHRASINGS:
        raise KeyError(f"unknown wrap kind: {kind}")
    if kind == "translate" and "lang" not in fields:
        fields["lang"] = rng.choice(LANGUAGES)
    template = rng.choice(PHRASINGS[kind])
    return template.format(x=content.strip(), **fields).strip()


def format_options(options: list[str], labels: str = "ABCDEFGHIJ") -> str:
    if len(options) > len(labels):
        raise ValueError(f"too many options: {len(options)}")
    return "\n".join(f"{labels[i]}. {str(opt).strip()}" for i, opt in enumerate(options))


def multiple_choice(question: str, options: list[str], rng: random.Random) -> str:
    return wrap("multiple_choice", question, rng, options=format_options(options))
