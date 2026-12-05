# AI usage

**Tool:** Claude Code (Claude Sonnet 5.5). It wrote the code, tests and a first draft of these documents, and ran the commits. I did not review the code line by line during the build.

**Before the first commit:** I discussed the plan with Claude and set up Docker images and GitHub SSH access. No code was written then.

**Key prompts (mine):** shared the challenge brief and asked for a plan; "use python3.11 using docker"; "use postgresql"; "start".

**What I changed:** Claude first suggested SQLite and a local Python install; I chose PostgreSQL and Python 3.11 in Docker.

**What was found wrong and corrected during the build (by Claude, through testing):**
- Port 8000 was already taken on my machine, so the port became configurable.
- Tests could not import the app until `pytest.ini` set the path.
- `NaN`, `1e999` or a broken unicode character caused a 500, because the error echoed the input.
- A transaction dated year 0001 was accepted.

**Design options Claude set aside:** floats for money, stored running balances, check-then-insert duplicate detection, editing or deleting wrong entries.
