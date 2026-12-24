# Autologix, as EEE-Taxi uses it today (notes of 24 Dec 2026)

Read through the live account at https://app.autologix.io (Sanjay Kumar's login, the company
EEE-TAXI MOBILITY SOLUTIONS PRIVATE LIMITED) with Playwright on 24 Dec 2026. Nothing was changed:
no booking made, nothing assigned, nothing saved. This is what the platform is, how the ops team
uses it for trip creation, and what it means for our own MIS.

## What it is

A cab-operator "duty" system (bookings, allotment, a driver app, tracking, rate cards, reports).
The account's plan reads **Custom, expired on 31 August 2025** (billing period 1 Jan to 31 Aug 2025)
and the app still works, so the team is on an expired plan. Sign-in is e-mail or phone, then a
password; a user can also switch to a passenger profile.

Top bar: the company (EEE-Taxi), a gear to **Masters and Configurations**, the user menu
(My profile, Switch to passenger profile, Logout). Left rail: **Analytics**, **Live Tracking**,
**Trips** (the Duties page, the one in daily use), **Reports**.

## Duties: the page the dispatchers live on

- Tabs: ALL, REQUESTS, BOOKED, ALLOTED, DISPATCHED, FULFILLED, COMPLETED, PAID,
  CANCELLED & ABORTED, ATTENTION (read 99+). A search box, a **Week** date filter, refresh, and a
  **COLUMN** chooser: External ID, Duty Type & Package, Labels, Booking No., Passenger, Reporting
  Time, Client, Vehicle Group, Date, City, Reporting Address, Driver, Vehicle Type, Garage, Vendor,
  Escort, State, Action. 25 rows a page; the week of 24 Dec held 86 to 88 duties.
- A row: External ID (MMT's own reference, `NC7006...` or `CARP7620...`; a hand-made booking shows
  "-"), Passenger, Reporting Time, Client, Reporting Address, Driver (a green tick once he has
  accepted), Vehicle Type with the plate, and the **status button**: Booked (hovering it shows
  **Allot**, with Assign Driver / Assign Vehicle), Dispatched (with a tracker icon), Completed,
  Cancelled. Beside it: call, share (**Share with Passenger**) and a gear with **Details, Print
  Duty Receipt, Cancel Booking, Modify Duty, Duplicate the Duty**.
- **Assign Driver** opens a searchable list of the account's drivers (name and phone) with a +
  to add a new one; Assign Vehicle the same for cabs.
- **The MMT Corporate bookings are made by MMT's own team.** The user, 24 Dec 2026: "we have
  given mmt login to create trip to mmt team from there they create their own trip and we assign
  the driver after that we download the data from the autologix and upload here in MIS". So MMT's
  people hold a client login on Autologix (a Corporate Customer's booker), book each trip
  themselves with MakeMyTrip's External ID, the passenger's name and phone, the airport or
  address and the reporting time; it lands as Booked with no driver; EEE-Taxi's dispatcher allots
  the driver and cab; and later the Trip Report is downloaded and uploaded to our MIS through
  "Upload MMT file". It is a client-facing booking screen, not a system-to-system feed.
- Dalmia, EY, Decathlon and the rest are **typed in by hand** (the Requester Name on a duty is the
  EEE-Taxi user who booked it: Jishnu Nanda, Sumit kumar).

## The life of a duty

Booked -> Allotted (driver and vehicle) -> Dispatched -> then the driver app moves it through
**DRIVER ON THE WAY -> READY FOR PICKUP -> ONGOING TRIP -> FULFILLED -> COMPLETED** (the stepper
on the details panel) -> PAID. Cancelled & Aborted apart. REQUESTS is where a client-raised or
feed-raised request waits before it is booked; ATTENTION is whatever needs a hand.

## Duty Details (the side panel)

- Header: a 14-digit duty number, the status chip, call, share, a menu.
- **Booking Details**: passenger name and phone; Client; Vendor (EEE-Taxi itself); **Request
  Type** (Airport Transfer, Pickup and Drop, Rental ...); **Vehicle Type** (Sedan, Sedan Electric,
  SUV/MPV ...); **Package Type** (Airport to City, City to Airport, P2P, 4hr 40kms ...); Requester
  Name; Special Instructions; Escort Request (Yes/No); POC; **Labels** (Corporate, VIP); PRINT.
- **Driver & Vehicle**: the driver (name, phone, licence number, languages, status Accepted,
  Remove driver) and the vehicle (name, plate, type, seating, fuel, Remove vehicle). A **Vendor**
  tab beside it (for a duty given to another operator).
- **Route Details**: State & City, Date and time, Trip Start Point and Trip End Point as Google
  Places text, with **EDIT** (date/time, start, end).
- A completed duty shows the same: the panel carries **no kilometres, no times of the run and no
  fare** -- those are in the Reports' Trip Report, not on the duty.

## Create New Booking (the form, top to bottom)

1. **State** (Delhi, Haryana, Karnataka, Telangana, Uttar Pradesh) and **City** (New Delhi).
2. **Trip Type** Regular / Lite; **User** Corporate; **Select Client** (the 41 corporate
   customers: MMT Corporate, Ernst & Young LLP, Dalmia Bharat Ltd, the Decathlon stores, TATA PLAY
   LIMITED, PWC, NASSCOM, STMicroelectronics, B2C, "eee-taxi maintenance", several vendors ...).
3. **Package Details**: Request Type (Rental Rides, City Rides, Airport Rides, Outstation Rides;
   EY is offered Rental and City) and Package (from the client's rate card; EY shows "No Packages
   Found", so its fares are not on Autologix).
4. **Booking Details**: Pickup (places search), PASSENGER (from the client's networked employees,
   or new), ADD WAY POINT, Drop Point, Date and time (dd/mm/yyyy hh:mm), ADD.
5. **Vehicle Details**: Vehicle Type, Vehicle Category (Basic / Premium / Luxury), Vehicle.
6. **Escort & Instructions**: Trip Escort; Special Instructions (FLIGHT NUMBER, BUS NUMBER, TRAIN
   NUMBER, OTHERS); Mask User Email; Passenger / Duty / Billing Communication ticks; Booking POC
   and Billing POC (phone or e-mail); Labels.

## Masters and Configurations (the gear)

**Masters**
- **Duty Types = the rate cards.** Request Type x Package x Vehicle Group gives **Base Fare,
  Rate/Hr, Rate/Km** (on the company card: Rental Rides, 4hr 40kms, "Sedan and Similar" = Sedan
  Electric, Premium: 900 / 90 / 21). Packages on the account: B2C Point to Point (1hr 15km),
  2hr 20kms, 4hr 40kms, 6hr 60kms, 8hr 80kms, 10Hr 100Kms, 12Hr 120Kms. "Manage duty type" edits
  every group's three figures a package. The same card sits **per client** under Corporate
  Customers, Billing Details.
- **Vehicle Groups** (14): Tempo traveller (20+1), HYCROSS/INVECTO, D'ZIRE/AMEZ/AURA,
  ERTIGA/RUMION, Force Urbania (16+1 and 15+1), Innova Crysta, Toyota Innova Hycross, BYD and
  SUV, MG-ZS, Tigor, Tigor and similar, Citroen, Sedan and Similar -- each Basic, Premium or
  Luxury, with the vehicle types it holds.
- **Vehicle Types**: Hatchback, Hatchback Electric, Sedan, Sedan Electric, SUV/MPV, Luxury,
  Tempo Traveller, Bus, Auto Rickshaw, Bike.
- **Vehicles** ("My Vehicles"): plate, name, type, fuel, the driver attached. The list shown was
  mostly hired Innovas and an Ertiga beside our Tigors and Citroens; Company Settings counts
  **254 vehicles** on the account against the 90 of our vehicle master.
- **Drivers**: **925** on the account (duplicates and test names among them) against the 336 of
  our Truein master; a driver's profile holds licence number, name on licence, expiry, blood
  group, files, a Verified badge; drivers are "Invited by Self".
- **Users** (776 people on the account: office users and clients' bookers, Lalit Mohan, Deepak
  Kaushik, Vivaan Khajuria, Munesh, Vinod Binwal ...).
- **Garages**: one, eee-Taxi Vasant Kunj (Mukteshwar Dham, Andheria Bagh, Mehrauli).
- **Additional Charges**: No Show (flat), Waiting (per minute or hour), Cancellation (by time).
- **Extra Expenses**: Toll Charges, Night Charges, Surcharges, Driver Charges, Guide Charges,
  Cleaning Charges, Covid19 Kit Charges, Others, Additional Charges, MCD, Night Charge
  (11:00 PM - 5:00 AM), Airport Entry Fee, Parking Charges, Cold Drinks -- each taxable or not,
  time-based or not.
- **Taxes**: GST 12%, 5%, 12%, 18%. **Labels**: Corporate, VIP. **Receipt Series**: none set.

**Customers**
- **Corporate Customers** (41), each with: Basic Details (organisation, address, primary and
  additional contact, documents); **Billing Details** (rate card by state, city, request type and
  package; **Billing Method: Automated G to G Billing or P to P Billing with Extras**; no-show,
  waiting and cancellation charges; tax); **Passengers** (the client's networked employees, with
  mobile and e-mail; EY had 20 shown); **Configurations** (trip authentication OTP / signature /
  both / none, trip modification rules, cutoff hours to raise a request, cancellation cutoff,
  no-show rules, emergency number, terms, admin e-mail and login domains, escort management, trip
  receipt by e-mail/SMS, payment reminder, allow changes to an ongoing trip, booking auto-accept).
- **Individual Customers**: the B2C passengers. **Retail Duty Types**: the B2C rate card (empty).

**Settings**: Plans and Usage (above), Company Settings (name, address, GST and its proof, legal
name, nature of business, registration date; 5 states and 8 cities; the counts above),
Configurations.

## Live Tracking, Reports, Analytics

- **Live Tracking**: a Leaflet map with Stationary / Moving / Overspeeding / Unreachable counts
  (2 / 0 / 0 / 4 at the time) and six plates reporting (DL52GD5772, UP11DT5756, HR55AX1890,
  HR55BB0158, HR66C2704, HR55BB1651). This is Autologix's own tracking through the driver app,
  not Intellicar; our Fleet page tracks all 90 cabs by the hardware trackers.
- **Reports**: Trip Report, Usage Report, Passenger No Show, Driver Duties, Driver No Show, Vehicle
  Masters, Driver Masters, Employee Masters, B2C Trip Report, Trip Receipt Report, Feedback Report,
  Comprehensive Trip Report, Request Report -- by client (Select All or several), start and end
  date, Detail or Summary. **The Trip Report is the MMT export our MIS upload reads.**
- **Analytics**: Today's New Requests, Ongoing, Completed, Cancelled, Total Kilometers, Billing
  Amount, Network Duties (all 0: nobody closes duties through the driver app's full flow), and a
  LIVE tab (15 active vehicles).

## What this means for our app

The user, 24 Dec 2026: "we will soon gonna replace the autologix therefore i asked you to take a
look at this". The replacement, as the flow above says, is three things, in the order the work
happens today:

1. **A client booking login.** MMT's team (and any other client who books for itself) signs in to
   our app and creates its own trips: passenger name and phone, pickup, drop, date and time,
   request type and package, vehicle type, flight number, special instructions, its own
   reference number (MMT's `NC...` / `CARP...`), and sees the status and the driver once allotted.
   That is a new user type -- a **client booker** -- with See and Add on its own trips only, the
   way the driver's login sees only his own rows. The trip it makes is an MIS trip in the Pipeline
   with no cab and driver (which the MIS already allows), so nothing is uploaded afterwards and
   the MMT upload becomes unnecessary for those trips.
2. **Allotment by the dispatcher**, which the MIS has: the pipeline trip's cab and driver are
   filled in on Edit. Autologix adds a driver-accepts step (the green tick) and a vehicle-group
   check against the client's rate card; both are small additions.
3. **The driver's steps** -- on the way, ready for pickup, ongoing, fulfilled -- from his own
   login, so the dispatcher sees where a duty stands without a phone call, and the drop time and
   km come off the tracker at the end (the close form already fills them). Today the MIS has
   Open and Closed; these would sit between.
Then the Trip Report download and the MMT upload go, because the trips were ours from the start.
2. **Hand-made bookings are already ours.** Dalmia, EY, Decathlon, PWC and the rest are typed into
   Autologix by the same dispatchers who type them into the MIS, twice. The MIS's New trip form
   already holds every field Autologix asks for except: way points, Trip Escort, a Booking and a
   Billing POC, Labels, and the flight / bus / train number as a structured field.
3. **Status.** Autologix has Requests, Booked, Allotted, Dispatched, Fulfilled, Completed, Paid and
   Cancelled, driven by the driver's app. The MIS has Open and Closed (and Pipeline). The driver
   app's steps (on the way, ready for pickup, ongoing, fulfilled) are what our driver portal would
   need to add for the dispatchers to stop needing Autologix's board.
4. **Rate cards have the same shape**: request type x package x vehicle group -> base, per hour,
   per km, plus a list of extras (toll, MCD, parking, night 11 PM to 5 AM, airport entry). Ours
   already price PWC, EY, Dalmia, Decathlon and Capgemini this way; EY's card on Autologix is
   empty, so nothing there is better than ours.
5. **Masters are duplicated and dirtier there**: 925 drivers and 254 vehicles against our 336
   and 90, with test rows and hired cabs mixed in. Ours, fed by Truein, are the cleaner record.
6. **Two things worth copying**: the per-client configuration (trip OTP or signature, cutoffs,
   auto-accept, receipts by SMS/e-mail) and the no-show / waiting / cancellation charges as named
   masters rather than remarks.
7. **The plan is expired** (31 Aug 2025). If Autologix switches the account off, the MMT bookings
   stop arriving anywhere; the Trip Report export would stop with it.

Not looked at: whether Autologix offers an API to pull duties from (nothing in the UI says so);
what the PAID tab records; Print Duty Receipt (it opens a print view).
