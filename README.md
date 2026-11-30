# Garage Gym

For garage gyms: a **heater** that keeps the garage from freezing, never overheats it, and has it warm when you start training. Plus **timers** for an ice bath pump, sauna, fan or anything else that should run part of the day.

## The heater

You choose a temperature sensor in the garage and the switch (or smart plug, or climate entity) that runs the heater.

| Setting | Default | What it does |
|---|---|---|
| **Freeze protection** | on below 35°F, off at 40°F | Keeps pipes, water and equipment from freezing |
| **Overheat cutoff** | 65°F | The heater is always off at or above this, whatever else is going on, even if switched on by hand |
| **Workout days / time / temperature** | every day, 06:00, 58°F | Warm by workout time, then held for the **workout length** (90 min) |
| **Longest warm-up** | 180 min | Never starts earlier than this |
| **Longest heater run** | 4 h | Then it rests for 30 min |
| **Sensor silent for** | 30 min | No reading: the heater stays off |

**Warm-up starts on its own.** It works out how long the garage takes to heat (starting at 10°F/h and learning from each run), so on a 40°F morning a 06:00 workout starts heating at about 03:57, and on a 50°F morning at about 05:05. Once warm-up starts, it keeps going until the workout ends.

**Hand changes are respected.** If you switch the heater on or off yourself, it's left that way until the situation changes (warm-up starts, the workout ends…). Safety still applies: the cutoff, the longest run and a lost sensor reading always turn it off.

On the dashboard: **Workout time**, **Workout temperature**, **Overheat cutoff**, **Freeze protection temperature**, **Freeze protection** and **Workout warm-up** take effect straight away. Use **Warm up now** for an extra session and **Cancel warm-up** to skip today's. **Heater status** says what it's doing and why, and **Warm-up starts** shows when the next warm-up begins.

## Timers

**Add timer** for each device: on time, off time (can be after midnight), days, and optionally *only while a sensor is above/below a value*. For example:

| Timer | Settings |
|---|---|
| Ice bath pump | 05:30–07:00, weekdays, only while the water is above 40°F |
| Sauna | 18:00–19:30, Mon/Wed/Fri, longest run 90 min |

At the off time it switches off. If you switch it off by hand inside the window, it stays off until the next window. Outside the window it doesn't fight you, but the **longest run** limit always applies.

## Install

1. **Settings → Marketplace → ⋮ → Add from link** (HACS on Home Assistant before 2026.11), paste this repo's URL, category **Integration**.
2. Install it and restart Home Assistant.
3. **Settings → Devices & services → Add integration**.

Add **Garage Gym**, pick the sensor and heater, check the settings, then add timers.

Updates show up under **Settings → Updates**.

## Development

`pip install -r requirements_test.txt && python -m pytest`. The tests run mornings in a simulated garage that warms while the heater is on.
