# Why Fieldkit exists: the people, and the research behind each design choice

Fieldkit was built for the people the computer industry forgot: people with ADHD, autism, dyslexia or bipolar
disorder, people who never studied IT, people with no money, and people on old laptops.

For many of them the laptop is more than a tool. It is a friend that does not judge, and an AI model can become
their connection with the world: the way they reach out, ask, learn and get things done. That only works if the
software around the AI is calm, honest and predictable. Most AI tools are built by engineers, for engineers. They
assume you already know, they leave questions open, they flash and stripe the screen, and they bill you for every
word. Fieldkit is the opposite, on purpose. This page says why, and what the evidence says.

How to read this page:

- **Status** says how far each claim is checked. "Abstract checked" means the summary on the journal or library
  page was read and matches what we say. "Full text checked" means the paper itself was read. Anything less is
  marked plainly.
- **Limits** says what the evidence does NOT show. We would rather be corrected than wrong.
- Last checked: 2026-12-19 (citations against PubMed and publisher pages). Re-checked every three months (plan row G16.9), and whenever a feature cites it.

---

## 1. An open question is the anxiety itself

**What the research found.** In autistic people, intolerance of uncertainty (finding "not knowing" hard to bear)
is strongly linked to anxiety. A meta-analysis of 10 studies found a large pooled correlation, r = 0.62: uncertainty
accounted for about 38% of the variation in anxiety. The link grew slightly stronger as IQ increased.

- Jenkinson, R., Milne, E., Thompson, A. (2020). The relationship between intolerance of uncertainty and anxiety in
  autism: a systematic literature review and meta-analysis. *Autism*, 24(8), 1933-1944. doi:10.1177/1362361320932437.
  PMID 32564625. [PMC7539603](https://pmc.ncbi.nlm.nih.gov/articles/PMC7539603/)
- Status: citation and abstract checked against PubMed and the publisher (2026-12-19).
- Limits: participants were aged 4 to 24; studies differed a lot from one another; a correlation does not prove
  that uncertainty causes the anxiety (other studies suggest that direction, but do not prove it).

**What Fieldkit does about it.** Every decision Fieldkit asks of a person must answer the questions before they
are asked: the story behind it (who asked, what they were doing, why only you), what happens if you say yes, if you
say no, if you do nothing, the worst case, and whether it can be undone. Nothing is left hanging. Almost every
action has an undo (`fk undo`), and deleting goes to the Recycle Bin, never straight to nothing.

---

## 2. Short-term memory holds about four things, not seven

**What the research found.** The often-quoted "seven, plus or minus two" (Miller, 1956) was revised: when people
cannot group or rehearse items, short-term memory holds about four chunks (Cowan, 2001). ADHD, dyslexia and stress
narrow it further for many people.

- Miller, G. A. (1956). The magical number seven, plus or minus two. *Psychological Review*, 63(2), 81-97.
- Cowan, N. (2001). The magical number 4 in short-term memory: a reconsideration of mental storage capacity.
  *Behavioral and Brain Sciences*, 24(1), 87-114.
- Status: well-known sources, cited from the published record; not re-read in full for this page.
- Limits: "about four" is an average for adults in lab tasks; it varies by person and by material.

**What Fieldkit does about it.** The result first, then at most a few short blocks on the first screen, then the
one next step. A line that says which item you are looking at stays pinned at the top, so you never have to hold it
in your head while you scroll.

**The review screen (`fk review`), 2026-12-24.** The command given for one request used to open the whole list, and a
person told to press `A` presses it twice, to be done with it. That is normal, not a mistake, so the screen is built
for it. `fk review 679` shows request 679 and nothing else, and `A` or `A A` is the same one yes. On the main list
`A A` is a yes to all, on purpose; requests that are old or already built are left out and named, to be read alone.

**This is about everybody.** Both papers describe people in general, not a diagnosis. Four is what an ordinary adult
holds on a good day, so four is the most a Fieldkit screen may ask anyone to hold, and fewer is better.

---

## 3. Many neurodivergent minds see the whole web of connections

**What the research found.**

- **Autism.** Autistic thinking is often described as detail-first ("bottom-up"): the details are taken in before
  the whole is built. Some research (Remington and others) suggests a wider capacity to take in several things at
  once. Another model, monotropism, written by autistic researchers, says attention tends to go very deep into a
  few interests at a time.
  - Murray, D., Lesser, M., Lawson, W. (2005). Attention, monotropism and the diagnostic criteria for autism.
    *Autism*, 9(2), 139-156.
  - Dwyer, P., Sillas, Saron, C. D., Rivera, S. M. (2025). Investigating autistic hyperfocus and monotropism:
    limited convergence of event-related potentials, laboratory tasks, and questionnaire responses.
    [PMC13274634](https://pmc.ncbi.nlm.nih.gov/articles/PMC13274634/)
  - Status: secondary summaries checked; the 2025 study's abstract checked.
  - Limits: the two descriptions (wide versus deep) are still debated. In the 2025 study, autistic teenagers
    reported more hyperfocus, but lab tasks and brain recordings showed no group difference.
- **ADHD.** Young people with ADHD scored higher on catastrophizing (imagining the worst) than their peers, and
  catastrophizing rose with anxiety.
  - [PMC13776466](https://pmc.ncbi.nlm.nih.gov/articles/PMC13776466/): automatic and negative thought patterns in
    children and adolescents with ADHD (cross-sectional study).
  - Status: abstract checked. Limits: children and teenagers; one study; a questionnaire measure.
- **Dyslexia.** A 2022 review argues that dyslexia is a specialization in exploration: searching widely for new
  information and possibilities, at the cost of routine tasks such as reading and spelling.
  - Taylor, H., Vestergaard, M. D. (2022). Developmental dyslexia: disorder or specialization in exploration?
    *Frontiers in Psychology*, 13, 889245. doi:10.3389/fpsyg.2022.889245.
  - Status: abstract and university press release checked. Limits: a theoretical review of earlier studies, not a
    new experiment.
- **Bipolar disorder.** In Swedish population registers (about 300,000 patients in 2011, almost 1.2 million people
  in 2013), people with bipolar disorder and their healthy relatives were over-represented in artistic and
  scientific jobs. Reviews link this to "overinclusive" thinking: joining ideas that most people keep apart.
  - Kyaga, S., Lichtenstein, P., Boman, M., Hultman, C., Långström, N., Landén, M. (2011). Creativity and mental
    disorder: family study of 300 000 people with severe mental disorder. *British Journal of Psychiatry*, 199(5),
    373-379. doi:10.1192/bjp.bp.110.085316. PMID 21653945.
  - Kyaga, S., Landén, M., Boman, M., Hultman, C. M., Långström, N., Lichtenstein, P. (2013). Mental illness, suicide and creativity: 40-year prospective total population study.
    *Journal of Psychiatric Research*, 47(1), 83-90.
  - Johnson, S. L., Murray, G., Fredrickson, B., Youngstrom, E. A., Hinshaw, S., Bass, J. M., Deckersbach, T.,
    Schooler, J., Salloum, I. (2012). Creativity and bipolar disorder: touched by fire or burning with questions?
    *Clinical Psychology Review*, 32(1), 1-12. doi:10.1016/j.cpr.2011.10.001. PMID 22088366.
  - Greenwood, T. A. (2017). Positive traits in the bipolar spectrum: the space between madness and genius.
    *Molecular Neuropsychiatry*, 2(4), 198-212. doi:10.1159/000452416. PMID 28277566. [PMC5318923](https://pmc.ncbi.nlm.nih.gov/articles/PMC5318923/)
  - Status: Kyaga 2011, Johnson 2012 and Greenwood 2017 citations checked against PubMed and the publishers
    (2026-12-19); Kyaga 2013 from the Karolinska Institute press release; Fodor 1999 from the Johnson review only.
  - Limits: the advantage is clearest in mild forms (hypomania) and in relatives, and in a good mood (Fodor, 1999).
    In severe or stable bipolar disorder, tests often show no advantage, and sometimes a weaker "converging"
    performance. Creative jobs are not the same as creative thinking.

**What Fieldkit does about it.** A mind that pulls on every thread at once needs every thread answered, including
the negative ones. So each decision shows its consequences and its worst case before the person has to ask. You can
find any tool by saying what you want in your own words (`fk what my laptop is too hot`), in any order, instead of
memorising command names.

---

## 4. Overstimulation is real: calm screens

**What the research found.** Sensory sensitivity and intolerance of uncertainty together predict anxiety in
autistic adults.

- [PMC8635111](https://pmc.ncbi.nlm.nih.gov/articles/PMC8635111/): sensory sensitivity and intolerance of
  uncertainty influence anxiety in autistic adults.
- Status: abstract checked. Limits: one cross-sectional study.

**What Fieldkit does about it.** Text contrast of at least 4.5:1 (WCAG), colour themes the person chooses, colour
only on the words that matter, never stripes across the whole screen, the same layout on every screen, literal words
and no idioms (the British Dyslexia Association style guide; see `fieldkit/sitrep/__init__.py` for the sources).

---

## 5. Money and old hardware

Free forever, offline, with a small local AI model or none, and built to run on a 2010 laptop with 4 GB of memory.
People with the least money are the ones most often priced out of AI. This part needs no paper: it is a choice.

---

## What this page is for

These sources justify the design choices above. They may later support a research paper or a research grant on how
neurodivergent people use AI models. Every number here must stay true: if you find a mistake, open an issue and we
will fix it.
