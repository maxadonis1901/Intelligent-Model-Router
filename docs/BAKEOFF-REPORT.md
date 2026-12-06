# Bake-off report

**GO: label the dataset with judge prompt v4.**

v4 is the only version left. v4 matches real difficulty clearly better than prompt length alone.

Tried on 600 prompts: 150 of our own, 300 exam questions and 150 GitHub issues, with 100 of them asked twice. Judge A is Claude, judge B is OpenAI. The runs cost $5.00.

## The versions side by side

The first four rows are read on our own prompts, and a version that breaks a limit is dropped. Order is compared by rank correlation: 1 is the same order, 0 is no relation.

|  | v3 | v4 | v4r | Limit |
|---|---|---|---|---|
| First replies that could not be read | 0.0% | 0.3% | 2.3% | at most 1% |
| A judge's raw scores in its fullest band | 45% | 43% | 48% | at most 45% |
| Prompts on one exact final score | 2.7% | 2.7% | 2.0% | at most 5% |
| How alike the two judges order the prompts | 0.91 | 0.89 | 0.90 | at least 0.60 |
| The same, over the whole sample | 0.91 | 0.90 | 0.90 |  |
| Claude against itself, asked twice | 0.98 | 0.97 | 0.96 |  |
| OpenAI against itself, asked twice | 0.98 | 0.98 | 0.98 |  |
| Prompts left without two usable labels | 0 | 0 | 5 |  |
| Cost | $1.31 | $1.57 | $2.12 |  |

Dropped:

- v3: a judge put 45% of its raw scores in one band (limit 45%)
- v4r: 2.3% of first replies could not be read (limit 1%); a judge put 48% of its raw scores in one band (limit 45%)

## Does the order match real difficulty?

Rank correlation between each scorer's order and the real one. Exam questions are ordered by how many of 112 open models got them wrong, inside each benchmark, and the figure is the middle one of the benchmarks. GitHub issues are ordered by people's rating of the time a fix takes. A version has to beat prompt length alone, which costs nothing to compute.

|  | v4 | prompt length alone |
|---|---|---|
| Exam questions (300) | 0.31 | -0.06 |
| GitHub issues (150) | 0.59 | 0.20 |

Exam questions, group by group:

|  | v4 | prompt length alone |
|---|---|---|
| gpqa (60) | 0.11 | 0.37 |
| gsm8k (60) | 0.53 | 0.22 |
| logiqa (60) | 0.31 | -0.08 |
| medmcqa (60) | 0.35 | -0.10 |
| mmlu (60) | 0.19 | -0.06 |

Is a gap real? The prompts were resampled 2,000 times. A gap is clear when the middle 95% of the resampled differences stay above zero and the gap is at least 0.03.

| Check | Better | Than | Gap | Interval | Clear |
|---|---|---|---|---|---|
| Exam questions | v4 | prompt length alone | +0.37 | +0.03 to +0.48 | yes |
| GitHub issues | v4 | prompt length alone | +0.39 | +0.22 to +0.55 | yes |

## How the scores spread

On our own prompts. A judge's raw scores may bunch up. The final score is a prompt's place in the order, so after flattening every band holds a fifth unless prompts tie.

### v3

Claude, raw scores:

```
trivial   0.0-0.2   24.7%  ██████████
simple    0.2-0.4   45.3%  ██████████████████
moderate  0.4-0.6   24.0%  ██████████
hard      0.6-0.8    6.0%  ██
expert    0.8-1.0    0.0%
```

OpenAI, raw scores:

```
trivial   0.0-0.2   14.7%  ██████
simple    0.2-0.4   38.7%  ███████████████
moderate  0.4-0.6   33.3%  █████████████
hard      0.6-0.8   12.7%  █████
expert    0.8-1.0    0.7%
```

Final score, after flattening:

```
trivial   0.0-0.2   19.3%  ████████
simple    0.2-0.4   20.7%  ████████
moderate  0.4-0.6   20.0%  ████████
hard      0.6-0.8   20.0%  ████████
expert    0.8-1.0   20.0%  ████████
```

### v4

Claude, raw scores:

```
trivial   0.0-0.2   29.3%  ████████████
simple    0.2-0.4   43.3%  █████████████████
moderate  0.4-0.6   24.0%  ██████████
hard      0.6-0.8    2.7%  █
expert    0.8-1.0    0.7%
```

OpenAI, raw scores:

```
trivial   0.0-0.2   15.3%  ██████
simple    0.2-0.4   32.7%  █████████████
moderate  0.4-0.6   38.0%  ███████████████
hard      0.6-0.8   14.0%  ██████
expert    0.8-1.0    0.0%
```

Final score, after flattening:

```
trivial   0.0-0.2   20.0%  ████████
simple    0.2-0.4   20.0%  ████████
moderate  0.4-0.6   20.0%  ████████
hard      0.6-0.8   20.0%  ████████
expert    0.8-1.0   20.0%  ████████
```

### v4r

Claude, raw scores:

```
trivial   0.0-0.2   30.4%  ████████████
simple    0.2-0.4   48.0%  ███████████████████
moderate  0.4-0.6   18.9%  ████████
hard      0.6-0.8    2.7%  █
expert    0.8-1.0    0.0%
```

OpenAI, raw scores:

```
trivial   0.0-0.2   18.0%  ███████
simple    0.2-0.4   26.7%  ███████████
moderate  0.4-0.6   42.7%  █████████████████
hard      0.6-0.8   12.7%  █████
expert    0.8-1.0    0.0%
```

Final score, after flattening:

```
trivial   0.0-0.2   20.3%  ████████
simple    0.2-0.4   19.6%  ████████
moderate  0.4-0.6   20.3%  ████████
hard      0.6-0.8   19.6%  ████████
expert    0.8-1.0   20.3%  ████████
```

## What the winner calls easy and hard

Our own prompts with the score v4 gives them, up to 3 from each band. Worth reading: does the order look right to you?

```
trivial
  0.00  can you play your guitar right now
  0.10  based on the debug utilites
  0.20  paraphrase this: A direct current (DC) generator works on the principle that a voltage is induced in a conduc…
simple
  0.20  when can i change my credit limit
  0.30  I am sure we had data from the Olympia swimmimg pool before Jan 19. Pls check the data again
  0.39  Read `git diff` again. Minimize the diff. Mimic the previously existing linebreaks and indentations whenever …
moderate
  0.40  add implied value to meet results
  0.49  which vae module should i use?
  0.60  You're almost certainly hitting the classic "SSE blocks the single-threaded server" problem — your Python ser…
hard
  0.61  20. Define the following operation for real numbers: $a \star b=a b+a+b$. If $x \star y=11$, $y \star z=-4$, …
  0.69  What is non-Euclidean data? What is non-Euclidean data? Here are some sub-questions - Where does this type of…
  0.80  When is it appropriate to add the HTML5 "autofocus" attribute to a page? For usability it can be useful to au…
expert
  0.80  Unable to mount location, Can't mount file I'm a new user to Ubuntu and I have a problem: I had Windows XP in…
  0.90  3R2 as DJ Mashiro - Happiness Breeze Ice - DJ Mashiro is dead or alive NEKO#ΦωΦ has just got a new maze game …
  1.00  How does Kant assert existence of the noumena, if indeed he does? According to Kant the thing-in-itself or no…
```
