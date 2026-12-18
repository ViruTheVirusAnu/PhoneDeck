# 30-day launch plan

**Goal:** stars and contributors first, installs second. A star is a bookmark from someone who might test, file an
issue or send a patch; a download without context is just a number.

**Realistic first-month target:** 50–150 stars, 300–800 APK downloads, 2–3 creator mentions. A stretch launch with a
good demo video and one front-page post can beat that, but do not plan around it.

**The one metric that matters:** the number of people who get from "interesting" to "paired and tapping buttons".
Watch release downloads and issue quality, not impressions.

---

## Funnel

```
Post / video
   ↓  (does the hook land?)
GitHub repo
   ↓  (do the screenshots and README explain it in 30 seconds?)
Release page / APK
   ↓  (is the install path obvious?)
Installed + paired
   ↓  (does it work on their desktop?)
Star / issue / share
```

Fix the weakest step before adding traffic. Right now the weakest step is **install friction**: manual IP entry in the
published APK and a Linux-only server. Shipping a fresh signed APK with QR pairing/LAN discovery and a demo video that
shows the whole path are the next steps before adding traffic.

---

## Week 1 — proof and assets

- [ ] Record the final 45s vertical demo on the real phone and laptop. A 35s simulated **UI preview**
      is at `marketing/demo/phonedeck-demo-1080x1920.mp4` for account setup and dry runs; it is labelled
      "simulated desktop" and is not launch proof. Shot list in `LAUNCH-COPY.md` (TikTok/Reels section).
- [ ] Cut a 90s 16:9 version for YouTube and the repo.
- [ ] Set the GitHub social preview to `marketing/banners/hero-1280x640.png`
      (Settings → General → Social preview).
- [ ] Publish the Instagram carousel (`marketing/social/instagram-*.png`).
- [ ] Post the Mastodon and Bluesky intro threads.
- [ ] Create the accounts in `ACCOUNTS.md`; start the Reddit warm-up.
- [ ] Ask 5–10 Linux users to install it and report the first point of friction.
- [ ] Fix the top three onboarding issues before the main push.

**Do not skip the test users.** A launch amplifies whatever the onboarding does. If the first five people get stuck,
fifty will too.

---

## Week 2 — soft launch

- [ ] r/cachyos post (smallest, most forgiving audience).
- [ ] One Linux Discord/Matrix community where self-promotion is allowed.
- [ ] Publish "How I turned an old phone into a Stream Deck" as a text post or blog.
- [ ] Reply to every comment for two hours after each post.
- [ ] Note the three questions people ask most; put the answers in the README/FAQ.

Soft launch is for finding the message. If the r/cachyos post gets 10 upvotes and three useful questions, that is a
better signal than 100 drive-by upvotes on r/linux.

---

## Week 3 — main launch

- [ ] Show HN, Tuesday–Thursday, 8–10am ET. Be at the keyboard for four hours.
- [ ] r/kde or r/linux, one or two days later. Not the same day as HN.
- [ ] r/selfhosted or r/AndroidApps, staggered by another day.
- [ ] Personal outreach to 5–10 Linux creators with the demo clip.
- [ ] Pin the launch post on every profile.
- [ ] Post the 45s clip to Reels/TikTok/Shorts with the repo in the bio.

**Launch-day checklist:**

- [ ] README renders correctly on mobile.
- [ ] Release page has the APK, checksums and install steps.
- [ ] `android-v0.1.0` is still the latest Android release.
- [ ] Issues are enabled; the bug form works.
- [ ] You can answer "why not KDE Connect?" without sounding defensive.
- [ ] The demo video is under 60 seconds and shows a real tap causing a real change.

---

## Week 4 — follow-up

- [ ] Comparison post: PhoneDeck vs Stream Deck vs Touch Portal vs KDE Connect. Be fair to the others.
- [ ] Submit/refresh the IzzyOnDroid listing.
- [ ] Add the project to AlternativeTo.
- [ ] Post a short "what I learned" update with real numbers (stars, downloads, top issues).
- [ ] Ship one visible improvement from launch feedback (a reviewer demo mode is the remaining candidate; QR
      pairing and LAN discovery are already in the source tree).
- [ ] Update the README screenshots if the UI changed.

The follow-up post often outperforms the launch post because it has a story and numbers. Do not skip it.

---

## Posting times (UTC)

| Platform | Best window | Notes |
|---|---|---|
| Hacker News | Tue–Thu, 13:00–15:00 | 8–10am ET; avoid Monday and Friday |
| Reddit (US audience) | 13:00–16:00 | Weekday mornings ET; check sub-specific traffic |
| Reddit (EU audience) | 08:00–11:00 | Good for r/cachyos, r/selfhosted |
| Mastodon / Bluesky | 09:00–11:00 and 18:00–20:00 | Two smaller posts beat one |
| Instagram | 11:00–13:00 and 18:00–20:00 | Reels get a second wave at night |
| YouTube | Fri–Sun, 14:00–17:00 | Linux content often peaks on weekends |

These are starting points, not laws. Your own analytics after two weeks are better.

---

## Metrics to track

Keep a simple sheet. Weekly is enough.

| Metric | Where | Week 1 | Week 2 | Week 3 | Week 4 |
|---|---|---|---|---|---|
| GitHub stars | repo | | | | |
| Release downloads | Releases page | | | | |
| Unique cloners | Insights → Traffic | | | | |
| Top referrer | Insights → Traffic | | | | |
| Open issues | repo | | | | |
| Demo views | YouTube/TikTok | | | | |
| Creator mentions | manual | | | | |

**Leading indicators:** saves/bookmarks, "how do I install this?" comments, and people posting their own screenshots.
**Vanity metrics:** impressions, follower count, upvotes without comments.

---

## What to do when a post flops

1. Wait 24 hours. Do not delete and repost.
2. Read the comments for the real objection (usually "this needs a Linux PC" or "manual IP entry").
3. Answer the objection in the next post or video, not by arguing.
4. Try a different angle: privacy, cost, e-waste, KDE integration, the build story.
5. Move to the next channel. One channel failing does not mean the product failed.

## What to do when a post works

1. Reply to every comment, even the critical ones.
2. Pin the post.
3. Turn the best question into a follow-up post or a README FAQ entry.
4. Save the exact wording that worked; reuse the structure, not the text.
5. Do not immediately post the same thing everywhere. Let it breathe for 48 hours.

---

## Risks

| Risk | Mitigation |
|---|---|
| Reddit removes the post as self-promo | Warm up the account, read the rules, post as a text post, link in comments |
| "This is just KDE Connect" | Explain the dedicated-deck use case; don't attack KDE Connect |
| "Stream Deck trademark" | Use "Stream Deck-style" descriptively; never in the name or logo |
| Existing company named Phonedeck | Check USPTO/EUIPO/UKIPO classes 9 and 42 before paid promotion; keep the project non-commercial; rename if a mark exists |
| Install friction kills conversions | Demo video shows the full path; ship a fresh APK with QR pairing/LAN discovery and add a demo mode |
| Beta bugs hit front page | Test the release APK and the laptop installer before launch; have a rollback path |
| Security questions | Link `SECURITY.md`; explain capabilities and fixed descriptors plainly |
| Creator silence | Personalize 5–10 emails; offer a test key and a 20-second clip, not a press release |
