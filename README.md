# LoveBattery

`LoveBattery` is a dependency-free Linux battery analyzer. One clean report
combines AC state, whole-system battery telemetry, sampled process activity,
power profile, thermals, GPU runtime state, and named USB power controls.
It inspects only: it never changes power settings and does not need root.

> Note: This project was vibecoded with AI assistance. I came up with the idea, tested it, debugged it, and iterated on the tool, but a significant portion of the code was generated with AI help.

## Run it

```bash
chmod +x LoveBattery
./LoveBattery
# Equivalent explicit invocation:
python3 LoveBattery
```

Install the command system-wide if desired:

```bash
sudo install -m 755 LoveBattery /usr/local/bin/lovebattery
lovebattery
```

The normal report samples process activity for five seconds. Exact
per-process watts are not generally exposed by Linux, so that list is an
activity-based estimate. Whole-system discharge wattage comes directly from
the battery driver when it exposes reliable telemetry. Unknown measurements
are shown as `—` rather than guessed.

## Live monitoring

```bash
python3 LoveBattery --watch       # refresh every 3 seconds
python3 LoveBattery --watch 5     # refresh every 5 seconds
```

The screen is redrawn in place, like `top`. Press `Ctrl+C` to exit cleanly.
Each refresh period also serves as the process activity sample.

## JSON output

```bash
python3 LoveBattery --json
python3 LoveBattery --json > battery-report.json
```

JSON includes raw battery devices, aggregate discharge/runtime, CPU and
memory activity, temperatures, GPU runtime status, USB controls, and sampled
processes. Terminal color and explanatory text are never mixed into JSON.

## Save and compare snapshots

```bash
python3 LoveBattery --save performance
python3 LoveBattery --save powersave
python3 LoveBattery --compare performance powersave
python3 LoveBattery --list-saves
```

Snapshots are stored under `$XDG_STATE_HOME/lovebattery/snapshots`, or
`~/.local/state/lovebattery/snapshots` when `XDG_STATE_HOME` is unset. Saving
the same name replaces that snapshot atomically.

## Options

```text
--top N                 number of active processes to show (default: 8)
--sample SECONDS        one-shot process sample length (default: 5, max: 10)
--watch [SECONDS]       live mode; refresh defaults to 3 seconds
--json                  emit one valid JSON snapshot
--save NAME             show and save a named snapshot
--compare FIRST SECOND  compare two saved snapshots
--list-saves            list saved names and timestamps
--no-color              disable terminal colors
```

Run `python3 LoveBattery --help` for the authoritative option list.

GPU discovery uses generic PCI/sysfs interfaces and supports NVIDIA, AMD, Intel,
and hybrid systems. Kernel hwmon power telemetry is used where exposed;
`nvidia-smi` optionally enriches NVIDIA readings without being required.

Optional utilities (`lspci`, `powerprofilesctl`, `nvidia-smi`, and `rfkill`) enrich the
report when available. Missing utilities and unsupported hardware are handled
without failure. Some kernel details may be hidden by system permissions;
LoveBattery reports them as unavailable and never invokes `sudo` itself.
