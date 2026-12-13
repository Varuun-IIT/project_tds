# TDS Project 2 agent

A Telegram agent that handles @tdsiitmbot tasks from GitHub Actions while your computer is off.

- `agent.py` listens to the bot chat and, optionally, your project group.
- `solver.py` has Claude solve the task with code and web search, then reviews the answer before sending.
- `sandbox.py` runs that code in a Docker container that has no access to your keys or session.

A report of every answer goes to your Telegram **Saved Messages**.

## Setup

1. **Telegram API keys.** Sign in at <https://my.telegram.org>, open *API development tools*,
   create an app, and note `api_id` and `api_hash`.
2. **Claude token.** With a Claude subscription, run `claude setup-token` and keep the
   `sk-ant-oat01-…` value it prints.
3. **Session string.** On your own computer:

   ```
   python -m pip install -r requirements.txt
   python login.py
   ```

   Enter your phone number and the sign-in code there. Do not paste the output into any chat.
4. **Secrets.** In the repository: *Settings → Secrets and variables → Actions → New repository secret*.

   | Name | Value |
   |---|---|
   | `TG_API_ID` | from step 1 |
   | `TG_API_HASH` | from step 1 |
   | `TG_SESSION` | from step 3 |
   | `CLAUDE_CODE_OAUTH_TOKEN` | from step 2 |
   | `TG_GROUP` | your P2 group's id or exact title (optional, listed by `login.py`) |

5. **Start.** *Actions → agent → Run workflow*. The log should say `listening`.
6. **Test.** Send `/test_agent` and `/notifications on` to @tdsiitmbot, then close your laptop.
   Check Saved Messages for the report.

Optional repository *variables*: `CLAUDE_MODEL` (default `claude-opus-5-5`) and
`CLAUDE_EFFORT` (default `medium`).

## Things to know

- Tasks use your Claude subscription's usage limits. If they are used up, tasks fail until reset.

- Each run lasts about 5 h 40 min and then starts the next one. A schedule restarts it after a crash.
- **To stop:** *Actions → agent → ⋯ → Disable workflow*, then cancel the running run.
- Do not run `agent.py` anywhere else with the same session while the workflow is running.
- To revoke access: Telegram → *Settings → Devices*, end the session.
- Anyone with write access to this repository can read the secrets through a workflow, so add no
  collaborators you would not trust with your Telegram account.
- GitHub's terms limit Actions to work related to the repository's software project. A permanently
  running bot is a grey area, and GitHub can disable workflows it considers misuse.

## Tests

```
python -m unittest discover -s tests
```
