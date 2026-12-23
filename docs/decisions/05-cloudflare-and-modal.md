# Cloudflare, with Modal for large jobs

**Choice.** The website and the answers will run on Cloudflare. Modal is only for training and large batch
jobs. Neither is set up yet: Cloudflare comes in sessions 12 and 17.

**Why.** Cloudflare serves files and small programs close to the user, stays on, and has a free level that
fits a small launch. The language model we plan to use runs there too. Modal starts a large machine when
needed and costs nothing when idle, but starting takes time, so no visitor should wait for it.

**Rejected**

- Modal for live answers: slow to start, or costly to keep running.
- A server of our own: one more thing that can fail at night.

**The cost.** Free limits on requests, computing time and AI use. We depend on one company for the live site,
so the calculator must work once the page has loaded.

**What would change it.** Traffic beyond the free limits, a price change, or the model leaving Cloudflare.
