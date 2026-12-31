# The driver app and the duty flow that replaces Autologix: the plan (31 Dec 2026)

**Proposed, not approved.** The user, 31 Dec 2026: "now the driver apps, enhance the driver app use full
capability, tell me what more should be in the driver app ... we gonna replace autologix it kind of works same
way like uber, ola ... our dispatcher (or the client in case of mmt we have given them a login) creates a trip
for the guest, timing, pick, drop and a nearby rider is assigned the trip guest gets an otp and when guest gives
the otp ride starts. at end of trip the rider stops the ride ... you say how can you go about that."

What Autologix is and how the team uses it: `docs/autologix-notes.md`. This file is the plan. **Start no step
without his word**; the steps are named D-1 to D-9 so he can say "go D-1".

## What was measured first (live, read only, 31 Dec 2026)

- **Corporate trips a day:** 48 to 162 over the last fourteen days, 100 to 135 on a working day; MMT 15 to 30 of
  them. 26 to 59 drivers run on a day.
- **A driver runs 1 to 5 duties a day** (10 to 30 Dec: 285 driver-days with one, 354 with two, 248 with three,
  77 with four, 10 with five).
- **Bookings are short notice:** of 868 trips typed by hand since 10 Dec, 717 were typed on the day of the trip,
  112 a day or more ahead, 39 after it.
- **December by client:** MongoDB 660, Capgemini 533, MMT 521, Decathlon 319, Dalmia 216, ARC ETS 151, TATA Play
  141, EY 138, Supreme Gartner 125, Amazon 115, PWC 98, SAP India 88. The two biggest are employee transport:
  several guests in one cab on a route.
- **Hired cabs: 2 trips of 3,249.** So nearly every trip is on one of the 90 cabs with a tracker.
- **100 driver logins, all active.** 47 drivers' phones have ever sent a position; 5 drivers have punched in the
  attendance trial.
- **The trackers:** all 90 cabs polled every 5 minutes; 39 had a position under 15 minutes old at 3:30 pm (a
  parked cab reports less often). Intellicar's push is still not switched on.
- **The MIS holds no guest mobile**, and MMT's Trip Report gives none.

## What kind of system this is

Not Uber. Uber matches strangers' cars to riders in seconds and the driver chooses. This is 90 cabs of our own,
about 100 salaried drivers, some 120 trips a day mostly known a few hours ahead, and a dispatcher who knows the
day. So: **the app suggests, the dispatcher assigns, the driver is told and acknowledges.** Assigning by itself
can come later for the plain cases, once the suggestions have been right for a month.

**The trackers are what Autologix never had.** It follows a duty through the driver's phone (six plates were
reporting on 24 Dec). Here the cab's own tracker gives the position, the odometer, the km and the route with no
phone involved. That is why **the app stays what it is, the website in its Android wrapper**: the one thing a
website cannot do, follow a phone with the app shut, is not needed.

## What the app can and cannot do, as it is built

| The phone gives | Used today | For the duty flow |
|---|---|---|
| Notifications with the app shut (web push) | No: a note shows only when the app is opened | A duty assigned, changed or cancelled; and every note there already is |
| Camera | Punch selfie, issue photos | Toll and parking receipts, a no-show photo |
| Position while the app is open | The home, the punch | Where he pressed each step |
| Keeping the screen awake | No | While a trip is on |
| Kept on the phone when there is no signal | Punches, gate photos | Every step of a duty |
| Google Maps, the dialler, WhatsApp opened ready | No | Navigate, Call guest, Share |

**Cannot, and what stands in:**

- **A ringing full-screen call like Uber's.** A notification with sound and vibration is what there is. The
  dispatcher's board shows a duty not acknowledged in five minutes in red, and he rings the driver.
- **Position with the app shut.** The tracker does it. A hired cab (2 trips a month) is followed only while the
  driver's app is open.
- **A live socket.** Vercel has none. The driver gets a push; the dispatcher's board reads again every 30 to 60
  seconds while it is in front of someone, as Fleet does.
- **A fresh position.** The poll is 5 minutes. Good enough to suggest a driver, poor for a guest watching the cab
  come. **Intellicar's push makes it 10 to 60 seconds** and has waited since 16 Dec 2026 for the user to give
  Intellicar the address.

## The design, in six decisions

1. **One trip record.** A booking is an MIS trip from the moment it is made (the Pipeline already takes one with
   no cab and driver). No second table of bookings and no upload afterwards. Beside Open and Closed the trip gets
   a **duty status**: Booked, Assigned, Acknowledged, On the way, Arrived, On trip, Ended, Closed; Cancelled and
   No-show apart. The steps are rows of a table of their own (who, when, where, the odometer), and the new fields
   (status, guest mobile, the client's own reference, the OTP) are columns, not more keys of the trip's JSON.
2. **R-1 comes first.** Today a save of the trip form puts the form's whole copy in place of the record. Once a
   driver's phone writes steps to a trip while a dispatcher has its form open, that would wipe them. The cure is
   Q-18's: a save writes only what the person changed.
3. **The driver's End fills the trip; the office closes it.** At End the server reads the tracker (drop time, km,
   both odometers; the map for EY and PWC rentals, all built on 22 and 23 Dec for the close form), the driver adds
   toll and parking with the receipts (the trip's documents, built), and the rate card works out the fare (built
   for six clients). Close duty becomes a check and one press. The driver is shown the cash to collect, never the
   fare.
4. **The OTP is a setting of the client**, as on Autologix: OTP or none. It fits one guest in one cab (MMT, B2C,
   airport transfers, rentals). It does not fit a shared route (MongoDB, Capgemini): those start without one, and
   the tracker's time and place stand as the proof. **A ride is never stopped by a missing OTP**: "Guest has no
   OTP" asks the office, which starts the trip with one press, and that is kept on the trip.
5. **How the guest gets it.** Free and on the first day: the booking shows the OTP to whoever booked, with
   **Share on WhatsApp** (the message ready: driver, cab, time, OTP, and a link to a page that shows where the
   cab is). By itself, by SMS: the company registers on DLT first (a sender name and the message's wording, some
   days of paperwork), then about Rs 0.15 to 0.25 a message, so Rs 400 a month for MMT and B2C alone and under
   Rs 2,000 for every trip. WhatsApp's own API is about Rs 0.12 to 0.15 a message and a provider's monthly fee.
   **Start with the free one.**
6. **"Nearby" is a ranked list for the dispatcher.** Punched in; free at that hour (no duty of his overlaps);
   how far his cab stands from the pick-up, straight line, by the tracker; and for an electric cab, charge enough
   for the trip. One press assigns. No paid maps: the distance is arithmetic, Navigate opens Google Maps on the
   phone, and addresses are the client's remembered places (Q-13).

**The tracker's limits decide one thing:** a cab has 24 history calls a day and the km job uses 12. A trip's km
therefore come from the odometer read at Start and at End (the "latest" calls, 720 a day), and a history call is
spent only on a map.

## The steps

- **D-1 The trip takes two hands.** R-1; the duty status and its table of steps; guest mobile and the client's
  reference on the trip. Nothing moves on screen but two boxes on the form.
- **D-2 Notifications reach the phone.** Web push: the service worker, a table of each phone's subscription,
  "Allow notifications" on the driver's home. Every note there is today (debit, cash collection, salary slip,
  kit) arrives with the app shut. No new APK: the wrapper already declares notifications.
- **D-3 The driver's duty** (samples first). My duties, today and tomorrow. A duty: Acknowledge, On the way,
  Arrived, Start, End; Navigate, Call guest; each step kept on the phone when there is no signal.
- **D-4 The end of a trip.** The tracker's km, times and map by themselves; toll and parking with receipts;
  No-show with the waiting time and a photo; the dispatcher's Close duty as a check.
- **D-5 The dispatcher's board.** The MIS's lists by duty status (To assign, Not acknowledged, On the way,
  Waiting, On trip, Ended and to close) and **Suggest a driver** on assigning.
- **D-6 The OTP and the guest's page.** The client's setting; the OTP at Start; the office's override; the page a
  guest opens from the link; Share on WhatsApp.
- **D-7 The client's own login**, MMT first. An account tied to one client: books, sees its own trips with the
  status, the driver and the cab, cancels before a cutoff. A week beside Autologix, then the MMT upload goes.
- **D-8 The rest of the driver's app** (below), a piece at a time.
- **D-9 Later, at his word:** SMS once DLT is through; assigning by itself for the plain cases.

**D-7 can go before D-3.** Autologix's plan expired on 31 Aug 2025, and on 24 Dec its own figures showed that no
duty is taken through its driver app end to end. What the team depends on it for is MMT's booking screen. D-1 and
D-7 alone end that dependence; D-2 to D-6 are what make the driver's app worth opening.

## What more belongs in the driver's app (D-8)

In the order of what a driver would use most, each from data the app already holds:

1. **Tomorrow's duties**, so he knows his first pick-up the night before.
2. **My cab:** its charge and range from the tracker, and a warning when the next duty is longer than the range.
3. **The cab's documents on the phone** (RC, insurance, fitness, permit) and his own licence, for a police check.
   They are in the vehicle master already.
4. **Where he stands in the month's race:** his place among the top revenue, how far the one above is, and what
   he earned an hour today.
5. **Cash in my hand:** what he collected today and has not handed in, trip by trip.
6. **Help:** one button that rings the dispatcher and sends where he is; a breakdown or an accident with photos
   (Report a problem is there already).
7. **Hindi.** Most of the app's words are read by drivers in their second language.
8. **A UPI code to show the guest**, so a fare is paid to the company and never becomes cash pending.
9. **A day off asked for from the app**, once attendance has moved here from Truein.

## His to decide

1. The dispatcher assigns from the app's list (recommended), or the app assigns the nearest by itself.
2. A driver acknowledges and cannot decline (recommended: "I cannot do this" rings the dispatcher), or may
   decline.
3. Which clients start with an OTP. Recommended: MMT and B2C; shared routes none.
4. The office closes a duty the driver ended (recommended), or the driver's End closes it.
5. Intellicar's push: only he can ask Intellicar for it.
6. DLT registration for SMS: only the company can apply.
7. When MMT books here, who types **the amount to collect from the guest**? Today it comes in Autologix's report.

## Cost

Nothing new to pay for D-1 to D-8: web push, OpenStreetMap and the trackers are free or already paid. SMS is the
one optional cost, Rs 400 to 2,000 a month, and nothing is charged until it is switched on.
