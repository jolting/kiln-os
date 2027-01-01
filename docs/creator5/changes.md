# Creator 5: what changed

Experimental: there is no official Kiln OS release for the Creator 5 yet, and
no files to download. This is jolting's work (PR #125). Changes up to
v1.3.1-rc8 are in `CHANGELOG.md`.

## Unreleased

- **the front door and the lid each have their own setting** (Creator 5 Pro): nothing, a message and a beep (as before), pause the print (parked, or in place), or stop the printer. On the screen: Settings > Safety & Alerts. In the console: `KILN_DOORS DOOR=door_front|door_top ACTION=none|beep|pause|hold|stop`, saved.
  - Pause: the print parks, and nothing moves until it is shut. Filament can still be changed.
  - Pause in place (`hold`): the head stays where the print stopped, its hot nozzle on the part. Filament can't be changed there.
  - Stop: motors and heaters go off at once and the print is lost, whenever something is hot or moves. Don't use it if you clean nozzles, calibrate or change filament with the door open on your own. When Kiln itself asks you to reach in, it never stops the printer.
  - What runs already (a calibration, a tool change, homing) stops and waits, and goes on once the door is shut. Nothing new starts while it is open. After 10 minutes the heaters go off.
  - Abort and Cancel with the door open turn the heaters off at once. The rest, such as putting a tool back, follows when the door is shut.
  - It runs in the printer's software and is no substitute for a protective device.
  - Any printer with switches on its enclosure can use it (`[kiln_doors]`).

- **prints that were lost or hit a part, fixed.** Each was seen in the simulator before the fix and is gone there after it:
  - Print by object: a pause, a tool change, the end and a cancel now lower the bed below the tallest finished part before the head travels (as on the AD5X). Before, the nozzle crossed a 40 mm part at 5 to 10 mm.
  - Excluding an object no longer ends a print with several tools at its next tool change or pause.
  - After a clog or an empty spool, RESUME watches the filament again. Before, a print whose filament still didn't move ran to its end in the air.
  - Mainsail's clear button for the Z offset takes away the Z adjust only. Before, it drove the nozzle 3 mm down, into the part.
  - A tool change by hand in a pause goes back to the purge spot. Before, it could be refused there.
- **a Z adjust made during a print stays with its tool until the print ends.** It was lost at the next tool change, and one made in a pause at RESUME. Nothing saves it by itself, as before.
- **filament:** `LOAD_FILAMENT`, `UNLOAD_FILAMENT` and `PURGE_FILAMENT` heat to the material's temperature, not to what the tool was last heated to. In a pause `TEMP=` counts for that one command, and a standby temperature no longer stops them.
- **RESUME after the motors went off** says at once that the print can't go on. Before, it heated and purged first.
- **from the purge spot** (Park Toolhead, Load Filament) a print, homing Z, a bed mesh and the input shaper start as from anywhere else. They were refused.
- **the paper test can raise a nozzle height**, not only lower it. What Klipper refused was shown as saved.
- **calibration steps:** Abort while the bed heats for the printed X/Y test no longer blocks the printer until a restart, and an abort later puts the tool back. The Bed sensor step also works when the plate goes back on after more than 10 minutes. A paper test that was left isn't reported as set.
- **chamber fans** a file turned on go off at the print's end, on a cancel and after the idle timeout.
- **"Save Z offset" in Fluidd and Mainsail** saves the Z adjust as the height of the nozzle on the carriage.

- **a print whose second layer is cooler** prints every tool at that temperature. A tool in its dock at the change kept the first layer's for the whole print, with a slicer that sends it once.
- **RESUME after one that failed on its way** purges at the purge spot. Before, it could purge over the part.
- **the install stick after a return to Flashforge firmware** works when Flashforge's own update came in between: the newer system is saved, the older copy kept. It was refused.
- **the slicer's printer profile** has a plate 255 mm wide. At the right edge a tool with a positive X offset was stopped at the docks.

- **calibration on the bowl, several faults fixed.** Each was seen in the simulator before the fix and is gone there after it:
  - The setup's Bed sensor way saved every nozzle height 0.085 mm too low (`height_correction` was left out). The Calibration page's Nozzle heights was right.
  - Abort works within seconds in the bowl measurement and in Motor ripple. Before, both ran on to their end, and the bowl's values were still saved.
  - After an abort with the build plate off, Z no longer counts as homed on the bare bed, and a tool being picked up goes back to its dock.
  - "Don't keep them" in Motor ripple puts the old corrections back. Before, the next save of anything kept the new ones.
  - A nozzle is no longer measured on the bowl once Z was homed again: the plate may be back on.
  - A nozzle with plastic that still measures like a clean one is asked about, and in the setup's Bed sensor way measured again after cleaning (on our printer T0 passed like that twice, 0.13 mm off).
  - A print that uses a tool without a measured height is refused, whichever tool it is. Before, only the first tool was checked.

- **Reboot, Shutdown and the service buttons work** on the touch screen and in Fluidd. They did nothing and then said that the update agent didn't answer. The same goes for the other printers whose agent runs in its device mode (Neptune 4 Max, Adventurer 5M, Snapmaker U1).
- **"Switch the printer off and on" stays on the screen** when the boards' update needs it. HelixScreen covered it with "Printer Firmware Disconnected".
- **The second copy of Flashforge's system** is also made when the printer's two slots held different ones. It failed at every start, seen only in a log.

- **an install from the stick also installs the recovery system.** At the first complete start Kiln OS puts it in place of Flashforge's system, which it saves first. Until now that step ran on the AD5X only, so a new owner would have had no way to update. Tried on one Creator 5 Pro with Flashforge's system put back where a new owner has it, not with a first install from the stick.

- **a dirty nozzle no longer ends the measurement on the bowl.** The page stays, says which tool couldn't be measured, and offers to clean that one and go on, to measure it again as it is, or to keep the old values. The page shows where on the nozzle something sticks out, seen from below. The tools already measured stay measured, and the run always ends with the build plate back on.

- **the four tools switch themselves on.** Until now tool changes were off and `T0` to `T3` missing until the owner edited `printer.cfg`, so a new owner couldn't start any print. Now the guided run on the Calibration page checks this printer's docks and tries every tool once, and with that they are on. Before it, a print stops before anything moves and says what to do. A printer with `enable: True` in `printer.cfg` stays as it is.

- **the four boards get Kiln's firmware by themselves.** Until now an owner would have had to write it by hand, so a printer that came from Flashforge's system couldn't print. Kiln OS now checks the boards at every start and updates them before Klipper starts. Right after an install the screen asks once to switch the printer off and on. Flashforge's own board update is prepared before the first write, so that its system puts its firmware back when it starts again. Both ways were tried on one Creator 5 Pro.

- **Return to Flashforge firmware** works as on the AD5X: Settings > System on the touch screen restarts into the recovery OS, which puts Flashforge's system back and prepares its board update. Then switch the printer off and on. Boot into recovery is there too. Tried on one Creator 5 Pro: Flashforge's system wrote its firmware back to all four boards. Don't switch the printer off while it does that.

- **an install stick.** `tools/make_install_stick.sh --printer creator5` makes it. It also installs Kiln OS again on a printer that went back to Flashforge's firmware, which the installer refused before. That case was tried on one Creator 5 Pro; a first install with it on a printer that never had Kiln OS wasn't yet.

- **the main board's firmware has a version of its own** that changes with the motor control. Two different files had the same version before.

- **the motor ripple calibration no longer gets stuck on one spot.** At one speed and direction it could reject every try, keep an old correction, and still report "88 % less ripple". It now tries smaller changes, then the correction of the speeds next to it, and names a spot that is still rough.

## In v1.3.1-rc9's source

- **an easier first setup, all in one run.** Where the alignment bowl and the tool change are switched on, the setup's calibration measures all four nozzles on the bowl instead of asking for the paper test, corrects the motors' ripple (can be skipped), then does the bed mesh and the input shaper. Elsewhere it does the mesh and the shaper and names the Z offset page for the nozzles. The Calibration page shows each of them as done, with its date, and Guided calibration there runs the same way. At the end it suggests pressure advance tuning for each kind of filament, and the result says where to enter it in OrcaSlicer.

- **Change filament, step by step.** Change on the Filament page (or `KILN_CHANGE_FILAMENT T=`) takes you through it: the toolhead off its dock, the old filament cut and freed with the lever on its side and pulled out, the new one pushed in, the toolhead back, then loaded and purged until only the new color comes out. The first purge runs at the hotter of the two materials' temperatures. A nozzle that is still hot cools down below 50 °C first, before the page asks you to take the toolhead off. The pages watch the dock and filament sensors: they go on by themselves, and say so when something isn't right yet. Not during a paused print, where the load and unload buttons stay. Tried on one Creator 5 Pro.

- **bed height or nozzle height: the screen says which one you change.** If every toolhead prints too high or too low, the bed height is off: the first-layer coach prints a few strips with any one toolhead, you pick the best, and Save moves all four together (`KILN_Z_OFFSET ALL=1 ADJUST=`). If only one toolhead is off, that is its nozzle height: the paper test changes that one alone, and the alignment bowl measures all of them again. Calibration, Z offset offers all three, and Print Tuning says whose offset it changes ("only T2"). Tried on the simulator, not yet on a printer.

- **the bed height guide, the Z offset page and the filament tutorial are in Russian too.** No Russian speaker has checked the texts yet; corrections are welcome. The guided runs still ask their questions in English.

- **the Z offset on the screen is your adjustment, not the toolhead's height.** It read about 2.9 mm during a print with nothing wrong. It now starts at 0.000 with every tool and shows only what was changed, and says that a tool change resets it.

- **a file that doesn't say which toolhead to use now asks you.** It was printed with whichever toolhead was on the carriage, while the screen said T0. The question comes up on the screen, in Fluidd and in Mainsail before the start macro heats or moves anything, with each toolhead's material and color. With filament in only one toolhead it uses that one without asking. Files sliced with Kiln's OrcaSlicer profiles name their toolhead and are not asked about.

- **a hot tool is wiped before it goes back to the print.** With a pad set up beside the purge spot, a tool preheated in its dock wipes there after the pick-up, without a purge, so what it oozed doesn't end up as specks in another color. `_KILN_TOOL_CHANGE`'s `wipe_hot` 0 turns it off. The OrcaSlicer profile now counts 20 s per tool change instead of 45: the estimate for a small four-color print was 16 minutes, and it took 10.

- **a dip in the build plate no longer stops a print.** The check that keeps a nozzle off the plate used one height everywhere, so a first layer in a spot the bed mesh found lower could be refused as "below the floor". It now follows the mesh there.

- **guided calibrations on the screen.** Calibration, Tool docks is for after the carriage was off: it finds how far the carriage moved, corrects the docks and tries every tool slowly. Z offset now offers cleaning the nozzles (each tool held in your hand), the paper test, or the alignment bowl under the build plate for all heights and, if you like, X/Y.

- **more on the Calibration page.** Nozzle X/Y measures each tool's sideways offset on the alignment bowl, and Motor ripple measures the X and Y motors again; both guide you step by step. The cold pull asks which nozzle to clean and has a PETG setting. Nozzle X/Y and Motor ripple were tried on one Creator 5 Pro, the cold pull's new steps not yet.

- **cleaning the nozzles is easier to find**: Clean on the Filament page and Clean the nozzles under Advanced open the guided run that heats each nozzle to wipe it; it was only on the Z offset page.

- **cleaning a nozzle notices the toolhead going back.** Put back in its dock while hot, its heater now goes off at once and the page asks whether the nozzle got clean; it used to stay hot until you answered. The page after it goes on by itself when the dock feels the toolhead.

- cleaning T0's nozzle no longer dates the nozzle heights and the tool docks as calibrated.

- pressure advance tuning prepares the toolhead you picked. The print start used to pick up and heat the one that was used last first.

- **the tools are T0 to T3 on every page of the screen**, as in the slicer and in Kiln's messages; some pages called them 1 to 4. Settings, Appearance can still change it.

- **a finished print says how to take it off**: under Print Complete the screen shows how warm the build plate still is and when to lift it, how the print comes loose, and to put the plate back. No extra tap.

- **the power supply's fan has its own speed and test button** in Settings, Printing on the screen, beside the board fan's.
