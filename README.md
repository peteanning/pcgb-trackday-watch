# pcgb-trackday-watch

This tool checks the Porsche Club GB [All Track Days](https://www.porscheclubgb.com/shop/tickets/all-track-days) shop page every 30 minutes. When a new track day is published, it sends a push notification to your phone. It runs as a GitHub Actions workflow, which [cron-job.org](https://cron-job.org) starts every 30 minutes, and stores what it has seen in `state.json` in this repository.

## What it does

On each run, the watcher:

1. Fetches the listing page and extracts each event: URL, title and price as shown.
2. Uses the lower-case event path, without query string or trailing slash, as the event key.
3. Compares the keys with `state.json`. For each event it has not seen before, it fetches the event page once to read the event date, including the year.
4. Sends one notification that lists every new event, with title, price, date and link. The notification has a booking button for each new event, labelled with the event's date (for example **Book 05 April**). ntfy shows at most 3 buttons, so the links in the message text cover any further events.
5. Writes `state.json`, and the workflow commits the file if it changed.

The watcher handles these cases:

| Case | Behaviour |
|---|---|
| First run, no `state.json` | Records the current events and sends one "Watcher initialised, N events tracked" message. Sends no new-event notifications. |
| Event removed from the page | Sends no notification. Keeps the record, and its `last_seen` shows when the event was last listed. |
| Slug reused in a later year | Slugs contain the day and month but not the year. If a stored event's date has passed and the slug is listed again, the watcher reads the event page. If the date has changed, it treats the event as new and replaces the record. If the date has not changed, the old listing is still up and the watcher sends nothing. |
| Fetch fails, returns a status other than 200 or 304, or the page has no events | Sends a warning on the first failure, then at most one warning every 24 hours while the failure continues. The next successful run clears the failure. |
| Server returns `ETag` or `Last-Modified` | Sends `If-None-Match` or `If-Modified-Since` on the next run and treats 304 as "no change". The site did not send either header when this tool was written (December 2026). |

The watcher updates `last_checked` and `last_seen` at most once a day. This gives one commit a day and keeps the history short.

The watcher is read-only. It does not sign in, add to the basket or submit any form, and it does not send the site's cookies back. It sends this User-Agent:

```
pcgb-trackday-watch/1.0 (+https://github.com/peteanning/pcgb-trackday-watch)
```

Each request has a 20 second timeout and up to 2 retries with back-off. The watcher waits 2 seconds before each event page request.

## Set up

1. Install the ntfy app on your phone ([Android](https://play.google.com/store/apps/details?id=io.heckel.ntfy) or [iOS](https://apps.apple.com/app/ntfy/id1625396347)).
2. Choose a topic name that is hard to guess, for example `pcgb-` followed by a random string. Anyone who knows the topic can read and send messages on it.
3. In the ntfy app, subscribe to the topic on the `ntfy.sh` server.
4. In the GitHub repository, go to **Settings**, then **Secrets and variables**, then **Actions**, and add a repository secret called `NTFY_TOPIC` with the topic name.
5. Go to **Settings**, then **Actions**, then **General**, and under **Workflow permissions** make sure GitHub Actions can write to the repository. The workflow also sets `contents: write`.
6. Start the first run from the terminal:

   ```
   gh workflow run watch.yml
   ```

   The run creates and commits `state.json`, and your phone receives the "PCGB watcher initialised" message.

7. Set up the external schedule, as described in the next section.

## Schedule the runs with cron-job.org

GitHub's own `schedule` event is not reliable enough for this tool. On 8 and 9 December 2026 it started 1 of about 24 expected runs, because GitHub delays or drops scheduled runs when Actions is busy. Instead, [cron-job.org](https://cron-job.org), a free service, starts the workflow through the GitHub API at 17 and 47 minutes past each hour.

Do not schedule it more often than every 15 minutes.

### Create a GitHub token

1. Go to [Fine-grained personal access tokens](https://github.com/settings/personal-access-tokens/new).
2. In **Token name**, enter `cron-job.org pcgb-trackday-watch`.
3. In **Expiration**, choose the longest period you are allowed and put a reminder in your calendar to renew the token before it expires.
4. Under **Repository access**, select **Only select repositories** and choose `pcgb-trackday-watch`.
5. Under **Permissions**, set **Actions** to **Read and write**. Leave all other permissions as they are. GitHub adds **Metadata: Read-only** itself.
6. Select **Generate token** and copy the token. GitHub shows it only once.

The token can start and cancel workflows in this repository and nothing else. It cannot read or change the code. Store it only in cron-job.org, never in the repository.

### Create the cron job

1. Sign up at [cron-job.org](https://console.cron-job.org/signup) and sign in.
2. Select **Create cronjob**.
3. On the **Common** tab, enter:
   - **Title**: `pcgb-trackday-watch`
   - **URL**: `https://api.github.com/repos/peteanning/pcgb-trackday-watch/actions/workflows/watch.yml/dispatches`
   - **Execution schedule**: **Custom**, with **Minutes** set to 17 and 47, and every hour, day, month and weekday selected
4. On the **Advanced** tab, enter:
   - **Request method**: `POST`
   - **Headers**: add these 4 headers, replacing `<TOKEN>` with the token from the previous section

     | Key | Value |
     |---|---|
     | `Accept` | `application/vnd.github+json` |
     | `Authorization` | `Bearer <TOKEN>` |
     | `X-GitHub-Api-Version` | `2022-11-28` |
     | `Content-Type` | `application/json` |

   - **Request body**: `{"ref":"main"}`
5. On the **Notifications** tab, turn on notifications for failed executions, so cron-job.org emails you if GitHub rejects the request, for example after the token expires.
6. Select **Create**, then open the job and select **Test run**. GitHub returns `204 No Content` when it accepts the request.

Check that the run started:

```
gh run list --workflow watch.yml
```

Runs started by cron-job.org show `workflow_dispatch` as the event.

If cron-job.org stops calling the API, the watcher stops checking and sends no warning, because no run starts. The failure emails from cron-job.org cover the token and the GitHub API. The cron-job.org dashboard shows the history of each call.

## Run and test locally

You need Python 3.12 and [uv](https://docs.astral.sh/uv/).

Install the dependencies and run the tests:

```
uv sync
uv run pytest
```

The tests use saved copies of the listing page and one event page in `tests/fixtures/`, so they make no network requests.

Run the watcher against the live site without sending notifications:

```
DRY_RUN=1 STATE_PATH=/tmp/pcgb-state.json uv run python -m pcgb_watch.main
```

`DRY_RUN=1` prints each notification instead of sending it. `STATE_PATH` keeps the local state away from the committed `state.json`, which only the workflow should write. Run the command twice: the first run records the events and the second reports no new events. To see a new-event notification, delete one entry from the state file and run it again.

To send a real test notification, set `NTFY_TOPIC` instead of `DRY_RUN`.

| Variable | Purpose | Default |
|---|---|---|
| `NTFY_TOPIC` | ntfy topic to post to | none, required unless `DRY_RUN` is set |
| `NTFY_SERVER` | ntfy server | `https://ntfy.sh` |
| `DRY_RUN` | `1` prints notifications instead of sending them | not set |
| `STATE_PATH` | location of the state file | `state.json` |

## Change the notification channel

Every channel in `src/pcgb_watch/notify.py` has the same method:

```python
def send(
    self,
    title: str,
    body: str,
    url: str | None = None,
    priority: str = "default",
    buttons: Sequence[Button] = (),
) -> None: ...
```

`priority` is `high` for new events and `default` for the initialised message and warnings. `url` is the event link when there is exactly one new event. `buttons` holds one booking link for each new event. A channel that has no buttons can ignore `buttons`, because the message text already contains every link.

To add a channel such as Pushover or Telegram:

1. Add a class with a `send` method to `notify.py`. Map `priority` to the service's own priority levels, and `buttons` to the service's link buttons if it has them.
2. In `notifier_from_env`, return the new class when its settings are present, for example `PUSHOVER_TOKEN` and `PUSHOVER_USER`.
3. Add the settings as repository secrets and pass them to the **Run watcher** step in `.github/workflows/watch.yml`.
4. Add a test in `tests/test_notify.py` that uses `httpx.MockTransport`, so the test sends no real messages.

Use `httpx` for the request. It is already a dependency.

## How it reads the page

The page is server-rendered HTML. The parser in `src/pcgb_watch/parse.py` does not depend on CSS class names:

- An event is any link whose path starts with `/shop/tickets/all-track-days/` (case-insensitive) and has one further path segment. Each card has 2 links to the same event, and the parser keeps one event per key.
- The title is the link text, or the link's `title` attribute if the text is empty.
- The price is the first `£` amount in the smallest element around the link, provided that element links to no other event. This stops the parser taking the basket total or a neighbouring card's price.
- The event date is the text after `Date:` on the event page, for example `05 April 2027`.

If the page layout changes so that no events are found, the watcher sends a warning (see the table in "What it does").

## Known limitations

- The listing had 2 events and no page navigation when this tool was written. If the site splits the list into pages, it is likely to use form postbacks. The watcher does not submit forms, so it would see only the first page.
- If a stored event's date has passed and the event is still listed, the watcher reads that event's page on each run to check for a reused slug.
- The watcher compares dates in UTC.

## Repository layout

| Path | Contents |
|---|---|
| `src/pcgb_watch/fetch.py` | HTTP requests, retries and conditional headers |
| `src/pcgb_watch/parse.py` | HTML parsing, with no network or file access |
| `src/pcgb_watch/state.py` | reading and writing `state.json` |
| `src/pcgb_watch/notify.py` | notification channels |
| `src/pcgb_watch/main.py` | the check that runs every 30 minutes |
| `.github/workflows/watch.yml` | the watcher run, started by cron-job.org, and the state commit |
| `.github/workflows/test.yml` | tests on every push |
