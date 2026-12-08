# PhoneDeck accounts and profiles

I can't register social accounts for you: every platform requires email/phone verification and a CAPTCHA, and
automating sign-ups or posting breaks their terms. What I can do is make the setup a copy-paste job. This file has the
handles to claim, the bios, the profile images and the order to do it in.

**Rule zero:** do not create five brand-new accounts and post the same link from all of them on day one. Platforms
link accounts by IP, device and behaviour, and Reddit in particular will shadowban a new account that posts a GitHub
link. Warm up first, or use your existing personal account where the rules allow it.

---

## 1. Before you create anything

- [ ] Create a dedicated email: `phonedeck.app@gmail.com` (or a Proton alias). Do not use your personal address.
- [ ] Put the password and recovery codes in a password manager.
- [ ] Enable 2FA on every account.
- [ ] Use the same avatar everywhere: `marketing/social/avatar-1024.png`.
- [ ] Keep the display name `PhoneDeck` and the same one-liner everywhere.
- [ ] Decide the canonical link: <https://github.com/ViruTheVirusAnu/PhoneDeck>. Use it in every bio.

---

## 2. Handles to claim

The exact `@phonedeck` handle is already taken on Instagram, X and YouTube by an existing company/account, so use
`@phonedeck_app` everywhere. Bluesky handles cannot contain underscores, so it uses `phonedeck-app.bsky.social`.
Keep the same name everywhere so people can find you.

| Platform | Handle to try | Profile image | Banner |
|---|---|---|---|
| Instagram | `@phonedeck_app` | `social/avatar-1024.png` | `social/square-1080.png` (post) |
| Threads | same as Instagram | `social/avatar-1024.png` | — |
| X / Twitter | `@phonedeck_app` | `social/avatar-1024.png` | `banners/x-header-1500x500.png` |
| Bluesky | `phonedeck-app.bsky.social` | `social/avatar-1024.png` | `banners/x-header-1500x500.png` |
| Mastodon | `@phonedeck_app@fosstodon.org` | `social/avatar-1024.png` | `banners/x-header-1500x500.png` |
| YouTube | `@phonedeck_app` | `social/avatar-1024.png` | `banners/youtube-1280x720.png` (temporary) |
| TikTok | `@phonedeck_app` | `social/avatar-1024.png` | — |
| Reddit | existing personal account | — | `social/reddit-banner-1920x384.png` |
| Lemmy | `phonedeck_app@lemmy.world` | `social/avatar-1024.png` | — |
| GitHub | existing `ViruTheVirusAnu` | `social/avatar-1024.png` | `banners/hero-1280x640.png` (social preview) |

Notes:

- **Name check:** there is already a company called **Phonedeck** (enterprise mobility: mobile/video calls for
  Salesforce and Oracle) using `@phonedeck` on X, plus an Instagram account called "Phone Deck". The markets are
  different, but the names are identical and both are software. Before paid promotion or a store listing, search
  USPTO TESS, EUIPO and UKIPO for "Phonedeck"/"PhoneDeck" in classes 9 and 42, and ask a trademark attorney if you
  plan to sell anything. Keep the project non-commercial and descriptive ("PhoneDeck for Linux") for now. This is not
  legal advice.
- **Instagram** also creates a Threads account. Do both in one pass.
- **Bluesky** lets you set a custom domain later (`phonedeck.dev`) if you buy one. Not needed for launch.
- **Handle check (2026-12-08):** `@phonedeck` is taken on Instagram, X and YouTube; `phonedeck_app` is free on all
  four. `phonedeck-app.bsky.social` and `@phonedeck_app@fosstodon.org` are free. Re-check before signing up; handles
  can be claimed at any time.
- **Mastodon** instance choice matters: `fosstodon.org` is FOSS-focused and has a good Linux audience. `hachyderm.io`
  is another option. Read the instance rules before posting.
- **YouTube** needs a channel before you can upload; the banner should be 2560×1440 with the safe area in the middle.
  The 1280×720 banner is a placeholder until you record the demo.
- **Reddit** is the one platform where a new brand account is a liability. Use the account you already have if it has
  history and karma. If you must create one, follow the warm-up below.

---

## 3. Bios

**Instagram (150 chars):**

> Your phone is the deck. Open-source control surface for Linux. LAN-only, no cloud. Beta. ↓

**Threads (150 chars):**

> Open-source phone deck for Linux. Buttons, audio, telemetry. LAN-only. Beta. github.com/ViruTheVirusAnu/PhoneDeck

**X (160 chars):**

> Your Android phone as a Stream Deck for Linux. Open source, LAN-only, no cloud or account. Beta. MIT.
> github.com/ViruTheVirusAnu/PhoneDeck

**Bluesky (256 chars):**

> PhoneDeck turns an Android phone into a control surface for a Linux PC: deck, audio mixer, telemetry, macros.
> Open source, LAN-only, no account. Beta, MIT. github.com/ViruTheVirusAnu/PhoneDeck

**Mastodon (bio + fields):**

> Open-source phone control surface for Linux. Deck, audio, telemetry, macros. LAN-only. Beta.
>
> Fields: Repo → https://github.com/ViruTheVirusAnu/PhoneDeck · License → MIT · Platform → Linux + Android

**YouTube (description):**

> PhoneDeck is an open-source, LAN-only control surface for Linux. Use an Android phone as a deck with pages and
> focus mode, a PipeWire audio mixer, live telemetry, app launching and macros.
>
> Repo: https://github.com/ViruTheVirusAnu/PhoneDeck
> APK: https://github.com/ViruTheVirusAnu/PhoneDeck/releases
> MIT. Beta. Not affiliated with Elgato.

**Reddit profile (about):**

> I build PhoneDeck, an open-source phone control surface for Linux. LAN-only, no cloud, MIT. Posts are project
> updates and release notes.

---

## 4. Profile setup checklist

For each account:

- [ ] Avatar: `social/avatar-1024.png`
- [ ] Display name: `PhoneDeck`
- [ ] Bio: from above
- [ ] Link: GitHub repo
- [ ] Banner: platform-appropriate asset
- [ ] Location: `LAN` (a small joke that fits the product) or leave blank
- [ ] Pinned post: the launch post or the repo link
- [ ] 2FA enabled
- [ ] Recovery codes saved
- [ ] Add the account to the password manager

---

## 5. Reddit warm-up (do this before any promo post)

Reddit is where the launch can work, and where it can get you banned. Many subreddits require account age, comment
karma, or a minimum subreddit karma before a link post is allowed. Automod removals are silent.

**If using an existing account with history:** skip to step 4.

1. Create one account. Use the brand email. Do not create multiple accounts.
2. Spend 10–14 days commenting genuinely in the subs you care about: r/linux, r/kde, r/ArchLinux, r/cachyos,
   r/selfhosted, r/AndroidApps. Answer questions. No links to PhoneDeck.
3. Aim for 100+ comment karma and at least one helpful comment in each target sub. Read the sidebar and wiki.
4. Post a **text post with images**, not a bare link. Put the repo link in the body or in a comment after 10–15
   minutes.
5. Reply to every comment for the first two hours. Reddit's ranking rewards early engagement.
6. If a post is removed, message the mods once, politely. Do not repost the same text.

**Do not:**

- post the same title/body to multiple subs on the same day
- ask friends to upvote
- use URL shorteners
- delete and repost after a flop (it looks like spam)
- argue with mods in public

---

## 6. Account order and timing

| Day | Action |
|---|---|
| 0 | Brand email, password manager, 2FA |
| 0 | Instagram + Threads, X, Bluesky, Mastodon, YouTube channel |
| 0 | Reddit: start warm-up (or confirm existing account is eligible) |
| 1 | Post the first Instagram carousel (no hard CTA, just the hook) |
| 1 | Post the Mastodon/Bluesky intro thread |
| 2 | Upload the 45s demo to YouTube Shorts + TikTok/Reels |
| 3 | First Reddit post: r/cachyos (smallest, friendliest) |
| 5 | r/kde |
| 7 | r/selfhosted or r/AndroidApps |
| 10 | Show HN (Tue–Thu, 8–10am ET) |
| 12 | r/linux (only if the earlier posts went well) |
| 14 | Creator outreach, 5–10 personalized emails |
| 21 | Comparison post, IzzyOnDroid refresh |
| 30 | Retrospective post with real numbers |

Stagger the posts. One strong post per day beats five cross-posts.

---

## 7. What not to do

- Don't name the app "Stream Deck" or use the Elgato logo. "Stream Deck-style" is descriptive only.
- Don't claim Windows/macOS/iOS support.
- Don't claim "works on every distro". Say "built for CachyOS/KDE/Wayland; reports welcome".
- Don't promise a stable release. It's a beta.
- Don't buy followers, upvotes or stars.
- Don't DM the same text to 50 creators. Personalize 5–10.
- Don't create a Discord server until there are people asking for one. An empty server looks worse than no server.
