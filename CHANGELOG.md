# Changelog

All notable changes to this project are listed here. Versions follow
[semantic versioning](https://semver.org/). From 1.0.0 on, a change that
needs action when upgrading (a renamed or removed setting, a changed API for
scripts, a different folder layout) only comes with a new major version.
Before 1.0.0, a minor version could need action; its entry says so.

## [1.5.5] - 2027-01-02

### Changed
- Updated dependencies:
  - fastapi from 0.168.3 to 0.168.4
  - webauthn from 3.0.1 to 3.1.0
  - starlette from 1.10.0 to 1.11.2
  - httpx2 from 2.18.1 to 2.18.2
  - playwright from 1.66.0 to 1.66.1
  - linuxserver/baseimage-alpine from `3f24289` to `183f330`

### Security
- Security updates of the distribution packages, picked up by rebuilding the image:
  - `sqlite-libs` 3.54.1-r2 (CVE-2026-154739, CVE-2026-154740)

## [1.5.4] - 2026-12-30

### Changed
- Updated distribution packages, picked up by rebuilding the image:
  - `musl` 1.2.6-r9

## [1.5.3] - 2026-12-27

### Changed
- Updated dependencies:
  - fastapi from 0.167.0 to 0.168.3
  - uvicorn from 0.56.0 to 0.58.0
  - opentelemetry-api from 1.46.1 to 1.46.2
  - pyyaml from 6.0.4 to 6.0.5
  - node from `0b8e30c` to `5f34ae8`
  - linuxserver/baseimage-alpine from `75fb495` to `3f24289`

## [1.5.2] - 2026-12-25

### Security
- A login that checked the old password while it was being changed no longer
  gets a session.

### Fixed
- A valid access key always works. Before, 20 requests with a wrong key from an
  address also locked out the good ones there for up to 15 minutes; now only
  wrong keys get `429`.
- A full or read-only disk no longer logs anyone out or breaks the pages: a
  session that can't be extended stays valid until its old expiry, and the
  log warns.
- A login while memory runs out answers "try again" instead of "wrong
  password", and no longer counts towards the lockout.

## [1.5.1] - 2026-12-23

### Changed
- On the scan page, the field for typing a barcode opens with a tap on "Or type
  the barcode". On iPhones the cursor could land in it when the app opened, and
  the keyboard covered the page.

## [1.5.0] - 2026-12-22

### Security
- Logging out without a connection no longer looks as if it had worked. The
  page showed the login although the session stayed valid; it now says that
  the server was not reached and stays logged in.
- A failed export (`export_failed`) logs only the kind of error. The path in
  the message could contain the name of a product or list.
- Changing a password also ends logins that were waiting for the second step.

### Fixed
- A second tap on Save (rating, price, product, shopping item, new list) no
  longer stores the entry twice.
- An answer that is cut off, or comes from a Wi-Fi login page, no longer
  counts as saved. The entry waits on the phone and is sent again.
- Creating a list or adding a member is sent only once, so a lost answer no
  longer creates the list several times.
- After an offline start, the app comes back online by itself when the server
  answers again. A form that is being filled in keeps its content.
- A product saved offline can be rated after another tab has sent it.
- "To the shopping list" on a product page uses the product's own list and
  reports success only once it is saved.
- An open edit form on the shopping list survives live updates, updates no
  longer stop afterwards, and reordering works while it is open.
- "Add many" accepts the same product in a second list.
- After a product, rating or price is changed or deleted, a scan shows the new
  state right away.
- The camera no longer keeps running when the page was left while it was
  starting.
- An older search or shopping-list answer no longer replaces a newer one, and
  a page that was left while loading no longer opens over the current one.
- Pictures show even when the browser's storage is full.
- Unit prices of exactly half a cent round up: 0.45 for 144 g is 3.13 per kg,
  not 3.12.
- A barcode lookup no longer blocks other writes while Open Food Facts
  answers.
- Renaming a list updates the list name in its `product.md` files. Files left
  with an old name are corrected once after the update.
- A product or list that gets the ID of one deleted during an export run keeps
  its folder.
- The trash is emptied daily, not only when the container starts.

### Changed
- Database migration 11 adds a trigger for the readable copy. As with every
  migration, an older version won't start on the migrated database.

## [1.4.19] - 2026-12-20

### Changed
- Updated dependencies:
  - fastapi from 0.165.1 to 0.167.0
  - uvicorn from 0.55.0 to 0.56.0
  - idna from 3.21 to 3.22
  - opentelemetry-api from 1.45.3 to 1.46.1
  - httpx2 from 2.17.1 to 2.18.1
  - playwright from 1.65.3 to 1.66.0
  - linuxserver/baseimage-alpine from `76d4271` to `75fb495`
  - zxing-wasm from 3.1.8 to 3.1.9

## [1.4.18] - 2026-12-18

### Security
- Security updates of the distribution packages, picked up by rebuilding the image:
  - `busybox-binsh` 1.38.0-r12 (CVE-2026-124747)
  - `busybox` 1.38.0-r13 (CVE-2025-60876, CVE-2026-124747, CVE-2026-38755)
  - `ssl_client` 1.38.0-r12 (CVE-2026-124747)

## [1.4.17] - 2026-12-17

### Security
- Security updates of the distribution packages, picked up by rebuilding the image:
  - `busybox` 1.38.0-r10 (CVE-2026-38753)
  - `sqlite-libs` 3.54.1-r1 (CVE-2026-119586)

## [1.4.16] - 2026-12-16

### Security
- Security updates of the distribution packages, picked up by rebuilding the image:
  - `libcurl` 8.24.0-r0 (CVE-2026-111480, CVE-2026-111481, CVE-2026-111484, CVE-2026-111878, CVE-2026-111950, CVE-2026-111951, CVE-2026-111952, CVE-2026-111954, CVE-2026-124333, CVE-2026-124334, CVE-2026-125700, CVE-2026-125701)

## [1.4.15] - 2026-12-15

### Fixed
- A picture deleted or replaced at the moment it was asked for answered
  with a server error (500). The picture is now read before the answer
  starts, so the request gets the picture or "not found" (404).

### Changed
- At start, a warning (`trusted_proxies_unusable`) names entries of
  `BUYBUTLER_TRUSTED_PROXIES` that are neither an IP address nor a network,
  such as a host name or a typo. They never matched, so the proxy's
  `X-Forwarded-*` headers were ignored without a word. The container still
  starts with them.

## [1.4.14] - 2026-12-13

### Changed
- The services are defined in `/etc/s6-overlay/user-bundles.d`, where the
  linuxserver.io base image on Alpine 3.25 reads them. In the old place
  (`s6-rc.d/user`) the base image skipped its own list of start-up steps
  and no longer logged `[ls.io-init] done.`

## [1.4.13] - 2026-12-12

### Changed
- Updated dependencies:
  - fastapi from 0.165.0 to 0.165.1
  - cryptography from 51.0.0 to 51.0.1
  - idna from 3.20 to 3.21
  - httpx2 from 2.17.0 to 2.17.1
  - linuxserver/baseimage-alpine from 3.24 to 3.25

## [1.4.12] - 2026-12-10

### Security
- Security updates of the distribution packages, picked up by rebuilding the image:
  - `pyc` 3.14.11-r0 (CVE-2026-115791)
  - `python3-pyc` 3.14.11-r0 (CVE-2026-115791)
  - `python3-pycache-pyc0` 3.14.11-r0 (CVE-2026-115791)
  - `python3` 3.14.11-r0 (CVE-2026-115791)

## [1.4.11] - 2026-12-09

### Security
- Security updates of the distribution packages, picked up by rebuilding the image:
  - `sqlite-libs` 3.54.1-r0 (CVE-2026-119373, CVE-2026-119374, CVE-2026-119379)

## [1.4.10] - 2026-12-06

### Docs
- Plainer wording in the README intro.

## [1.4.9] - 2026-12-04

### Security
- Passwords are hashed with a higher scrypt cost (n=2^17, r=8, p=1: 128 MiB,
  about 0.5 s per password in the container on a 4-core desktop CPU from
  2017; a small NAS takes longer). Existing passwords keep working and are hashed again with
  the new cost at the next successful login. Buybutler hashes one password
  at a time, so parallel logins can't exhaust the memory; with four password
  checks under way, a further request gets `429` with `Retry-After: 1`,
  which doesn't count towards the lockout.

### Changed
- The container image no longer lets pip check for a newer pip version during
  the build (no update ping).
- `latest` is published only with a release: a manual image build on `main`
  no longer moves it.
- The interface's design tokens follow the current design system (no visible
  change).
- `.env.example` lists `BUYBUTLER_PORT`.

## [1.4.8] - 2026-12-03

### Changed
- Updated dependencies:
  - cryptography from 50.0.2 to 51.0.0
  - pyopenssl from 26.4.0 to 26.5.1
  - opentelemetry-api from 1.45.2 to 1.45.3
  - zxing-wasm from 3.1.7 to 3.1.8

## [1.4.7] - 2026-12-01

### Security
- Security updates of the distribution packages, picked up by rebuilding the image:
  - `busybox` 1.37.0-r32 (CVE-2026-140044)
  - `libcrypto3` 3.5.9-r2 (CVE-2026-124709)
  - `libssl3` 3.5.10-r0 (CVE-2026-107494, CVE-2026-120666, CVE-2026-121482, CVE-2026-84785, CVE-2026-84786)
  - `libssl3` 3.5.9-r2 (CVE-2026-124709)

## [1.4.6] - 2026-11-30

### Changed
- Updated dependencies:
  - linuxserver/baseimage-alpine from `9c6e385` to `9422d2b`
  - httpx from 0.28.1 to 0.29.0
  - uvicorn from 0.54.0 to 0.55.0

## [1.4.5] - 2026-11-24

### Security
- Security updates of the distribution packages, picked up by rebuilding the image:
  - `python3` 3.14.10-r2

## [1.4.4] - 2026-11-23

### Changed
- Updated dependencies:
  - fastapi from 0.163.1 to 0.165.0
  - pydantic from 2.14.3 to 2.14.4
  - pydantic-core from 2.50.4 to 2.50.5
  - annotated-doc from 0.0.6 to 0.0.7
  - certifi from 2026.10.23 to 2026.11.20
  - linuxserver/baseimage-alpine from `7315b19` to `9c6e385`

## [1.4.3] - 2026-11-20

### Changed
- Updated dependencies:
  - annotated-doc from 0.0.5 to 0.0.6
  - fastapi from 0.162.2 to 0.163.1
  - playwright from 1.65.1 to 1.65.2
  - httpx2 from 2.16.0 to 2.16.2
  - node from 24-alpine to 26-alpine
  - cbor2 from 6.2.1 to 6.3.0
  - zxing-wasm from 3.1.6 to 3.1.7

## [1.4.2] - 2026-11-19

### Security
- Security updates of the distribution packages, picked up by rebuilding the image:
  - `libssl3` 3.5.9-r1 (CVE-2026-107496, CVE-2026-88822, CVE-2026-88823, CVE-2026-95691, CVE-2026-95692)

## [1.4.1] - 2026-11-14

### Changed
- The products view is headed **Products**, like its tab (it said
  "Lists", the name of another view), in every language.
- Edit, remove and the other small actions beside an entry look the same
  everywhere: tracked caps, underlined (the shopping list used a smaller,
  mixed-case link).
- Text uses the design's text styles and their narrow-screen steps instead
  of fixed sizes: body text is a little larger on wide screens, page and
  section titles and the latest price follow their styles. A row being
  dragged in the shopping list is marked by an edge instead of a shadow
  (#119).

## [1.4.0] - 2026-11-14

### Added
- A readable copy of your data. Next to the database, Buybutler now writes
  every list and every product, with its ratings and prices, as a text file
  (Markdown with a YAML header) to `/config/export/`, so the data can be read
  without Buybutler. `FORMAT.md` in that folder describes the files. The
  copy is for reading: Buybutler never reads it back.
  - It is written on its own a minute after a change
    (`BUYBUTLER_EXPORT_SECONDS`), and only the files of what changed. The
    first start after the update writes everything once.
  - The folder of a deleted product or list moves to `/config/trash/` and is
    removed after 30 days (`BUYBUTLER_TRASH_DAYS`, `0` keeps it).
  - `BUYBUTLER_EXPORT=false` switches the automatic writing off; the new
    command `buybutler export` writes the copy by hand.
  - `buybutler backup` brings the copy up to date as well.

- Deleting a user asks whether their name stays on their ratings and prices
  in lists that go on without them, or is removed as before: a second
  question under **Account → Users**, and `--keep-name` or `--clear-name`
  for `buybutler user delete` (a script that passes neither removes the
  name, as before).

### Changed
- The database gets a new schema version (10). Versions before this one no
  longer start on a database this version has opened; to be able to go back,
  run `buybutler backup` before the update and keep the file.

## [1.3.3] - 2026-11-13

### Changed
- Updated dependencies:
  - cbor2 from 6.2.0.post2 to 6.2.1
  - click from 8.5.0 to 8.5.1
  - fastapi from 0.162.0 to 0.162.2
  - typing-inspection from 0.4.4 to 0.4.5

## [1.3.2] - 2026-11-13

### Fixed
- On a phone, the navigation in French, Italian, Spanish and Dutch was wider
  than the screen. When the words don't fit next to the name, the navigation
  now moves to a second line.

## [1.3.1] - 2026-11-13

### Changed

- The Unraid template's default for `BUYBUTLER_OFF_LANGUAGE` is now `en`,
  like the image, the README and `.env.example`. Existing containers keep
  the value they have.

## [1.3.0] - 2026-11-12

### Changed
- The image is built on the current linuxserver.io Alpine 3.24 base.

### Fixed
- A change sent from the phone while the outbox was being sent in the
  background went out twice. A removed shopping item then stayed in the
  outbox as "not sent". Removing an item that is gone already now counts as
  done.
- An item put on the shopping list offline and ticked there is ticked on the
  server even when another phone put the same product on the list
  meanwhile. Before, the tick was lost and stayed in the outbox as "not sent".
- A price for a tiny quantity (such as `0.0000001 g`) made the product
  list, the product and the offline copy fail with an error for everyone in
  the list. A quantity is now at least `0.001`; a price stored before shows
  no price per unit instead of an error.
- Two owners stepping down at the same time could leave a list without an
  owner, and two admins the installation without an admin. Such changes now
  wait for each other.
- The product list shows at most 1000 products and now says when there are
  more, instead of leaving them out silently.
- Two pictures uploaded at the same time for one product or rating, or an
  upload that failed while saving, left a picture file behind in `/config`.
  So did a picture uploaded while the Open Food Facts picture was being
  downloaded, which also replaced the uploaded one.
- A failed Open Food Facts lookup or picture download logs the kind of
  error and the HTTP status, instead of only a link to a help page.

### Security
- Request bodies other than pictures may have at most 1 MB; larger ones are
  refused with `413` before they are read. Before, a request of any size,
  also without a login, was held in memory whole.
- An access key is removed when its user becomes a viewer of its list. Before,
  it only stopped working, and came back to life when the user was made an
  editor again.
- After turning on two-factor login, the account page lists the user's
  access keys (name, list, last use) and asks to check them, since they
  keep working without the second factor. The keys stay.

### Docs
- README: `user passwd` also removes the user's access keys; the layout
  table lists every module.

## [1.2.2] - 2026-11-10

### Security
- Flooding the login throttle with made-up user names or forged client
  addresses no longer frees a locked account. A key that has reached its
  limit is never dropped to make room; while the table is full of such locks,
  new keys are refused with `429` instead.
- Access keys are removed with the membership they belong to: when a user
  leaves a list or is removed from it, their keys for that list are deleted,
  so they can't work again (or show the list's name) after the user is added
  back.

### Fixed
- Polish and Turkish texts are drawn completely in the design fonts. The
  Latin Extended subsets of Anton and Archivo (`ą ć ę ł ń ś ź ż ğ ş İ` and
  more) are bundled and loaded only by pages that use such a letter, so
  English and German pages do not fetch them.
- Anonymous passkey login requests can no longer fill the table of open
  logins and lock out two-factor logins with `429`: they are limited per
  client address, and they may use at most half of the room.
- A code from an authenticator app with a space or a dash (`123 456`, as the
  app shows it) is accepted at the second-factor step instead of being
  counted as a wrong recovery code.
- Digits that aren't ASCII (such as Arabic-Indic ones) as a second-factor code
  give "wrong code" instead of a server error.
- Changing the password is no longer repeated after a lost answer. A repeat
  went out with the session the first request had ended and showed "not
  logged in" although the password was changed; now the page says that the
  result is unknown and to try the new password.
- A session extended by a picture request or a picture upload now gets its
  cookie renewed like any other request; before, the browser dropped the
  cookie although the server still kept the session.
- Picture uploads no longer hold up every other request while they wait for
  the database or the disk.
- A rating whose price carries a `client_id` that is in use already, and two
  parallel requests adding the same shopping item, give `409` and the first
  item instead of a server error.

## [1.2.1] - 2026-11-09

### Fixed
- The key and QR code shown while setting up an authenticator app are
  cleared from the page when **Account** is left or the app is confirmed,
  like the recovery codes; before, they were only hidden.

## [1.2.0] - 2026-11-08

### Added
- Access keys for other programs, such as a recipe book putting a recipe's
  ingredients on the shopping list. Under **Account**, **Access keys** a
  user makes a key for the shopping list of one list they may edit; it needs
  the current password, is shown once and stored only as a hash (database
  migration 8). Programs send it as `Authorization: Bearer bbt_…` to
  `GET /api/v1/shopping` (the list's name and items) and
  `POST /api/v1/shopping` (add up to 100 items as text with a quantity). A
  key stops working when it is removed, when its user may no longer edit
  the list, or when the user's password changes (their own change or an
  admin's reset removes all their keys). An item already open on the list
  with the same text and the same or no quantity isn't added again, so a
  repeated request is harmless; items can also carry a `client_id`. Other
  programs fill a list up to 500 items, a request is taken whole or not at
  all, and unknown keys are throttled per client address.

### Changed
- Recovery codes and a new access key are cleared from the page when
  **Account** is left, not only hidden.
- Migration 8 changes the database for good: 1.1.2 and older don't start on
  it ("database schema 8 is newer than this version supports"). To be able
  to go back, keep a copy from before the update (`buybutler backup`, or a
  copy of `/config` with the container stopped).

## [1.1.2] - 2026-11-06

### Changed
- Updated dependencies:
  - anyio from 4.15.1 to 4.16.0
  - cbor2 from 6.1.5 to 6.2.0.post2
  - linuxserver/baseimage-alpine from `52106d1` to `d07ad0e`

## [1.1.1] - 2026-11-03

### Security
- Security updates of the distribution packages, picked up by rebuilding the image:
  - `libexpat` 2.10.0-r0 (CVE-2026-117610, CVE-2026-118370)

## [1.1.0] - 2026-10-31

### Added
- The interface speaks German, English, French, Italian, Dutch, Polish,
  Portuguese, Spanish and Turkish. It follows the browser's language; under
  **Account**, **Language** each user picks one, kept on the server for every
  device (database migration 7, `PUT /api/account/language`). Messages from
  the server are shown in the chosen language too.
- Dates, times, prices and decimal numbers are written as the chosen language
  writes them (`31.10.2026`, `1,29 €`); price fields take a comma or a point.
- Product names from Open Food Facts come in the user's language when Open
  Food Facts has one; otherwise in the language of `BUYBUTLER_OFF_LANGUAGE`,
  as before. Answers cached by older versions keep their name.
- "Piece" for the price per piece is also understood as `pièce`, `pieza`,
  `pezzo`, `stuk`, `szt`, `unidade` and `adet`.

### Changed
- Updated dependencies:
  - certifi from 2026.10.19 to 2026.10.23
  - opentelemetry-api from 1.45.1 to 1.45.2
  - pydantic from 2.14.1 to 2.14.2
  - pydantic-core from 2.50.1 to 2.50.2

## [1.0.6] - 2026-10-30

### Changed
- Updated dependencies:
  - pyasn1 from 0.6.4 to 0.6.5
  - fastapi from 0.151.0 to 0.162.0
  - starlette from 1.9.0 to 1.10.0
  - linuxserver/baseimage-alpine from `7a59ee7` to `52106d1`
  - pycparser from 3.11 to 3.12
  - httpx2 from 2.15.1 to 2.16.0

## [1.0.5] - 2026-10-28

### Security
- Security updates of the distribution packages, picked up by rebuilding the image:
  - `python3` 3.14.10-r1

## [1.0.4] - 2026-10-27

### Security
- Security updates of the distribution packages, picked up by rebuilding the image:
  - `python3` 3.14.10-r0 (CVE-2026-114583, CVE-2026-115557, CVE-2026-12345)

## [1.0.3] - 2026-10-26

### Security
- Security updates of the distribution packages, picked up by rebuilding the image:
  - `curl` 8.23.0-r0 (CVE-2026-92392)
  - `libcurl` 8.23.0-r0 (CVE-2026-92392)

## [1.0.2] - 2026-10-23

### Changed
- Updated dependencies:
  - linuxserver/baseimage-alpine from `b661ece` to `7a59ee7`
  - fastapi from 0.143.3 to 0.151.0
  - zxing-wasm from 3.1.5 to 3.1.6

## [1.0.1] - 2026-10-22

### Security
- Security updates of the distribution packages, picked up by rebuilding the image:
  - `musl` 1.2.6-r3 (CVE-2026-107891)

## [1.0.0] - 2026-10-21

The first stable release. Nothing to do when upgrading from 0.13.0.

### Added
- **arm64 image** (#25): the same image runs on x86-64 and on arm64
  machines such as a Raspberry Pi 4 or 5 with a 64-bit system.

### Changed
- The log shows the local time with its offset (`TZ`) instead of UTC.
- Every Python package in the image is pinned, also the ones pulled in by
  other packages, so each build installs the same versions.

### Fixed
- Entries waiting on a phone belong to the user who made them: when someone
  else logs in on the same phone, they are neither shown nor sent with that
  user's login, and go out once their user is back.
- An admin who sets their own password under **Account → Users** stays
  logged in on this device, as with **Change password**.
- An unexpected answer from Open Food Facts counts as a failed lookup
  instead of an error page.

## [0.13.0] - 2026-10-21

### Added
- **Add many** (#24) on the Scan view: each barcode shows a card with OK and
  Skip, and after OK the camera goes on to the next product at once. The
  server looks the barcode up in Open Food Facts and saves the product
  unrated (new endpoint `POST /api/products/scan`); a barcode Open Food Facts
  doesn't know is saved with the barcode as its name. The round's list shows
  what came back, with links to rate or name each product. Barcodes the
  list has already are not added twice; without reception the products wait
  in the outbox.

## [0.12.0] - 2026-10-21

### Added
- **Scan into the shopping list** (#23): **Scan barcodes** on the shopping
  list keeps the camera open for one product after the other. A product of
  the list goes on at once ("Don't buy again" asks first); one that is on
  the list already offers **Tick off** and **Raise quantity**; an unknown
  barcode opens the form for a new product, which goes on the shopping list
  once saved, and the camera comes back. Works without reception through the
  outbox, like adding by name.

## [0.11.0] - 2026-10-20

**Needs action when upgrading** only for scripts that call the user
endpoints (`/api/users…`): they now send `admin_password`.

### Security
- **Changes to users ask for the admin's own password:** adding a user,
  changing a role, setting a password, resetting two-factor login and
  deleting a user. A stolen admin session could take over every other
  account (remove its second factors, then set its password), and an admin
  could change their own password through the user list without the old
  one. Wrong passwords count against the login limit.

### Changed
- A start with `BUYBUTLER_TRUSTED_PROXIES=*` (the default) logs a warning
  to set the reverse proxy's address instead.
- New base image digest (`linuxserver/baseimage-alpine:3.24`).

### Fixed
- The remembered order of the shopping list keeps at most 2000 places per
  store; places of items gone long ago no longer pile up.

## [0.10.0] - 2026-10-18

### Added
- **Shopping list** (**Shop** in the top bar), one per list and shared by
  its members: add products (suggestions put "Buy again" first; "Don't buy
  again" asks and shows the reason) or any text, with an optional
  quantity; **Add to shopping** on a product page.
- Tick items off in the shop with one tap; ticked items move to "In the
  basket" with a **Price** link; **Clear ticked**.
- **Order per store:** drag the items into the order you walk through a
  store; the place of every product and text is remembered per store for
  the next time. Items can be tied to one store.
- While open, the shopping list is updated every 5 seconds. Changes work
  offline through the outbox, and the last shopping list opens offline.

### Changed
- The database is migrated on the first start (schema 6); nothing to do by
  hand.
- The top bar is a little tighter on narrow phones to fit four entries.

## [0.9.0] - 2026-10-18

### Added
- **Offline mode.** The app keeps itself on the phone and opens without a
  connection. The rated products of the current list (verdict, stars,
  reason, store, prices) are kept on the phone and refreshed while online.
- A scan shows the verdict from that copy at once, also without reception;
  the product page and the product list work from it offline, with a bar
  that says so. New ratings and prices can be added offline and are sent
  later.
- Product pictures are kept as they are viewed (the newest 300).
- "A new version is ready" with **Reload** after an update on the server.

### Changed
- Logging out deletes the offline copy and the kept pictures from the
  phone; so does a session the server ended.

## [0.8.0] - 2026-10-17

### Added
- **Two-factor login**, optional for each user, under **Account**: an
  authenticator app (TOTP, set up with a QR code) and passkeys. With one of
  them, the password alone no longer logs in.
- **Log in with a passkey**, without user name or password. Passkeys also
  serve as the second step after a password. Several per user (phone,
  laptop), each can be removed.
- Ten one-time recovery codes when two-factor login is turned on, and
  **New recovery codes**.
- Admins remove a user's second factors under **Account → Users**, or with
  `buybutler user reset-2fa <NAME>`. `user list` shows who has two-factor
  login.
- `BUYBUTLER_PUBLIC_URL`: the address Buybutler is opened at; passkeys need
  it.

### Changed
- Turning on two-factor login ends the user's other sessions. Wrong codes
  count towards the login lockout.
- The database is migrated on the first start (schema 5); nothing to do by
  hand.

## [0.7.0] - 2026-10-17

### Added
- **Several lists, shared between users.** Products, ratings and prices
  live in a list; a bar under the top bar switches between them, and the
  phone remembers the one in use.
- Sharing by user name with the roles owner, editor and viewer; members can
  leave, owners change roles and remove members. A list always keeps an
  owner. Deleting a list asks for its name.
- User management for admins under **Account → Users**: add users, change
  their role, set a new password, delete them. `buybutler user add --admin`.

### Changed
- The first start migrates the database: the household becomes the list
  "Home", its admin the owner, every other user an editor. Nothing to do
  by hand.
- New users start without a list (they create one or are added to one);
  the first user still gets "Home".
- Deleting a user also deletes the lists only they used; a shared list they
  alone own needs another owner first.
- The navigation item "Lists" is now "Products"; "Manage" in the list bar
  leads to the lists.

## [0.6.0] - 2026-10-17

### Added
- Works on a poor connection: requests without an answer (network errors,
  timeouts after 20 s, `502`/`503`/`504` from the reverse proxy) are
  repeated after 1, 3 and 8 seconds.
- New ratings, products (with their rating) and prices that still can't be
  sent are saved on the phone and sent when the connection is back. The top
  bar shows how many are waiting; **Account** lists them with **Send now**
  and **Discard**. A product saved offline whose barcode exists already gets
  the rating on the existing product.
- Scanning without a connection offers to add the product by hand.

### Fixed
- A repeated request no longer creates a product, rating or price twice:
  the phone gives every new entry an ID, and the server returns the
  existing entry for a repeat.
- "Load failed" and similar browser texts are replaced by a clear message.
- The date field no longer runs over the right edge on iPhones.

## [0.5.0] - 2026-10-17

### Added
- Scan a barcode with the phone camera, or type it; a known product shows its
  verdict at once, an unknown one is filled in from Open Food Facts.
- Ratings with **Buy again** / **Don't buy again**, optional 1 to 5 stars, a
  reason, the store, the date and a photo. Rating again keeps the history;
  the newest rating is the verdict. Ratings can be edited and deleted.
- Products without barcode, own product pictures, editing and deleting.
- Lists for **Buy again**, **Don't buy** and all products, with search
  (name, brand, category, barcode, reason) and filters for store and
  category.
- Optional purchase prices with a history per product: price, the quantity
  it was for with a free unit, an "on offer" mark, store and date. A price
  can be entered with a rating or on its own. Weights and volumes are
  converted, so prices compare per kg, litre or piece; offer prices are
  left out of the lowest and highest price. Lists show the last price and
  sort by it. Setting `BUYBUTLER_CURRENCY`.
- Time stamps on every entry: when it was made and last changed.
- Login with user name and password, sessions that last
  `BUYBUTLER_SESSION_DAYS`, password change, a lockout after five failed
  logins. Users are managed with `buybutler user add|passwd|list|delete`.
- `buybutler backup` writes a consistent copy of the database.
- Settings `BUYBUTLER_OFF_LANGUAGE`, `BUYBUTLER_OFF_LOOKUP`,
  `BUYBUTLER_SESSION_DAYS`, `BUYBUTLER_MAX_UPLOAD_MB`, `BUYBUTLER_CURRENCY`,
  `BUYBUTLER_TRUSTED_PROXIES`, `BUYBUTLER_LOG_LEVEL`, `BUYBUTLER_PORT`.
- Installable on the phone's home screen.

[1.5.5]: https://github.com/Tom-Joad/buybutler/compare/v1.5.4...v1.5.5
[1.5.4]: https://github.com/Tom-Joad/buybutler/compare/v1.5.3...v1.5.4
[1.5.3]: https://github.com/Tom-Joad/buybutler/compare/v1.5.2...v1.5.3
[1.5.2]: https://github.com/Tom-Joad/buybutler/compare/v1.5.1...v1.5.2
[1.5.1]: https://github.com/Tom-Joad/buybutler/compare/v1.5.0...v1.5.1
[1.5.0]: https://github.com/Tom-Joad/buybutler/compare/v1.4.19...v1.5.0
[1.4.19]: https://github.com/Tom-Joad/buybutler/compare/v1.4.18...v1.4.19
[1.4.18]: https://github.com/Tom-Joad/buybutler/compare/v1.4.17...v1.4.18
[1.4.17]: https://github.com/Tom-Joad/buybutler/compare/v1.4.16...v1.4.17
[1.4.16]: https://github.com/Tom-Joad/buybutler/compare/v1.4.15...v1.4.16
[1.4.15]: https://github.com/Tom-Joad/buybutler/compare/v1.4.14...v1.4.15
[1.4.14]: https://github.com/Tom-Joad/buybutler/compare/v1.4.13...v1.4.14
[1.4.13]: https://github.com/Tom-Joad/buybutler/compare/v1.4.12...v1.4.13
[1.4.12]: https://github.com/Tom-Joad/buybutler/compare/v1.4.11...v1.4.12
[1.4.11]: https://github.com/Tom-Joad/buybutler/compare/v1.4.10...v1.4.11
[1.4.10]: https://github.com/Tom-Joad/buybutler/compare/v1.4.9...v1.4.10
[1.4.9]: https://github.com/Tom-Joad/buybutler/compare/v1.4.8...v1.4.9
[1.4.8]: https://github.com/Tom-Joad/buybutler/compare/v1.4.7...v1.4.8
[1.4.7]: https://github.com/Tom-Joad/buybutler/compare/v1.4.6...v1.4.7
[1.4.6]: https://github.com/Tom-Joad/buybutler/compare/v1.4.5...v1.4.6
[1.4.5]: https://github.com/Tom-Joad/buybutler/compare/v1.4.4...v1.4.5
[1.4.4]: https://github.com/Tom-Joad/buybutler/compare/v1.4.3...v1.4.4
[1.4.3]: https://github.com/Tom-Joad/buybutler/compare/v1.4.2...v1.4.3
[1.4.2]: https://github.com/Tom-Joad/buybutler/compare/v1.4.1...v1.4.2
[1.4.1]: https://github.com/Tom-Joad/buybutler/compare/v1.4.0...v1.4.1
[1.4.0]: https://github.com/Tom-Joad/buybutler/compare/v1.3.3...v1.4.0
[1.3.3]: https://github.com/Tom-Joad/buybutler/compare/v1.3.2...v1.3.3
[1.3.2]: https://github.com/Tom-Joad/buybutler/compare/v1.3.1...v1.3.2
[1.3.1]: https://github.com/Tom-Joad/buybutler/compare/v1.3.0...v1.3.1
[1.3.0]: https://github.com/Tom-Joad/buybutler/compare/v1.2.2...v1.3.0
[1.2.2]: https://github.com/Tom-Joad/buybutler/compare/v1.2.1...v1.2.2
[1.2.1]: https://github.com/Tom-Joad/buybutler/compare/v1.2.0...v1.2.1
[1.2.0]: https://github.com/Tom-Joad/buybutler/compare/v1.1.2...v1.2.0
[1.1.2]: https://github.com/Tom-Joad/buybutler/compare/v1.1.1...v1.1.2
[1.1.1]: https://github.com/Tom-Joad/buybutler/compare/v1.1.0...v1.1.1
[1.1.0]: https://github.com/Tom-Joad/buybutler/compare/v1.0.6...v1.1.0
[1.0.6]: https://github.com/Tom-Joad/buybutler/compare/v1.0.5...v1.0.6
[1.0.5]: https://github.com/Tom-Joad/buybutler/compare/v1.0.4...v1.0.5
[1.0.4]: https://github.com/Tom-Joad/buybutler/compare/v1.0.3...v1.0.4
[1.0.3]: https://github.com/Tom-Joad/buybutler/compare/v1.0.2...v1.0.3
[1.0.2]: https://github.com/Tom-Joad/buybutler/compare/v1.0.1...v1.0.2
[1.0.1]: https://github.com/Tom-Joad/buybutler/compare/v1.0.0...v1.0.1
[1.0.0]: https://github.com/Tom-Joad/buybutler/compare/v0.13.0...v1.0.0
[0.13.0]: https://github.com/Tom-Joad/buybutler/compare/v0.12.0...v0.13.0
[0.12.0]: https://github.com/Tom-Joad/buybutler/compare/v0.11.0...v0.12.0
[0.11.0]: https://github.com/Tom-Joad/buybutler/compare/v0.10.0...v0.11.0
[0.10.0]: https://github.com/Tom-Joad/buybutler/compare/v0.9.0...v0.10.0
[0.9.0]: https://github.com/Tom-Joad/buybutler/compare/v0.8.0...v0.9.0
[0.8.0]: https://github.com/Tom-Joad/buybutler/compare/v0.7.0...v0.8.0
[0.7.0]: https://github.com/Tom-Joad/buybutler/compare/v0.6.0...v0.7.0
[0.6.0]: https://github.com/Tom-Joad/buybutler/compare/v0.5.0...v0.6.0
[0.5.0]: https://github.com/Tom-Joad/buybutler/releases/tag/v0.5.0
