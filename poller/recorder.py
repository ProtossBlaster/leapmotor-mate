"""
Recorder: reacts to state machine events to persist trips, charges, and positions.
"""
import logging
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import NamedTuple, Optional

from db import (Database, _RECOVERY_MAX_GAP_S, _WB_STUCK_MIN_KW, _now_iso, _generator_was_running)
from schema import WALLBOX_ENERGY_KWH, WALLBOX_POWER_KW
from state_machine import (State, StateMachine, StateEvent, _PARKED_STATES,
                           FROZEN_DRIVE_LIMIT_S)
from client import VehicleData

log = logging.getLogger(__name__)


def _frame_iso(data: VehicleData) -> Optional[str]:
    """The CAR's own clock on this frame, as ISO-UTC. None when the frame carries no timestamp."""
    if not getattr(data, "timestamp_ms", None):
        return None
    return datetime.fromtimestamp(data.timestamp_ms / 1000, timezone.utc).isoformat()


class OdometerReading(NamedTuple):
    """The odometer the unseen kilometres are measured from, with what was read beside it: the SoC
    and the time (ours) that give their energy and their start, whether the car was charging, and
    the car's frame, whose repeats are no new reading."""
    odometer_km: float
    soc: Optional[float]
    at: Optional[str]
    charging: bool = False
    frame_ts: Optional[int] = None
    # Set when a fresh reading with this odometer came with the battery already down by a missed
    # charge's step: that drop is a drive the odometer has not shown yet (#551). The baseline then
    # stays where it was, and a trip measured from it has no duration it could know.
    held: bool = False

    @classmethod
    def of(cls, data) -> "OdometerReading":
        """The reading in hand, at this moment on our clock."""
        return cls(data.odometer_km, data.soc, _now_iso(), data.charging_status > 0,
                   data.timestamp_ms or None)


class _TripPoll(NamedTuple):
    """What one poll added to the active trip: the `positions` row it wrote, its route point (None
    without a GPS fix) and its regen. Known by the rows, in the order they were written, so a part
    of the trip can be told apart without asking any clock."""
    position_id: int
    point_id: Optional[int]
    regen_kwh: float


class Recorder:
    def __init__(self, db: Database, vehicle_id: int):
        self._db = db
        self._vehicle_id = vehicle_id
        self._sm = StateMachine()
        self._active_trip_id: Optional[int] = None
        self._active_charge_id: Optional[int] = None
        self._trip_polls: list[_TripPoll] = []
        # The last litre reading the car gave, from any poll — the baseline the regen gate uses to
        # tell braking from the range-extender's generator. NOT reset per trip on purpose: the poll
        # that opens a drive then already has something to compare against. None on a BEV for ever.
        self._last_fuel_l: Optional[float] = None
        self._max_charge_kw: float = 0.0
        # Whether the active charge may trust the home wallbox counter (decided from its GPS at open
        # / resume). Default True = attribute, so anything unlocated behaves exactly as before.
        self._charge_at_wallbox: bool = True
        # The counter is read on the side: the charge is away from the learned wallbox location (#442).
        self._wb_probe: bool = False
        self._started: bool = False
        # SoC-jump charge reconstruction (GitHub #29): baseline SoC + when we last saw it.
        self._last_soc: Optional[float] = None
        self._last_soc_ts: Optional[str] = None
        # The frame the SoC baseline was last read from (None without the car's clock): a repeat of it is
        # no news, so it does not move the baseline's time (#501).
        self._last_soc_frame: Optional[int] = None
        # Set by the close in _handle_event, read and cleared by _maybe_reconstruct_charge in the
        # SAME poll: the two run in that order inside process(), so without it the reconstruction
        # sees the state the close just produced. See the guard there.
        self._charge_closed_this_poll: bool = False
        self._reconstruct_min_pct: float = 2.0   # min SoC rise to call it a (missed) charge
        # Odometer-jump TRIP reconstruction (#118): baseline odometer reading. A parked car's odometer
        # never moves, so any jump while parked = a drive we missed offline. Whole-km signal → 1 km floor.
        self._odometer_reading: Optional[OdometerReading] = None
        self._reconstruct_min_km: float = 1.0
        # When the cloud last told us something new, on our clock (a repeated frame is not news):
        # how long a silence has lasted, for _outage_was_brief.
        self._last_fresh_ts: Optional[str] = None
        # Timestamp of the last cloud frame (#128) — see process() for what a repeat means.
        self._last_frame_ts: Optional[int] = None
        # The last fresh frame's clock (None without one): where the next reading's regen span starts.
        self._last_reading_ts: Optional[int] = None
        # Our clock as this poll began, before its frame was saved: every `positions` row older than
        # this was already on disk. See _settle_trip_after_outage.
        self._polled_at: Optional[str] = None

    @property
    def state(self) -> State:
        return self._sm.state

    @property
    def _regen_kwh(self) -> float:
        return sum(poll.regen_kwh for poll in self._trip_polls)

    @property
    def poll_interval(self) -> int:
        return self._sm.poll_interval

    def set_poll_intervals(self, parked: int, driving: int) -> None:
        self._sm.poll_parked = parked
        self._sm.poll_driving = driving

    def set_reconstruct_min_pct(self, pct: float) -> None:
        """Min SoC rise (%) that counts as a charge missed while the car was asleep (Settings).
        Hard floor of 1.0%: below that, parked SoC sensor noise / BMS recalibration jitter
        would invent phantom charges (the value is also clamped in the settings endpoint, but
        guard here too in case the DB was hand-edited)."""
        if pct and pct > 0:
            self._reconstruct_min_pct = max(1.0, pct)

    def _resume_or_close(self, data: VehicleData) -> None:
        """At startup, reconcile sessions left open by a previous run (poller/HA
        restart, crash). If the activity is STILL ongoing, RESUME the open session
        instead of closing it — this avoids fragmenting one physical charge/trip into
        multiple DB records. If it's no longer ongoing, close it (crash recovery)."""
        # Same guard as the state machine: a charge postponed to its programmed window (1149 == 4)
        # reads as plugged, and must not RESUME a session left open by the previous run — the car
        # is holding the cable, not charging (#243).
        is_charging = data.charging_status > 0 or (data.plug_connected and not data.charge_deferred)
        is_driving  = data.gear in ("D", "R", "N") or data.speed_kmh > 1

        open_charge = self._db.get_open_charge(self._vehicle_id)
        if open_charge:
            if is_charging:
                self._active_charge_id = open_charge["id"]
                self._max_charge_kw = open_charge["max_power_kw"] or 0.0
                # Away from the wallbox, it goes on being read on the side only if it was from the
                # start (#442): one opened by an older version would be measured from halfway.
                at_wallbox = self._db.wallbox_energy_applies(
                    self._vehicle_id, open_charge["latitude"], open_charge["longitude"])
                self._wb_probe = not at_wallbox and open_charge["wb_probe_last_kwh"] is not None
                self._charge_at_wallbox = at_wallbox or self._wb_probe
                self._sm.state = State.CHARGING
                log.info("Resumed open charge #%d (car still charging)", open_charge["id"])
            else:
                self._db.close_orphan_charges(self._vehicle_id)

        open_trip = self._db.get_open_trip(self._vehicle_id)
        if open_trip:
            if is_driving and not is_charging:
                self._active_trip_id = open_trip["id"]
                self._sm.state = State.DRIVING
                log.info("Resumed open trip #%d (car still driving)", open_trip["id"])
            # Only the newest can still be the drive in progress. Older versions could leave several
            # open (an outage ending in P left one, the next departure opened another): the rest
            # are closed on their own points.
            self._db.close_orphan_trips(self._vehicle_id, keep=self._active_trip_id)

    def process(self, data: VehicleData) -> None:
        """Called every poll cycle with fresh vehicle data."""
        if not self._started:
            self._started = True
            self._resume_or_close(data)
            # Seed the SoC baseline from the last position on disk so a charge that happened
            # while the poller was DOWN is still caught on the first poll back (GitHub #29).
            prev_soc, prev_ts = self._db.get_last_soc(self._vehicle_id)
            if prev_soc is not None:
                self._last_soc, self._last_soc_ts = prev_soc, prev_ts
            else:                                   # fresh DB → no baseline; skip first-poll reconstruct
                self._last_soc, self._last_soc_ts = data.soc, _now_iso()
            # Seed the odometer baseline too, so a DRIVE during poller downtime is caught on the first
            # poll back (odometer-jump trip reconstruction, #118). None on a fresh DB → first poll just seeds it.
            # One row for all three: the SoC baseline above may come from a later row that had none.
            last = self._db.get_last_odometer_reading(self._vehicle_id)
            self._odometer_reading = OdometerReading(*last) if last else None
            # And the frame baseline, for the same reason the other two are seeded: it lives in memory,
            # so without this the FIRST poll after any restart can never be a repeat — and a frame the
            # cloud is only re-serving gets recorded as if it were fresh. See get_last_frame_ts.
            self._last_frame_ts = self._db.get_last_frame_ts(self._vehicle_id)
            self._last_soc_frame = self._last_frame_ts

        # When the car is unreachable (4G dead zone, or the eSIM re-registering on a foreign network
        # at a border) the cloud does not say so — it re-serves the LAST frame it received: identical
        # payload, identical timestamp, poll after poll. While DRIVING that is a lie, because a car
        # that is really moving pushes a fresh frame every single time. Recording the repeats invents
        # data: a flat speed plateau, a route that stands still, regen accrued from a frozen current
        # (#128). Frame identity is the test — it needs no threshold, so a host clock skewed against
        # the cloud (−48s in the wild) cannot fool it.
        stale = bool(data.timestamp_ms) and data.timestamp_ms == self._last_frame_ts
        went_back = bool(data.timestamp_ms and self._last_frame_ts and data.timestamp_ms < self._last_frame_ts)
        prev_reading_ts = self._last_reading_ts
        if not stale:
            # Without a clock, or older than the frame before it, a frame cannot place the next one in time.
            self._last_reading_ts = None if went_back else data.timestamp_ms or None
        if data.timestamp_ms:
            self._last_frame_ts = data.timestamp_ms

        # NB: the state machine below must still see every frame, repeats included. If the last real
        # frame said gear P (car parked, then the modem dropped), the SM needs its PARKED_CONFIRM
        # readings to close the trip — hiding them would strand the trip open until the link returns,
        # which is the very bug #128 reports.
        self._polled_at = _now_iso()
        position_id = None
        if not (stale and self._sm.state == State.DRIVING):
            position_id = self._db.save_position(self._vehicle_id, data)

        # Read the baseline before advancing it: the regen gate below asks what the counter said
        # at the PREVIOUS reading, not at this one.
        fuel_before = self._last_fuel_l
        if data.fuel_liters is not None:
            self._last_fuel_l = data.fuel_liters

        self._charge_closed_this_poll = False
        events = self._sm.update(data)
        for event in events:
            self._handle_event(event, data)

        # During active trip: record GPS point and accumulate regen.
        # Regen = energy flowing INTO the pack while unplugged. charge_power_kw is now a
        # magnitude (|current×voltage|), so we gate on a clearly-negative charge current
        # (1178 < 0 = into pack, per the Leapmotor convention). The B10 sign still needs
        # on-road verification — gating this way stays conservative: at worst it counts 0,
        # never mistaking driving discharge for regen.
        if self._sm.state == State.DRIVING and self._active_trip_id and not stale:
            point_id = self._db.add_trip_position(self._active_trip_id, data)
            # …and on a range-extender, only when the generator was NOT running. It refills the
            # pack while driving, unplugged, with the same sign as braking, so petrol burned to make
            # electricity was being recorded as recovered energy. Measured on @ebagnoli's signal log
            # (19/09/2026, the one drive of his month where the generator ran): 3.761 of the 4.226
            # kWh that passed this gate — 89% — arrived while the millilitre counter was falling.
            # Over his 50 drives the share is 6.4%, because it ran on exactly one of them: the
            # figure is RIGHT on a pure-electric drive and almost entirely wrong on a generator one.
            #
            # 3263 counts MILLILITRES and a generator burns tens of them between two polls, so a
            # fall since the last reading is the generator, at a resolution nothing else here has.
            # A poll that carried no reading is not evidence either way and does not gate — the
            # signal arrives on about two polls in three, and refusing to count without it would
            # quietly zero the regen of a car that reports it intermittently.
            #
            # Deliberately a LOWER BOUND: braking while the generator runs is real recovery and
            # goes with it, because the pack current carries no way to split the two. A number that
            # is only ever too small is one an owner can act on; one inflated by petrol is not.
            # → tests/test_a_reevs_regen_is_braking_not_its_own_generator.py
            _generator_ran = _generator_was_running(fuel_before, data.fuel_liters)
            regen = 0.0
            if (not data.plug_connected and (data.charge_current_a or 0) < -3.0
                    and data.charge_power_kw is not None and not _generator_ran):
                # A reading stands for the time since the previous fresh frame on the car's clock (polls come
                # late, and some cars send frames less often); one interval without a usable gap.
                span = self._sm.poll_driving
                if data.timestamp_ms and prev_reading_ts:
                    gap = (data.timestamp_ms - prev_reading_ts) / 1000
                    if 0 < gap <= _RECOVERY_MAX_GAP_S:
                        span = gap
                regen = data.charge_power_kw * span / 3600
            self._trip_polls.append(_TripPoll(position_id, point_id, regen))

        # During active charge: track peak power, and sum the wallbox counter's rises so the billed
        # energy is MEASURED (reset/race-proof). Both are persisted → survive a poller restart mid-charge.
        if self._sm.state == State.CHARGING and self._active_charge_id:
            if data.charge_power_kw is not None and data.charge_power_kw > self._max_charge_kw:
                self._max_charge_kw = data.charge_power_kw
                self._db.update_charge_max_power(self._active_charge_id, self._max_charge_kw)
            if self._charge_at_wallbox:
                reading = self._read_wallbox()
                wb = reading.get("energy_kwh")
                # Kept with the poll's row, so the chart's wallbox line outlives Home Assistant's history.
                # Not for a counter read on the side (#442): on a public charge it is not this charge's
                # line, and one that turns out to be is filled from Home Assistant like any home charge.
                if not self._wb_probe:
                    self._db.save_ha_samples_at_position(position_id, {WALLBOX_POWER_KW: reading.get("power_kw"),
                                                                 WALLBOX_ENERGY_KWH: wb})
                if wb is not None:
                    # What the CAR says it took over this poll — the only thing that can tell a
                    # STOPPED counter from a slow one (#215). Sent only while the car reports real
                    # power: below that a flat counter proves nothing, because nothing is flowing.
                    #
                    # And only on a FRESH frame, for the same reason the regen above is gated: a
                    # re-served frame still reads "7 kW" long after the car stopped drawing, so
                    # every repeat would pile fictional energy onto wb_stuck_kwh and — past 3 kWh,
                    # about 26 minutes of a dark link at the default cadence — make finalize_charge
                    # throw away a wallbox total that was never wrong. The counter reading itself is
                    # NOT gated: it comes from Home Assistant, not from the cloud that went quiet.
                    car_kwh = (data.charge_power_kw * (self._sm.poll_interval / 3600)
                               if not stale and data.charge_power_kw is not None
                               and data.charge_power_kw >= _WB_STUCK_MIN_KW else 0.0)
                    self._accumulate_wallbox(wb, car_kwh)
                    log.debug("Charge #%d: wallbox counter %.3f kWh", self._active_charge_id, wb)
                else:
                    # Home Assistant had no answer: this poll measured nothing, and a total summed
                    # across time nobody measured is not a total (#295). Counted, not guessed.
                    self._db.note_wallbox_unread(self._active_charge_id, self._sm.poll_interval / 60)

        # The charge first: one it finds in this poll is a charge between the two ends of any drive
        # the trip reconstruction finds, and their SoC then says nothing about what the drive spent.
        self._maybe_reconstruct_charge(data)
        self._maybe_reconstruct_trip(data)
        # Last, so everything above still saw the previous one. No `and data.timestamp_ms` guard:
        # a frame with no clock is never `stale`, so it advances anyway — and it should. Not
        # advancing on it would freeze the baseline on a car that reports fine but timestamps only
        # some frames, stretching a window that was never dark. (Written with the guard first; a
        # mutation survived because the two branches are identical, which is what proved it dead.)
        if not stale:
            self._last_fresh_ts = _now_iso()

    def _outage_was_brief(self) -> bool:
        """Was the cloud's silence short enough that the drive can still be one drive?

        Bounded by the half hour that already ends a frozen drive: past `FROZEN_DRIVE_LIMIT_S`
        Mate declares a drive over on its own, so a longer silence cannot be called its middle.
        Measured from the moment the cloud last had news, which is where the silence began.
        → tests/test_a_drive_survives_a_gap_in_the_cloud.py
        """
        if self._last_fresh_ts is None:
            return False
        try:
            began = datetime.fromisoformat(self._last_fresh_ts)
            return (datetime.fromisoformat(_now_iso()) - began).total_seconds() < FROZEN_DRIVE_LIMIT_S
        except (TypeError, ValueError):
            return False

    def _record_offline_gap(self, data: Optional[VehicleData]) -> None:
        """Kilometres that appeared while the cloud was quiet get a row of their own — never the
        trip that happens to open next.

        ⛔ THIS REPLACES THE ANCHOR (#130, #233). Until v3.10.6 the same reading was used to move
        the opening trip's start odometer, SoC and position BACK over those kilometres, so that a
        drive whose first minutes went unseen still measured right. It works when the silence really
        does sit at the front of THIS drive — and it is wrong every other time, which the data
        cannot distinguish: put the car in D after a silent stretch and the trip is born carrying
        50 km, the SoC that went with them and a start point 50 km away, before the car has moved.
        Worse, the trip's start time is NOW, so kilometres driven yesterday are counted under today.

        The kilometres are not lost. They are declared, apart, as what they are: measured, and
        attributable to no trip. → poller/db.record_offline_gap

        Runs at trip OPEN, where the odometer baseline holds the last fresh reading that carried an
        odometer, with its SoC and time — which is where the silence began, and is not the same as
        the last poll.
        """
        prev = self._odometer_reading
        if data is None or prev is None or prev.soc is None:
            return
        # A charge since that reading puts back part of what the kilometres spent: the SoC of the
        # two ends is then no measure of them, and the stretch is kept without it.
        charged = (data.odometer_km or 0) > prev.odometer_km and self._charged_since(prev)
        self._db.record_offline_gap(
            self._vehicle_id,
            started_at=prev.at or _now_iso(), ended_at=_now_iso(),
            odo_start=prev.odometer_km, odo_end=data.odometer_km or 0,
            soc_start=None if charged else prev.soc, soc_end=None if charged else data.soc)

    def _charged_since(self, reading: OdometerReading) -> bool:
        """Whether a charge may have put SoC back after `reading`, so that the SoC of the two ends
        is no measure of what was driven between them."""
        if reading.charging and (reading.soc or 0) < 100:
            return True     # read mid-charge with room left: nobody saw where the charge stopped
        if self._db.charge_open_since(self._vehicle_id, reading.at):
            return True     # a session open since, live or rebuilt from the SoC in this poll
        return self._db.charging_read_since(self._vehicle_id, reading.at, reading.frame_ts)

    def _maybe_reconstruct_trip(self, data: VehicleData) -> None:
        """Catch a DRIVE that was never seen live — the trip twin of _maybe_reconstruct_charge (#118).
        While the car is offline to the cloud the poller gets no live signals (or only stale ones), so a
        whole trip can happen without a single DRIVING poll: the live state machine never opens a trip and
        it's lost (same root as the missed-charge case #29). The one trace left is the ODOMETER that jumped
        while the car looks parked. Detect that jump and reconstruct the trip from the odometer delta.

        Runs every poll; the odometer baseline advances on every fresh reading that carries one, so a
        LIVE trip (odometer rising while state == DRIVING) is skipped here — the live path records
        those, with GPS. We only reconstruct when parked or charging, with no trip open, the odometer
        clearly advanced (≥1 km), and the SoC did NOT rise (a rise means a charge, which
        _maybe_reconstruct_charge owns).

        A reading without an odometer (parsed as 0) does not move the baseline: it used to, and the
        next reading then had nothing to measure from, so the drive before it was recorded nowhere.
        Nor does a repeat of the frame it was read from: the baseline's time is where the news
        stopped, not the last poll, or a drive behind a frozen frame collapses into one polling
        interval (#244). The baseline is the first reading of a frame to carry an odometer; one
        without the car's clock is never taken for a repeat."""
        prev = self._odometer_reading
        reading = OdometerReading.of(data)
        if (data.odometer_km or 0) > 0 and (prev is None or reading.frame_ts is None
                                             or reading.frame_ts != prev.frame_ts):
            if (prev is not None and prev.soc is not None and data.soc is not None
                    and data.odometer_km == prev.odometer_km
                    and prev.soc - data.soc >= self._reconstruct_min_pct):
                # The battery fell by a missed charge's step and the odometer did not move: the car
                # has driven and not said so yet (#551: 69.0 → 50.5 % at 5888 km, the odometer an
                # hour later). Moving here would start that drive on its far side, at 0 kWh.
                self._odometer_reading = prev._replace(held=True)
            else:
                self._odometer_reading = reading
        if prev is None or prev.soc is None or prev.at is None:
            return
        prev_odo, prev_soc, prev_ts = prev.odometer_km, prev.soc, prev.at
        if (self._sm.state not in _PARKED_STATES and self._sm.state != State.CHARGING) \
                or self._active_trip_id is not None:
            return                                              # a live trip owns this drive
        if not (data.odometer_km or 0) > prev_odo:
            return                                              # no advance / no odometer → skip
        if (data.odometer_km - prev_odo) < self._reconstruct_min_km:
            return                                              # sub-1 km blip, not a trip
        # A charge under way when the baseline was read, or seen since — live (a poll that is already
        # charging has opened its session by now), or found by the SoC this very poll — sits between
        # the two ends: their SoC is the drive's spend minus what the charge put back.
        charged = self._charged_since(prev)
        if charged or data.soc - prev_soc > 0.5:
            # The SoC went UP, so this is not a pure drive and a trip rebuilt from it would carry
            # an impossible consumption. The kilometres, though, were really driven: throwing them
            # away with the trip is how 80 km disappeared off a real car over nine days of poller
            # downtime (24/09/2026) — one reconstructed charge written for the SoC, and nothing at
            # all for the distance. They are exactly what offline_gaps holds: measured, and
            # attributable to no trip. The energy is deliberately left out — how much of the rise
            # was the charge and how much the drive cannot be told apart, and half a fraction is
            # worse than none. A charge that did not outweigh the drive leaves no SoC to go by.
            self._db.record_offline_gap(
                self._vehicle_id,
                started_at=prev_ts, ended_at=_now_iso(),
                odo_start=prev_odo, odo_end=data.odometer_km or 0,
                soc_start=None if charged else prev_soc, soc_end=None if charged else data.soc)
            return
        # Start where the news stopped, not where the last poll happened: the baseline's time. The
        # two are the same on a healthy link and hours apart behind a frozen frame — and it is the
        # second case that produced 4 km "in 30 seconds", an implied 480 km/h, and a trip with no
        # duration at all.
        if prev.held:
            self._db.create_reconstructed_trip(self._vehicle_id, prev_soc, prev_odo, prev_ts, data,
                                               duration_known=False)
        else:
            self._db.create_reconstructed_trip(self._vehicle_id, prev_soc, prev_odo, prev_ts, data)

    def _maybe_reconstruct_charge(self, data: VehicleData) -> None:
        """Catch a charge that was never seen live. While the car is asleep/offline to the cloud
        the poller gets no live signals (EmptyStatusError) — or only stale ones — so a home charge
        can start and finish without a single poll ever showing plug/current: the live state machine
        never enters CHARGING and the session is lost (GitHub #29; same root as the "not real-time"
        reports #27/#28). The one trace left is a SoC that JUMPED up while parked. Detect that jump
        and reconstruct the charge from the SoC delta.

        Runs every poll, so a live charge (whose SoC rises gradually while state == CHARGING) is
        skipped here — the live path records those, with real power and wallbox cost. We only
        reconstruct when parked, with no charge open, and the rise clears the threshold (so
        vampire-drain drops and BMS recalibration jitter never invent a phantom charge).

        The baseline's time is where the news stopped: the first reading of its SoC, or of its frame
        when the car sends a clock — not the last poll. Behind a frozen frame the two are days apart,
        and measuring from the last poll put a whole charge into 30 seconds: 12.6 kWh at an implied
        1512 kW, thrown away as impossible (#501, a T03, which sends no frame clock — so there a
        repeat cannot be told from a fresh frame, and only a change of SoC is news). The trip
        reconstruction does the same (#244)."""
        prev_soc, prev_ts = self._last_soc, self._last_soc_ts
        frame = data.timestamp_ms or None
        if data.soc != prev_soc or (frame is not None and frame != self._last_soc_frame):
            self._last_soc, self._last_soc_ts = data.soc, _now_iso()
        if frame is not None:
            self._last_soc_frame = frame
        if prev_soc is None or prev_ts is None:
            return
        # A charge closed on THIS poll owns that SoC rise — it has just been written as a live row.
        # The events run before this pass, so by now the state is back to parked and the id is
        # None: the guard below is answered correctly and still lets the same energy through a
        # second time as a "reconstructed" charge on top of the real one. Measured on the real
        # Recorder: one 40→78 charge behind a frozen frame came out as 24.7 kWh live AND 20.8 kWh
        # reconstructed. The baseline above has already advanced, so the next poll compares against
        # this reading and nothing is left dangling.
        if self._charge_closed_this_poll:
            return
        if self._sm.state not in _PARKED_STATES or self._active_charge_id is not None:
            return                                                 # live charge/trip owns this
        if data.soc - prev_soc < self._reconstruct_min_pct:
            return                                                 # drop or jitter, not a charge
        self._db.create_reconstructed_charge(self._vehicle_id, prev_soc, prev_ts, data)

    # Below this a movement is a manoeuvre, not a trip: finalize it, then drop it. It was 0.5 km
    # from v1.0.4 to match HA's leapmotor_trip ("spostamento breve ignorato"), which deleted real
    # short drives — a 330 m trip to the bakery vanished from the kilometres and the list (beta
    # D #47, @michapr). 200 m still covers moving the car to another space (Silvio, 18/09/2026).
    # Not the 0.5 in db.trip_distance_km, which answers a different question — see there.
    _MIN_TRIP_KM = 0.2

    def _finalize_trip(self, data, end_at: Optional[str] = None,
                       reading: Optional[OdometerReading] = None,
                       stood_still: bool = False) -> None:
        # The trip ends on this reading, so everything driven up to it is the trip's: unseen kilometres
        # are measured from here on. Without an odometer nothing says where it ended, so from nowhere.
        # A baseline already at this odometer keeps its time: behind a frozen frame, when news stopped.
        # `reading` is that reading when `data` is a stored row rather than the frame in hand.
        if reading is None:
            reading = OdometerReading.of(data)
        prev = self._odometer_reading
        if not reading.odometer_km:
            self._odometer_reading = None
        elif prev is None or prev.odometer_km != reading.odometer_km:
            self._odometer_reading = reading
        regen, dropped = self._regen_kwh, ()
        # Where the trip ended, when a reading inside it says so better than the frame in hand: the
        # switch-off that closed it, or — for the trip given up on after half a day of standing in P
        # on a car still reading on — the moment it stopped moving. Both answer in the same shape.
        off = None
        if end_at is None:
            off = (self._db.trip_stood_still(self._active_trip_id) if stood_still
                   else self._db.trip_switched_off(self._active_trip_id))
        if off is not None:
            # It ended on that reading, and what the polls written after it added is not the trip's.
            # The baseline above stays: no later reading shows another odometer.
            end_at, data = off.ended_at, SimpleNamespace(**dict(off.row))
            regen = sum(p.regen_kwh for p in self._trip_polls if p.position_id <= off.position_id)
            dropped = tuple(p.point_id for p in self._trip_polls
                            if p.position_id > off.position_id and p.point_id is not None)
        # End the trip when the car was last HEARD, not when we noticed. On a healthy link the two
        # are the same poll, so nothing moves; behind a frozen frame the difference is everything
        # the 30-minute guard used to fold into the trip. Same shape as the charge close (#208).
        distance_km = self._db.finalize_trip(
            self._active_trip_id, data, regen,
            end_at_override=end_at or self._db.trip_end_from_last_seen(self._active_trip_id),
            drop_points=dropped)
        if distance_km is not None and distance_km < self._MIN_TRIP_KM:
            self._db.delete_trip(self._active_trip_id)
            log.info("Trip #%d discarded — short hop %.2f km (< %.1f km)",
                     self._active_trip_id, distance_km, self._MIN_TRIP_KM)
            return
        # A drive the car sent again later, under the time it sent it, is a drive the cloud history
        # may already hold: one drive, at its own time (replayed_trips.py, 01/12/2026).
        try:
            for replayed, record in self._db.unite_replayed_trips():
                log.info("Trip #%d was drive #%d sent again late — joined to it", replayed, record)
        except Exception:
            log.exception("Could not join replayed trips to the cloud history")

    def _settle_trip_after_outage(self, to: State, data: VehicleData) -> None:
        """The cloud refused us mid-drive and answers again: the open trip is resumed or closed,
        never left open. Left open, nothing but a restart would close it, and the next departure
        opened a second trip beside it.

        The bound is `_outage_was_brief`, the half hour after which a frozen drive is over too.
        - Brief, still in D: the same drive with a hole in it, resumed by the DRIVING branch (D #331).
        - Brief, parked or charging: the same drive, over. It closes on this frame, as a drive whose
          P arrives late does, and the kilometres of the hole are its own.
        - Long: no drive has a half-hour hole in it, so this one ended somewhere in the silence. It
          closes on the last observation before it, and the kilometres after that go where unseen
          kilometres always go: the reconstruction later in this poll when parked or charging, or
          the offline gap of the trip that opens.
          → tests/test_an_outage_never_leaves_a_trip_open.py
        """
        if self._outage_was_brief():
            if to == State.DRIVING:
                return
            self._finalize_trip(data)
        else:
            ended_at, row = (self._db.trip_last_seen(self._active_trip_id, before=self._polled_at)
                             or self._db.trip_opening(self._active_trip_id))
            # The row carries the frame's attribute names, which is what finalize_trip reads.
            last = SimpleNamespace(**dict(row))
            # Read inside the drive, so not while charging, and when we stored it.
            self._finalize_trip(last, end_at=ended_at, reading=OdometerReading(
                last.odometer_km, last.soc, last.recorded_at, False, last.frame_ts))
        self._active_trip_id = None
        self._trip_polls = []

    def sample_wallbox_meter(self) -> None:
        """Read the home wallbox counter on a cycle where the CAR said nothing (#295 @gm27271).

        The counter lives in Home Assistant, on the same network as this process — it is not behind
        the Leapmotor cloud and does not go away when the cloud does. But the per-poll read in
        `process()` sits inside `state == CHARGING`, and a poll that raises never reaches it, so an
        outage used to stop the measuring too: his meter went unread for 86 minutes while the car
        charged on, and everything it did in the dark arrived as ONE step at the end. A single step
        hides what a sequence shows — a reset reads as a rise, and the #46 ceiling (22 kW × hours)
        is far too wide to object to either.

        The condition is the CHARGE, not the state: an open charge survives an offline gap by
        design (see the resume comment in `_handle_event`), which is exactly the span to keep
        measuring across. `car_kwh_since_last` is deliberately 0: with no frame we do not know what
        the car was drawing, and inventing it would feed the #215 stuck guard energy nobody
        measured — the guard exists to compare two MEASUREMENTS, never a measurement and a guess.
        """
        if self._active_charge_id is None or not self._charge_at_wallbox:
            return
        reading = self._read_wallbox()
        wb = reading.get("energy_kwh")
        if not self._wb_probe:
            self._db.save_ha_samples(self._vehicle_id, _now_iso(), {WALLBOX_POWER_KW: reading.get("power_kw"),
                                                                    WALLBOX_ENERGY_KWH: wb})
        if wb is not None:
            self._accumulate_wallbox(wb, 0.0)
        else:
            self._db.note_wallbox_unread(self._active_charge_id, self.poll_interval / 60)

    def mark_offline(self) -> None:
        events = self._sm.mark_offline()
        for e in events:
            self._handle_event(e, None)

    def mark_online(self) -> None:
        events = self._sm.mark_online()
        for e in events:
            self._handle_event(e, None)

    def _close_dangling_charge(self, data: VehicleData, reason: str) -> None:
        """Close a charge the car has plainly finished — on the right reading, not this one.

        Called from two places, and the second is why the name is no longer "driven away": a car
        that turns up on the ROAD, and a car that turns up PARKED AND UNPLUGGED after the cloud
        went quiet. Both mean the same thing — the charge is over and the live frame is not its
        end — and both were closing on nothing before their respective fixes (#208, and the 30/08
        audit for the parked one).

        The live frame is no longer the end of the charge. @mikeeeeekoo's car finished at 100 %
        and read 98.1 % by the time Mate saw it: ten kilometres of road, not two points that never
        went in. So the end comes from the last reading taken WHILE CHARGING, dated by the car's
        own clock.

        ONE EXCEPTION, and it is a measurement rather than a guess: a car whose odometer has not
        moved cannot have spent anything, so if it reappears HIGHER than that last reading it kept
        charging while we were blind — Silvio's "lost at 80 %, seen at 95 %". When it HAS moved,
        the peak is unknowable (100 % then driven, or stopped at 97 %, look identical from here)
        and we keep the measured value rather than invent one.
        """
        end = self._db.charge_end_from_last_charging(self._active_charge_id)
        if end is not None:
            last_soc, _ended_at = end
            last_odo = self._odometer_reading.odometer_km if self._odometer_reading else 0
            moved = (last_odo or 0) > 0 and (data.odometer_km or 0) > 0 \
                and data.odometer_km > last_odo
            if not moved and data.soc > last_soc:
                now = _now_iso()                # read just now, so it ended no later than now
                end = (data.soc, min(_frame_iso(data) or now, now))
        if self._charge_at_wallbox:
            end_wb = self._read_wallbox().get("energy_kwh")
            if end_wb is not None:
                self._accumulate_wallbox(end_wb)
        log.info("Charge #%d: the charge is over — closing it on the last reading seen while "
                 "charging (%s)", self._active_charge_id,
                 "SoC %.1f%% at %s" % end if end else "none available, using the live frame")
        self._db.finalize_charge(self._active_charge_id, data,
                                 max_power_kw=self._max_charge_kw, end_override=end,
                                 reason=reason)
        self._active_charge_id = None
        self._max_charge_kw = 0.0
        self._charge_closed_this_poll = True

    def _accumulate_wallbox(self, reading: float, car_kwh: float = 0.0) -> None:
        """Add a counter reading to the open charge — on the side when it is away from the wallbox."""
        self._db.accumulate_wallbox_energy(self._active_charge_id, reading, car_kwh, probe=self._wb_probe)

    def _read_wallbox(self) -> dict:
        """The wallbox as Home Assistant reports it now: `energy_kwh` (the counter) and `power_kw`, each
        None when unread; {} when no wallbox is configured or reachable → the charge falls back to DC
        billing. Best-effort, never raises. Reuses web/ha_client.get_live() (the same reader the web
        layer uses)."""
        try:
            import sys
            import pathlib
            web = str(pathlib.Path(__file__).resolve().parent.parent / "web")
            if web not in sys.path:
                sys.path.insert(0, web)
            import ha_client
            return ha_client.get_live()
        except Exception as e:  # noqa: BLE001
            log.debug("wallbox read failed: %s", e)
            return {}

    def _handle_event(self, event: StateEvent, data: Optional[VehicleData]) -> None:
        frm, to = event.from_state, event.to_state

        if frm == State.OFFLINE and self._active_trip_id is not None and data:
            self._settle_trip_after_outage(to, data)

        if to == State.DRIVING:
            # A car cannot be driving and charging. This is the mirror of the CHARGING branch
            # below, which closes an open trip on plug-in — and it was missing (#208,
            # @mikeeeeekoo): a charge is closed ONLY on CHARGING → parked, so a car that went
            # CHARGING → OFFLINE (three refused logins) → DRIVING left its charge open forever,
            # and an open charge appears in no calendar and in no AC count.
            if self._active_charge_id:
                self._close_dangling_charge(data, "drove_away")
            if frm == State.OFFLINE and self._active_trip_id is not None:
                # Still open after _settle_trip_after_outage: the same drive, with a hole in it.
                # The state before the silence was DRIVING and the state after it is DRIVING, and
                # the silence was brief, so those kilometres are this trip's — its own
                # odometer endpoints already measure them, and a second row would both abandon
                # this trip open forever and file its distance under no trip at all (D #331: nine
                # dropouts in one morning, ten trips opened, one closed). The charge path has said
                # the same thing since #208, one branch below: re-entering with one still open
                # means we never stopped.
                return
            self._trip_polls = []
            # Before the trip is created, so both baselines still hold the last poll's reading:
            # anything the odometer gained while the cloud was quiet is declared on its own instead
            # of becoming the front of this trip.
            self._record_offline_gap(data)
            self._active_trip_id = self._db.create_trip(self._vehicle_id, data,
                                                        started_at=self._polled_at)

        elif frm == State.OFFLINE and to in _PARKED_STATES and self._active_charge_id and data \
                and not data.plug_connected:
            # The charge ended, and the cable came out, while the cloud was refusing us (30/08
            # audit). The close only ever watched CHARGING → parked and CHARGING → DRIVING, and
            # this is neither: the row dangled open, and the next plug-in was then RESUMED into it
            # — because finding a charge open on re-entering CHARGING means "we never unplugged",
            # which the outage had just made false. Two sessions, possibly at two places and on two
            # price bases, became one row carrying the first one's GPS and start SoC.
            #
            # Gated on the cable being GONE, not merely on "not charging": with the cable still in,
            # a flat frame is a pause (a modulating wallbox does exactly this), and the live path
            # owns that. Same condition the state machine leaves CHARGING on.
            self._close_dangling_charge(data, "outage")

        elif frm == State.DRIVING and to in _PARKED_STATES:
            if event.frozen and data:
                # Share the state machine's decision with the web process. Scope it to this car
                # AND frame: fresh telemetry automatically stops matching, even after a restart.
                self._db.set_setting(f"frozen_drive_frame_{self._vehicle_id}",
                                     str(data.timestamp_ms))
            if self._active_trip_id and data:
                self._finalize_trip(data, stood_still=event.stood_still)
            self._active_trip_id = None
            self._trip_polls = []

        elif to == State.CHARGING:
            if self._active_trip_id and data:
                # Plug inserted while driving → trip closed immediately, no 20s wait
                self._finalize_trip(data)
                self._active_trip_id = None
                self._trip_polls = []
            # Only OPEN a new charge if none is already open. Re-entering CHARGING with a
            # charge still open means we never unplugged — typically an OFFLINE gap mid-charge
            # (3 API errors → OFFLINE → recovery → CHARGING). Opening a second row there would
            # fragment one plug-in into two OVERLAPPING charges, whose power windows and costs
            # then bleed into each other (GitHub #23). Resume the open charge instead.
            if self._active_charge_id is None:
                self._max_charge_kw = 0.0
                if data:
                    self._active_charge_id = self._db.create_charge(self._vehicle_id, data,
                                                                started_at=self._polled_at)
                    # A charge known to be far from the learned wallbox (public station) reads the
                    # counter ON THE SIDE: its wallbox columns stay NULL → its idle/standby counter is
                    # never attributed, and it stays eligible for the 📍 station lookup — unless the
                    # counter follows the car, which is how a wallbox that moved house is found
                    # again (#442; decided in db.finalize_charge).
                    self._wb_probe = not self._db.wallbox_energy_applies(
                        self._vehicle_id, data.latitude, data.longitude)
                    self._charge_at_wallbox = True
                    start_wb = self._read_wallbox().get("energy_kwh")  # seed the wallbox-counter baseline
                    if start_wb is not None:
                        self._db.set_charge_wallbox_start(self._active_charge_id, start_wb,
                                                          probe=self._wb_probe)
                    if self._wb_probe:
                        log.info("Charge #%d: away from the home wallbox → its counter is read on the "
                                 "side, attributed only if it follows the car", self._active_charge_id)
                    elif start_wb is not None:
                        log.info("Charge #%d: wallbox counter at start = %.3f kWh",
                                 self._active_charge_id, start_wb)

        elif frm == State.CHARGING and to in _PARKED_STATES:
            if event.frozen and self._active_charge_id and data:
                # Given up on because the cloud kept re-serving one frame (#289). This frame is a
                # photograph, so it is not the end of the charge: dating the row from it would bury
                # half an hour of pure silence inside it — the same mistake `trip_end_from_last_seen`
                # was written to undo on the trip side. The close that already knows better owns it.
                self._close_dangling_charge(data, "car_quiet")
                return
            if self._active_charge_id and data:
                if self._charge_at_wallbox:
                    end_wb = self._read_wallbox().get("energy_kwh")   # final reading → capture the last rise
                    if end_wb is not None:
                        self._accumulate_wallbox(end_wb)
                        log.info("Charge #%d: wallbox counter at stop = %.3f kWh",
                                 self._active_charge_id, end_wb)
                # The cable read gone is the ordinary end; the car declaring the charge
                # postponed to its programmed window (1149==4, #243) is the other way this
                # branch is reached, and triage wants them apart.
                # Dated when it stopped adding energy: the car ends its charge session some time after that.
                self._db.finalize_charge(
                    self._active_charge_id, data, max_power_kw=self._max_charge_kw,
                    stopped=self._db.charge_stopped_adding_at(self._active_charge_id),
                    reason=("deferred" if (data.plug_connected and data.charge_deferred)
                            else "unplugged"),
                )
            self._active_charge_id = None
            self._max_charge_kw = 0.0
            self._charge_closed_this_poll = True
