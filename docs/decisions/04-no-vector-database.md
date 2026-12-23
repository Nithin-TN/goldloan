# No vector database or LangGraph for now

**Choice.** Search by words, later with meaning, compared against every fact directly. The steps of an answer
are plain code. Nothing of this is built yet beyond the word search.

**Why.** There are a few hundred citations. Comparing a question with all of them is instant and exact. A
vector database gives up exactness for speed at sizes we do not have. The steps of an answer are fixed:
filter by lender and date, search, explain, check. LangGraph helps when a system chooses its own steps.

**Rejected.** Vectorize, Pinecone and similar. LangChain and LangGraph.

**The cost.** We write and test the few steps ourselves.

**What would change it.** More than about 10,000 pieces of text, or a need for the system to choose its own
steps. Session 10 measures search, and drops any part that adds nothing.
